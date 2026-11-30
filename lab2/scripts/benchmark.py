"""Замер wall time и peak memory обработки синтетического корпуса (этап Б).

Обработка: read -> validate -> features -> индекс -> полный перебор пар внутри заданий ->
запись в JSONL пар с score >= порога и пар с score=null (как ``school-intake similarity
--output``). Каждый прогон — отдельный процесс Python, поэтому пиковая память одного
прогона не смешивается с другими. Корпус каждого размера генерируется один раз по seed.

Запуск: ``python scripts/benchmark.py --label after [--sizes 100 1000 5000] [--repeats 3]``.
Результат — ``reports/benchmark_<label>.json``; числа зависят от машины.

Peak memory — пиковый рабочий набор процесса (Windows: PeakWorkingSetSize; Linux/macOS:
ru_maxrss), включая интерпретатор. С ``--tracemalloc`` дополнительно измеряется пик
Python-аллокаций (tracemalloc замедляет работу, поэтому это отдельные прогоны).
"""

from __future__ import annotations

import argparse
import json
import platform
import statistics
import subprocess
import sys
import tempfile
import tracemalloc
from collections import Counter
from pathlib import Path
from time import perf_counter
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from synthetic import write_corpus

from school_intake import __version__
from school_intake.assignments import load_assignments
from school_intake.similarity import SimilarityConfig, build_index, scan_pairs
from school_intake.similarity.config import DEFAULT_THRESHOLDS
from school_intake.sources import JSONLSource


def peak_rss_bytes() -> int | None:
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        counters = Counters()
        counters.cb = ctypes.sizeof(counters)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        get_info = kernel32.K32GetProcessMemoryInfo
        get_info.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        get_info.restype = wintypes.BOOL
        if get_info(kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
            return int(counters.PeakWorkingSetSize)
        return None
    import resource

    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(peak if sys.platform == "darwin" else peak * 1024)


def worker(corpus: Path, assignments_path: Path, method: str, output: Path, use_tracemalloc: bool) -> dict[str, Any]:
    if use_tracemalloc:
        tracemalloc.start()
    config = SimilarityConfig(method=method, threshold=DEFAULT_THRESHOLDS[method])  # type: ignore[arg-type]
    assignments = load_assignments(assignments_path)
    start = perf_counter()
    index, log = build_index(JSONLSource(corpus), assignments, config)
    indexed = perf_counter()
    counts: Counter[str] = Counter()
    written = 0
    with output.open("w", encoding="utf-8", newline="\n") as handle:
        for result in scan_pairs(index.groups(), config, min_score=config.threshold, counts=counts):
            handle.write(json.dumps(result.to_dict(), ensure_ascii=False) + "\n")
            written += 1
    finished = perf_counter()
    stats = index.stats()
    result: dict[str, Any] = {
        "wall_s": finished - start,
        "index_s": indexed - start,
        "compare_s": finished - indexed,
        "peak_rss_mb": (peak_rss_bytes() or 0) / 2**20,
        "submissions": stats.submissions,
        "pairs": stats.pairs_total,
        "grams_total": stats.grams_total,
        "written": written,
        "issues": len(log.issues),
        "signals": dict(sorted(counts.items())),
    }
    if use_tracemalloc:
        result["tracemalloc_peak_mb"] = tracemalloc.get_traced_memory()[1] / 2**20
        tracemalloc.stop()
    return result


def run_worker(corpus: Path, assignments: Path, method: str, output: Path, use_tracemalloc: bool) -> dict[str, Any]:
    command = [sys.executable, str(Path(__file__).resolve()), "--worker", str(corpus), str(assignments), method,
               str(output)]
    if use_tracemalloc:
        command.append("--tracemalloc")
    completed = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", check=True)
    return dict(json.loads(completed.stdout.strip().splitlines()[-1]))


def median_of(runs: list[dict[str, Any]], key: str) -> float:
    return statistics.median(run[key] for run in runs)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", nargs=4, metavar=("CORPUS", "ASSIGNMENTS", "METHOD", "OUTPUT"))
    parser.add_argument("--tracemalloc", action="store_true")
    parser.add_argument("--label", default="run")
    parser.add_argument("--sizes", type=int, nargs="+", default=[100, 1000, 5000])
    parser.add_argument("--methods", nargs="+", default=["token", "ast"])
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--assignments", type=int, default=10)
    args = parser.parse_args()

    if args.worker:
        corpus, assignments, method, output = args.worker
        print(json.dumps(worker(Path(corpus), Path(assignments), method, Path(output), args.tracemalloc)))
        return

    results: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory() as tmp:
        for size in args.sizes:
            corpus = Path(tmp) / f"synthetic_{size}.jsonl"
            assignments = write_corpus(corpus, size, args.seed, args.assignments)
            for method in args.methods:
                runs = [run_worker(corpus, assignments, method, Path(tmp) / "out.jsonl", False)
                        for _ in range(args.repeats)]
                memory = [run_worker(corpus, assignments, method, Path(tmp) / "out.jsonl", True)
                          for _ in range(args.repeats)] if args.tracemalloc else []
                row = {
                    "size": size, "method": method, "repeats": args.repeats,
                    "median_wall_s": median_of(runs, "wall_s"),
                    "median_index_s": median_of(runs, "index_s"),
                    "median_compare_s": median_of(runs, "compare_s"),
                    "median_peak_rss_mb": median_of(runs, "peak_rss_mb"),
                    "wall_s_runs": [round(r["wall_s"], 3) for r in runs],
                    "pairs": runs[0]["pairs"], "grams_total": runs[0]["grams_total"],
                    "written": runs[0]["written"], "signals": runs[0]["signals"],
                }
                if memory:
                    row["median_tracemalloc_peak_mb"] = median_of(memory, "tracemalloc_peak_mb")
                results.append(row)
                print(json.dumps(row, ensure_ascii=False), file=sys.stderr)

    report = {
        "label": args.label,
        "package_version": __version__,
        "environment": {
            "python": platform.python_version(), "implementation": platform.python_implementation(),
            "platform": platform.platform(), "processor": platform.processor(), "machine": platform.machine(),
        },
        "parameters": {
            "seed": args.seed, "assignments": args.assignments, "repeats": args.repeats, "ngram_size": 3,
            "thresholds": DEFAULT_THRESHOLDS, "output": "пары с score >= порога и score=null в JSONL",
            "statistic": "медиана по повторам; каждый повтор — отдельный процесс",
        },
        "results": results,
    }
    out = ROOT / "reports" / f"benchmark_{args.label}.json"
    out.parent.mkdir(exist_ok=True)
    with out.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(out)


if __name__ == "__main__":
    main()
