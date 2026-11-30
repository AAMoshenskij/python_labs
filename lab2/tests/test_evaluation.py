"""Корпус, разбиение без утечки семейств, метрики, порог и воспроизводимость эксперимента."""

from __future__ import annotations

import json
import shutil
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from conftest import CORPUS_DIR, DATA_DIR
from school_intake.errors import CorpusError, LeakageError
from school_intake.evaluation import (
    confusion,
    load_corpus,
    load_experiment,
    run_experiment,
    select_threshold,
)
from school_intake.evaluation.experiment import NamedConfig, evaluate_config, parse_experiment
from school_intake.similarity import SimilarityConfig
from school_intake.similarity.config import DEFAULT_THRESHOLDS
from school_intake.validation import parse_submission

EXPERIMENT = DATA_DIR.parent / "configs" / "experiment.json"


@pytest.fixture(scope="module")
def report() -> dict[str, Any]:
    return run_experiment(load_corpus(CORPUS_DIR), load_experiment(EXPERIMENT))


def copy_corpus(tmp_path: Path) -> Path:
    target = tmp_path / "corpus"
    shutil.copytree(CORPUS_DIR, target)
    return target


def rewrite_jsonl(path: Path, change: Any) -> None:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    change(rows)
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


# --- корпус ---------------------------------------------------------------------------


def test_corpus_requirements() -> None:
    corpus = load_corpus(CORPUS_DIR)
    submissions = [
        parse_submission(json.loads(line))
        for line in corpus.submissions_path.read_text(encoding="utf-8").splitlines()
    ]
    assert len(submissions) >= 30
    assert {s.submission_id for s in submissions} == set(corpus.provenance)
    for s in submissions:
        record = corpus.provenance[s.submission_id]
        assert (record.assignment_id, record.student_id) == (s.assignment_id, s.student_id)
        assert record.family_id and record.source in ("public_notebook", "authored_lr2")
        if record.derived_from is not None:
            assert corpus.provenance[record.derived_from].family_id == record.family_id
    assert len({s.student_id for s in submissions}) >= 30
    assert len(corpus.pairs) >= 40
    assert sum(p.template_only for p in corpus.pairs) >= 5
    for part in ("tune", "eval"):
        items = corpus.pairs_of(part)
        assert any(p.derivation_relation for p in items) and any(not p.derivation_relation for p in items)
        assert any(p.template_only for p in items)


def test_split_has_no_family_leakage() -> None:
    corpus = load_corpus(CORPUS_DIR)
    assert not corpus.split.tune & corpus.split.eval
    families: dict[str, set[str]] = {}
    for pair in corpus.pairs:
        for submission_id in (pair.left_id, pair.right_id):
            families.setdefault(corpus.provenance[submission_id].family_id, set()).add(pair.split)
    assert all(len(parts) == 1 for parts in families.values())
    # Производные (derived_from) лежат в той же части, что и оригинал.
    for record in corpus.provenance.values():
        if record.derived_from:
            original = corpus.provenance[record.derived_from]
            assert corpus.split.part_of(record.family_id) == corpus.split.part_of(original.family_id)


