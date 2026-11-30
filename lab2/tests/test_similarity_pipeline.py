"""Ленивый конвейер read -> validate -> features, индекс и команды CLI ЛР 2."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

from conftest import CORPUS_DIR, RAW_EXAMPLE, changed, dumps, write_jsonl
from school_intake.assignments import load_assignments
from school_intake.cli import main
from school_intake.models import Assignment
from school_intake.similarity import SimilarityConfig, build_index, features, read, validate
from school_intake.similarity.config import DEFAULT_THRESHOLDS
from school_intake.similarity.pipeline import IssueLog
from school_intake.sources import JSONLSource, SourceRecord

ASSIGNMENTS = {"assignment-01": Assignment("assignment-01", "from typing import Iterable\n")}


class CountingSource:
    """Источник, который считает выданные записи и фиксирует закрытие."""

    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows
        self.pulled = 0
        self.closed = False

    @contextmanager
    def open(self) -> Iterator[Iterator[SourceRecord]]:
        try:
            yield self._records()
        finally:
            self.closed = True

    def _records(self) -> Iterator[SourceRecord]:
        for number, row in enumerate(self.rows, start=1):
            self.pulled += 1
            yield SourceRecord(number, raw=row)


def rows(count: int) -> list[dict[str, Any]]:
    return [changed(submission_id=f"sub-{i:03d}", student_id=f"student-{i:03d}") for i in range(count)]


def test_pipeline_is_lazy() -> None:
    source = CountingSource(rows(50))
    log = IssueLog()
    stream = features(validate(read(source), log), ASSIGNMENTS, SimilarityConfig(), log)
    assert source.pulled == 0  # генераторы ничего не читают до первого запроса
    first = next(stream)
    assert first.submission_id == "sub-000" and source.pulled == 1
    next(stream)
    assert source.pulled == 2 and not source.closed
    stream.close()
    del stream  # CPython: закрытие внешнего генератора освобождает цепочку и закрывает источник
    assert source.closed


def test_pipeline_closes_file_after_full_read(tmp_path: Path) -> None:
    source = JSONLSource(write_jsonl(tmp_path / "s.jsonl", [dumps(r) for r in rows(3)]))
    index, log = build_index(source, ASSIGNMENTS, SimilarityConfig())
    assert len(index) == 3 and not log.issues and source.last_closed is True


def test_pipeline_collects_record_issues(tmp_path: Path) -> None:
    lines = [
        dumps(RAW_EXAMPLE),                                                    # 1 ok
        "{broken",                                                             # 2 invalid_json
        dumps(RAW_EXAMPLE),                                                    # 3 duplicate
        dumps(changed(text="другой текст")),                                   # 4 conflict
        dumps(changed(submission_id="sub-002", student_id="")),                # 5 schema_error
        dumps(changed(submission_id="sub-003", assignment_id="assignment-99")),  # 6 unknown_assignment
        dumps(changed(submission_id="sub-004", student_id="student-004")),     # 7 ok
    ]
    index, log = build_index(JSONLSource(write_jsonl(tmp_path / "m.jsonl", lines)), ASSIGNMENTS,
                             SimilarityConfig())
    assert [f.submission_id for f in index] == ["sub-001", "sub-004"]
    assert log.duplicates == ["sub-001"]
    found = {(i.line_no, i.code) for i in log.issues}
    assert found == {(2, "invalid_json"), (4, "conflict"), (5, "schema_error"), (None, "unknown_assignment")}
    unknown = next(i for i in log.issues if i.code == "unknown_assignment")
    assert unknown.submission_id == "sub-003"


def test_index_rejects_duplicate_and_reports_stats(tmp_path: Path) -> None:
    index, _ = build_index(JSONLSource(CORPUS_DIR / "submissions.jsonl"),
                           load_assignments(CORPUS_DIR / "assignments.json"), SimilarityConfig())
    stats = index.stats()
    assert stats.submissions == 37 and stats.assignments == 3
    assert stats.pairs_total == sum(len(g) * (len(g) - 1) // 2 for g in index.groups())
    assert stats.cross_student_pairs == stats.pairs_total - 2  # две пары версий одного студента
    assert stats.grams_unique <= stats.grams_total
    first = next(iter(index))
    with pytest.raises(Exception, match="уже есть"):
        index.add(first)


# --- CLI ------------------------------------------------------------------------------


def run_cli(capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, Any]:
    code = main(list(args))
    out, err = capsys.readouterr()
    return code, (json.loads(out) if out.strip() else json.loads(err))


CORPUS_ARGS = (str(CORPUS_DIR / "submissions.jsonl"), "--assignments", str(CORPUS_DIR / "assignments.json"))


def test_cli_similarity(capsys: pytest.CaptureFixture[str]) -> None:
    code, payload = run_cli(capsys, "similarity", *CORPUS_ARGS, "--method", "ast", "--min-score", "0.9")
    assert code == 0 and payload["config"]["method"] == "ast"
    assert payload["config"]["threshold"] == DEFAULT_THRESHOLDS["ast"]
    assert payload["index"]["submissions"] == 37 and payload["issues"] == []
    assert all(p["kind"] == "cross_student" for p in payload["pairs"])
    assert all(p["score"] is None or p["score"] >= 0.9 for p in payload["pairs"])
    assert any(p["score"] is None for p in payload["pairs"])  # неопределённые не отбрасываются
    # sub-027/sub-032 (AST 0.83) отсечена --min-score, sub-001/sub-012 — одинаковый код.
    assert {(p["left_id"], p["right_id"]) for p in payload["same_student_pairs"]} == {("sub-001", "sub-012")}
    assert sum(payload["summary"].values()) == payload["index"]["pairs_total"]


def test_cli_similarity_streams_to_file(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    output = tmp_path / "pairs.jsonl"
    code, payload = run_cli(capsys, "similarity", *CORPUS_ARGS, "--output", str(output), "--threshold", "0.4")
    assert code == 0 and payload["output"] == str(output) and "pairs" not in payload
    written = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    assert len(written) == payload["index"]["pairs_total"]
    assert all(row["config_hash"] == payload["config_hash"] for row in written)
    assert {row["review_required"] for row in written} == {True, False}


def test_cli_topk(capsys: pytest.CaptureFixture[str]) -> None:
    code, payload = run_cli(capsys, "topk", *CORPUS_ARGS, "--submission", "sub-027", "-k", "2")
    assert code == 0 and len(payload["candidates"]) == 2
    assert payload["candidates"][0]["right_id"] == "sub-028" and payload["candidates"][0]["score"] == 1.0
    assert [r["right_id"] for r in payload["own_versions"]] == ["sub-032"]

    code, payload = run_cli(capsys, "topk", *CORPUS_ARGS, "--submission", "sub-404")
    assert code == 1 and payload["code"] == "unknown_submission"


def test_cli_exit_codes(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    code, payload = run_cli(capsys, "similarity", str(tmp_path / "missing.jsonl"), "--assignments",
                            str(CORPUS_DIR / "assignments.json"))
    assert code == 2 and payload["code"] == "source_unavailable"
    code, payload = run_cli(capsys, "similarity", *CORPUS_ARGS[:1], "--assignments", str(tmp_path / "no.json"))
    assert code == 2 and payload["code"] == "assignments_unavailable"
    code, payload = run_cli(capsys, "similarity", *CORPUS_ARGS, "--threshold", "1.5")
    assert code == 2 and payload["code"] == "similarity_error"
    bad = write_jsonl(tmp_path / "bad.jsonl", [dumps(RAW_EXAMPLE), "{broken"])
    code, payload = run_cli(capsys, "similarity", str(bad), "--assignments", str(CORPUS_DIR / "assignments.json"))
    assert code == 1 and payload["issues"][0]["line_no"] == 2


def test_cli_evaluate_writes_versioned_report(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    json_path, md_path = tmp_path / "r" / "experiment.json", tmp_path / "r" / "experiment.md"
    code, summary = run_cli(capsys, "evaluate", "--corpus", str(CORPUS_DIR), "--config",
                            str(CORPUS_DIR.parent.parent / "configs" / "experiment.json"),
                            "--output", str(json_path), "--markdown", str(md_path))
    assert code == 0
    report = json.loads(json_path.read_text(encoding="utf-8"))
    assert report["report_version"] == summary["report_version"]
    assert summary["report_version"] in md_path.read_text(encoding="utf-8")
    assert {c["name"] for c in summary["configurations"]} >= {"token", "ast"}


def test_cli_evaluate_missing_corpus(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    code, payload = run_cli(capsys, "evaluate", "--corpus", str(tmp_path))
    assert code == 2 and payload["code"] in ("corpus_unavailable", "corpus_error")
