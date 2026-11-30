"""Профиль обработки: cProfile (время по функциям) и tracemalloc (память индекса).

Запуск: ``python scripts/profile_similarity.py --label before [--size 1000] [--method token]``.
Результат — ``reports/profile_<label>_<method>.txt``. Корпус синтетический (seed 2026).
"""

from __future__ import annotations

import argparse
import cProfile
import gc
import io
import json
import platform
import pstats
import sys
import tempfile
import tracemalloc
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from synthetic import write_corpus

from school_intake.assignments import load_assignments
from school_intake.similarity import SimilarityConfig, build_index, scan_pairs
from school_intake.similarity.config import DEFAULT_THRESHOLDS
from school_intake.sources import JSONLSource


def process(corpus: Path, assignments: Path, config: SimilarityConfig, output: Path) -> int:
    index, _ = build_index(JSONLSource(corpus), load_assignments(assignments), config)
    written = 0
    with output.open("w", encoding="utf-8", newline="\n") as handle:
        for result in scan_pairs(index.groups(), config, min_score=config.threshold):
            handle.write(json.dumps(result.to_dict(), ensure_ascii=False) + "\n")
            written += 1
    return written


def index_memory(corpus: Path, assignments: Path, config: SimilarityConfig) -> str:
    """Память, которую удерживает индекс после построения (tracemalloc, без учёта временных объектов)."""
    loaded = load_assignments(assignments)
    gc.collect()
    tracemalloc.start(10)
    before = tracemalloc.take_snapshot()
    index, _ = build_index(JSONLSource(corpus), loaded, config)
    gc.collect()
    after = tracemalloc.take_snapshot()
    current, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    stats = index.stats()
    lines = [
        (
            f"Индекс: {stats.submissions} сдач, {stats.grams_total} n-грамм (с повторами), "
            f"{stats.grams_unique} уникальных по сдачам."
        ),
        f"Удерживается после построения: {current / 2**20:.2f} МБ; пик при построении: {peak / 2**20:.2f} МБ.",
        f"На сдачу: {current / stats.submissions / 1024:.1f} КБ; на n-грамму: {current / stats.grams_total:.0f} байт.",
        "",
        "Крупнейшие места удержания памяти (по строкам кода):",
    ]
    for stat in after.compare_to(before, "lineno")[:8]:
        frame = stat.traceback[0]
        lines.append(f"  {stat.size_diff / 2**20:7.2f} МБ  {Path(frame.filename).name}:{frame.lineno}")
    del index
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--label", default="run")
    parser.add_argument("--size", type=int, default=1000)
    parser.add_argument("--method", choices=["token", "ast"], default="token")
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--top", type=int, default=18)
    args = parser.parse_args()
    config = SimilarityConfig(method=args.method, threshold=DEFAULT_THRESHOLDS[args.method])

    with tempfile.TemporaryDirectory() as tmp:
        corpus = Path(tmp) / "synthetic.jsonl"
        assignments = write_corpus(corpus, args.size, args.seed, 10)
        profiler = cProfile.Profile()
        profiler.enable()
        written = process(corpus, assignments, config, Path(tmp) / "out.jsonl")
        profiler.disable()
        memory = index_memory(corpus, assignments, config)

    buffer = io.StringIO()
    stats = pstats.Stats(profiler, stream=buffer)
    stats.strip_dirs().sort_stats("tottime").print_stats(args.top)
    buffer.write("\n--- по cumulative ---\n")
    stats.sort_stats("cumulative").print_stats(args.top)
    header = (
        f"Профиль '{args.label}': {args.size} синтетических записей, 10 заданий, seed {args.seed}, "
        f"метод {args.method}, записано пар: {written}.\n"
        f"Python {platform.python_version()}, {platform.platform()}.\n\n"
    )
    text = header + memory + "\n\n--- cProfile по tottime ---\n" + buffer.getvalue()
    out = ROOT / "reports" / f"profile_{args.label}_{args.method}.txt"
    out.parent.mkdir(exist_ok=True)
    with out.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    print(out)


if __name__ == "__main__":
    main()
