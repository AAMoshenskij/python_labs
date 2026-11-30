"""Команды CLI ЛР 2: ``similarity``, ``topk``, ``evaluate``.

``similarity`` — все пары сдач одного задания (разные студенты отдельно от версий
одного студента), с основаниями; при ``--output`` пары пишутся в JSONL потоково.
``topk`` — кандидаты для одной сдачи. ``evaluate`` — эксперимент на учебном корпусе.

Коды завершения: 0 — успех; 1 — ошибки отдельных записей или неизвестная сдача;
2 — источник, задания или корпус недоступны.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from typing import Any

from .assignments import load_assignments
from .errors import CorpusError, DomainError, SchemaError
from .evaluation import load_corpus, load_experiment, render_markdown, run_experiment
from .similarity import SimilarityConfig, build_index, scan_pairs, top_k
from .similarity.config import DEFAULT_THRESHOLDS, METHODS, SYNTAX_POLICIES
from .similarity.index import FeatureIndex
from .similarity.pipeline import IssueLog
from .sources import JSONLSource

COMMANDS = ("similarity", "topk", "evaluate")
DEFAULT_CORPUS = Path("data/corpus")
DEFAULT_EXPERIMENT = Path("configs/experiment.json")


def _similarity_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("path", type=Path, help="JSONL со сдачами")
    parser.add_argument("--assignments", type=Path, required=True, help="assignments.json")
    parser.add_argument("--method", choices=METHODS, default="token")
    parser.add_argument("--threshold", type=float, default=None,
                        help="порог review_required (по умолчанию — выбранный на tune для метода)")
    parser.add_argument("--ngram", type=int, default=3)
    parser.add_argument("--on-syntax-error", choices=SYNTAX_POLICIES, default="error")
    parser.add_argument("--keep-template", action="store_true", help="не исключать n-граммы шаблона из score")


def register(sub: Any) -> None:
    sim = sub.add_parser("similarity", help="сходство сдач одного задания")
    _similarity_options(sim)
    sim.add_argument("--min-score", type=float, default=0.0, help="выводить пары с score >= (null — всегда)")
    sim.add_argument("--output", type=Path, help="записать пары в JSONL (потоково)")

    top = sub.add_parser("topk", help="top-k кандидатов для сдачи")
    _similarity_options(top)
    top.add_argument("--submission", required=True)
    top.add_argument("-k", type=int, default=5)

    ev = sub.add_parser("evaluate", help="сравнение методов на учебном корпусе")
    ev.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    ev.add_argument("--config", type=Path, default=DEFAULT_EXPERIMENT)
    ev.add_argument("--output", type=Path, help="JSON отчёта")
    ev.add_argument("--markdown", type=Path, help="Markdown отчёта")


def _fail(code: str, message: str, exit_code: int = 2) -> int:
    print(json.dumps({"code": code, "message": message}, ensure_ascii=False), file=sys.stderr)
    return exit_code


def _config(args: argparse.Namespace) -> SimilarityConfig:
    threshold = args.threshold if args.threshold is not None else DEFAULT_THRESHOLDS[args.method]
    return SimilarityConfig(
        method=args.method, ngram_size=args.ngram, exclude_template=not args.keep_template,
        on_syntax_error=args.on_syntax_error, threshold=threshold,
    )


def _load(args: argparse.Namespace) -> tuple[FeatureIndex, IssueLog, SimilarityConfig] | int:
    try:
        config = _config(args)
    except DomainError as exc:
        return _fail(exc.code, exc.message)
    try:
        assignments = load_assignments(args.assignments)
    except (OSError, ValueError, SchemaError) as exc:
        return _fail("assignments_unavailable", str(exc))
    try:
        index, log = build_index(JSONLSource(args.path), assignments, config)
    except (OSError, UnicodeError) as exc:
        return _fail("source_unavailable", str(exc))
    return index, log, config


def _header(index: FeatureIndex, log: IssueLog, config: SimilarityConfig) -> dict[str, Any]:
    return {
        "config": config.payload(),
        "config_hash": config.config_hash(),
        "index": asdict(index.stats()),
        "issues": [issue.to_dict() for issue in log.issues],
        "duplicates": log.duplicates,
    }


def _cmd_similarity(args: argparse.Namespace) -> int:
    loaded = _load(args)
    if isinstance(loaded, int):
        return loaded
    index, log, config = loaded
    counts: Counter[str] = Counter()
    cross: list[dict[str, Any]] = []
    same: list[dict[str, Any]] = []
    handle = args.output.open("w", encoding="utf-8", newline="\n") if args.output else None
    try:
        for result in scan_pairs(index.groups(), config, min_score=args.min_score, counts=counts):
            row = result.to_dict()
            if handle is not None:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
            else:
                (same if result.kind == "same_student" else cross).append(row)
    finally:
        if handle is not None:
            handle.close()
    payload = {**_header(index, log, config), "summary": dict(sorted(counts.items()))}
    if handle is None:
        payload["pairs"] = cross
        payload["same_student_pairs"] = same
    else:
        payload["output"] = str(args.output)
    print(json.dumps(payload, ensure_ascii=False))
    return 1 if log.issues else 0


def _cmd_topk(args: argparse.Namespace) -> int:
    loaded = _load(args)
    if isinstance(loaded, int):
        return loaded
    index, log, config = loaded
    target = index.get(args.submission)
    if target is None:
        return _fail("unknown_submission", f"Сдача {args.submission} не найдена среди принятых", 1)
    try:
        result = top_k(target, index.group(target.assignment_id), args.k, config)
    except DomainError as exc:
        return _fail(exc.code, exc.message, 1)
    print(json.dumps({**_header(index, log, config), **result.to_dict()}, ensure_ascii=False))
    return 0


def _cmd_evaluate(args: argparse.Namespace) -> int:
    try:
        corpus = load_corpus(args.corpus)
        configs = load_experiment(args.config)
    except (OSError, ValueError, DomainError) as exc:
        code = exc.code if isinstance(exc, DomainError) else "corpus_unavailable"
        return _fail(code, str(exc))
    try:
        report = run_experiment(corpus, configs)
    except CorpusError as exc:
        return _fail(exc.code, exc.message)
    for path, text in (
        (args.output, json.dumps(report, ensure_ascii=False, indent=2) + "\n"),
        (args.markdown, render_markdown(report) + "\n"),
    ):
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("w", encoding="utf-8", newline="\n") as handle:
                handle.write(text)
    summary = {
        "report_version": report["report_version"],
        "configurations": [
            {
                "name": c["name"], "threshold": c["threshold"]["threshold"],
                "precision": c["eval"]["precision"], "recall": c["eval"]["recall"], "f1": c["eval"]["f1"],
                "uncertain_share": c["eval"]["uncertain_share"],
            }
            for c in report["configurations"]
        ],
    }
    print(json.dumps(summary, ensure_ascii=False))
    return 0


def run(args: argparse.Namespace) -> int:
    handlers = {"similarity": _cmd_similarity, "topk": _cmd_topk, "evaluate": _cmd_evaluate}
    return handlers[args.command](args)