def test_leakage_in_split_is_detected(tmp_path: Path) -> None:
    root = copy_corpus(tmp_path)
    split = json.loads((root / "split.json").read_text(encoding="utf-8"))
    split["eval"].append(split["tune"][0])
    (root / "split.json").write_text(json.dumps(split, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(LeakageError):
        load_corpus(root)


def test_leakage_in_pairs_is_detected(tmp_path: Path) -> None:
    root = copy_corpus(tmp_path)

    def move_to_eval(rows: list[dict[str, Any]]) -> None:
        next(r for r in rows if r["split"] == "tune")["split"] = "eval"

    rewrite_jsonl(root / "pairs.jsonl", move_to_eval)
    with pytest.raises(LeakageError):
        load_corpus(root)


@pytest.mark.parametrize(
    ("field", "value"),
    [("derivation_relation", None), ("left_family", "a1-other"), ("right_id", "SELF")],
    ids=["derivation", "family", "self-match"],
)
def test_inconsistent_labels_are_rejected(tmp_path: Path, field: str, value: Any) -> None:
    root = copy_corpus(tmp_path)

    def tamper(rows: list[dict[str, Any]]) -> None:
        row = rows[0]
        if field == "derivation_relation":
            row[field] = not row[field]
        elif value == "SELF":
            row["right_id"] = row["left_id"]
        else:
            row[field] = value

    rewrite_jsonl(root / "pairs.jsonl", tamper)
    with pytest.raises(CorpusError):
        load_corpus(root)


# --- метрики --------------------------------------------------------------------------


def test_confusion_with_uncertain() -> None:
    labels = [True, True, True, False, False, False]
    scores = [0.9, 0.2, None, 0.8, 0.1, None]
    conf = confusion(labels, scores, 0.5)
    assert (conf.tp, conf.fn, conf.uncertain_pos, conf.fp, conf.tn, conf.uncertain_neg) == (1, 1, 1, 1, 1, 1)
    assert conf.precision == 0.5 and conf.recall == pytest.approx(1 / 3)
    assert conf.f1 == pytest.approx(0.4) and conf.uncertain_share == pytest.approx(2 / 6)
    empty = confusion([False], [0.1], 0.5)
    assert empty.precision is None and empty.recall is None and empty.f1 is None


def test_select_threshold_max_f1_and_lower_on_tie() -> None:
    choice = select_threshold([False, False, True, True], [0.1, 0.3, 0.7, 0.9])
    assert choice.threshold == pytest.approx(0.5) and choice.f1 == 1.0
    tie = select_threshold([True, False, True], [0.2, 0.5, 0.8])
    # Порог 0.2 (всё сигнал) и 0.65 (только 0.8) дают F1 0.8 и 0.667; выбирается 0.2 → F1 0.8.
    assert tie.threshold == pytest.approx(0.2) and tie.f1 == pytest.approx(0.8)
    with pytest.raises(ValueError):
        select_threshold([True], [None])


def test_threshold_does_not_depend_on_eval_labels(tmp_path: Path) -> None:
    root = copy_corpus(tmp_path)
    named = NamedConfig("token", "method", SimilarityConfig())
    before = evaluate_config(load_corpus(root), named)

    def drop_eval_positives(rows: list[dict[str, Any]]) -> None:
        rows[:] = [r for r in rows if r["split"] == "tune" or not r["derivation_relation"]]

    rewrite_jsonl(root / "pairs.jsonl", drop_eval_positives)
    after = evaluate_config(load_corpus(root), named)
    assert after["threshold"] == before["threshold"]
    assert after["eval"]["total"] < before["eval"]["total"]


# --- эксперимент ----------------------------------------------------------------------


def test_experiment_compares_two_methods_on_same_pairs(report: dict[str, Any]) -> None:
    by_name = {c["name"]: c for c in report["configurations"]}
    assert {"token", "ast"} <= set(by_name)
    token_ids = [p["pair_id"] for p in by_name["token"]["pairs"]]
    assert token_ids == [p["pair_id"] for p in by_name["ast"]["pairs"]]
    for c in report["configurations"]:
        assert c["eval"]["total"] == report["corpus"]["pairs"]["eval"]["total"]
        assert 0 <= c["threshold"]["threshold"] <= 1


def test_default_thresholds_match_tune_selection(report: dict[str, Any]) -> None:
    by_name = {c["name"]: c for c in report["configurations"]}
    for method, default in DEFAULT_THRESHOLDS.items():
        assert default == pytest.approx(by_name[method]["threshold"]["threshold"], abs=0.01)


def test_experiment_is_reproducible(report: dict[str, Any]) -> None:
    again = run_experiment(load_corpus(CORPUS_DIR), load_experiment(EXPERIMENT))
    for key in ("generated_at",):
        again.pop(key)
    expected = {k: v for k, v in report.items() if k != "generated_at"}
    assert again == expected


def test_new_template_changes_report_version(tmp_path: Path, report: dict[str, Any]) -> None:
    """Сценарий защиты: преподаватель добавляет шаблон — меняется версия и score затронутых пар."""
    root = copy_corpus(tmp_path)
    assignments = json.loads((root / "assignments.json").read_text(encoding="utf-8"))
    a3 = next(a for a in assignments if a["assignment_id"] == "assignment-03")
    a3["extra_templates"] = ['    if not text:\n        return ""\n']
    (root / "assignments.json").write_text(json.dumps(assignments, ensure_ascii=False), encoding="utf-8")
    changed = run_experiment(load_corpus(root), load_experiment(EXPERIMENT))
    assert changed["report_version"] != report["report_version"]
    assert changed["templates_hash"] != report["templates_hash"]

    def scores(r: dict[str, Any]) -> dict[str, Any]:
        token = next(c for c in r["configurations"] if c["name"] == "token")
        return {p["pair_id"]: p for p in token["pairs"]}

    old, new = scores(report), scores(changed)
    differs = {pid for pid in old if old[pid]["score"] != new[pid]["score"]}
    assert differs and all(old[pid]["assignment_id"] == "assignment-03" for pid in differs)
    assert any(new[pid]["template_shared"] > old[pid]["template_shared"] for pid in differs)


def test_parse_experiment_validation() -> None:
    with pytest.raises(CorpusError):
        parse_experiment({"configurations": []})
    with pytest.raises(CorpusError):
        parse_experiment({"configurations": [{"name": "x", "unknown": 1}]})
    with pytest.raises(CorpusError):
        parse_experiment({"configurations": [{"name": "x"}, {"name": "x"}]})
    configs = parse_experiment({"configurations": [{"name": "a", "method": "ast", "role": "ablation"}]})
    assert configs[0].config.method == "ast" and configs[0].role == "ablation"


def test_errors_are_listed_for_analysis(report: dict[str, Any]) -> None:
    for c in report["configurations"]:
        kinds = Counter(e["error"] for e in c["eval_errors"])
        matrix = c["eval"]["matrix"]
        assert kinds["false_positive"] == matrix["no_derivation"]["review_required"]
        assert kinds["false_negative"] == matrix["derivation"]["below_threshold"]
        assert kinds["uncertain"] == matrix["derivation"]["uncertain"] + matrix["no_derivation"]["uncertain"]
        assert all(e["explanation"] for e in c["eval_errors"])
