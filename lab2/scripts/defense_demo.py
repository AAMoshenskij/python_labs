"""Сценарий защиты ЛР 2.

1. Этап А на учебном корпусе: точная копия, переименование, шаблон, SyntaxError, top-k.
2. Эксперимент (этап Б): версия отчёта, пороги, метрики token и AST.
3. Преподаватель добавляет новый шаблон: копия корпуса с ``extra_templates``,
   новая версия отчёта и пары, у которых изменился score или исход.

Запуск: ``python scripts/defense_demo.py [--template-file FILE] [--assignment assignment-03]``.
Без ``--template-file`` добавляется фрагмент проверки пустой строки из разбора задания 3.
Исходный корпус не меняется: правка делается во временной копии.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

from school_intake.evaluation import load_corpus, load_experiment, run_experiment
from school_intake.similarity import SimilarityConfig, build_index, compare_pair, top_k
from school_intake.similarity.config import DEFAULT_THRESHOLDS
from school_intake.sources import JSONLSource

ROOT = Path(__file__).resolve().parent.parent
CORPUS = ROOT / "data" / "corpus"
EXPERIMENT = ROOT / "configs" / "experiment.json"
DEFAULT_TEMPLATE = '''    if not text:
        return ""
'''


def title(text: str) -> None:
    print(f"\n=== {text} ===")


def stage_a() -> None:
    corpus = load_corpus(CORPUS)
    for method in ("token", "ast"):
        config = SimilarityConfig(method=method, threshold=DEFAULT_THRESHOLDS[method])  # type: ignore[arg-type]
        index, _ = build_index(JSONLSource(corpus.submissions_path), corpus.assignments, config)
        title(f"Этап А, метод {method}, порог {config.threshold}")
        for left, right, note in (
            ("sub-017", "sub-018", "точная копия"),
            ("sub-027", "sub-029", "переименование"),
            ("sub-023", "sub-024", "независимые решения на общем шаблоне"),
            ("sub-027", "sub-031", "копия с SyntaxError"),
        ):
            a, b = index.get(left), index.get(right)
            assert a is not None and b is not None
            result = compare_pair(a, b, config)
            score = "null" if result.score is None else f"{result.score:.3f}"
            raw = "null" if result.raw_score is None else f"{result.raw_score:.3f}"
            print(f"{left}–{right} ({note}): score={score}, raw={raw}, {result.signal}")
            print(f"    {result.explanation}")
        target = index.get("sub-027")
        assert target is not None
        top = top_k(target, index.group(target.assignment_id), 3, config)
        print("top-3 для sub-027:", [
            (r.right_id, None if r.score is None else round(r.score, 3)) for r in top.candidates
        ], "| версии того же студента:", [r.right_id for r in top.own_versions])


def fmt(value: float | None) -> str:
    return "null" if value is None else f"{value:.3f}"


def summary(report: dict[str, Any]) -> None:
    print(f"версия отчёта {report['report_version']}, шаблоны {report['templates_hash'][:12]}")
    for c in report["configurations"]:
        e = c["eval"]
        print(f"  {c['name']:<20} порог={c['threshold']['threshold']:.4f} P={e['precision']} "
              f"R={e['recall']:.3f} F1={e['f1']:.3f} неопределённых={e['uncertain_share']:.3f}")


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--template-file", type=Path, help="файл с новым шаблоном")
    parser.add_argument("--assignment", default="assignment-03")
    args = parser.parse_args()
    template = args.template_file.read_text(encoding="utf-8") if args.template_file else DEFAULT_TEMPLATE

    stage_a()
    configs = load_experiment(EXPERIMENT)
    title("Этап Б: эксперимент на исходном корпусе")
    base = run_experiment(load_corpus(CORPUS), configs)
    summary(base)

    title(f"Преподаватель добавляет шаблон в {args.assignment}")
    print(template)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "corpus"
        shutil.copytree(CORPUS, root)
        path = root / "assignments.json"
        assignments = json.loads(path.read_text(encoding="utf-8"))
        target = next(a for a in assignments if a["assignment_id"] == args.assignment)
        target["extra_templates"] = [*target.get("extra_templates", []), template]
        path.write_text(json.dumps(assignments, ensure_ascii=False, indent=2), encoding="utf-8")
        changed = run_experiment(load_corpus(root), configs)
    summary(changed)

    title("Пары, у которых изменился score (token и ast)")
    for name in ("token", "ast"):
        old = {p["pair_id"]: p for p in next(c for c in base["configurations"] if c["name"] == name)["pairs"]}
        new = {p["pair_id"]: p for p in next(c for c in changed["configurations"] if c["name"] == name)["pairs"]}
        for pid, before in old.items():
            after = new[pid]
            if before["score"] != after["score"] or before["outcome"] != after["outcome"]:
                print(f"  {name:<5} {pid} {before['left_id']}–{before['right_id']} ({before['relation']}, "
                      f"{before['split']}): {fmt(before['score'])} -> {fmt(after['score'])}, "
                      f"{before['outcome']} -> {after['outcome']}, общих n-грамм шаблона "
                      f"{before['template_shared']} -> {after['template_shared']}")
    print("\nScore меряет общие признаки вне разрешённых шаблонов; он не доказывает нарушение."
          " Новый шаблон меняет версию отчёта: результаты разных версий сравнивать напрямую нельзя.")


if __name__ == "__main__":
    main()
