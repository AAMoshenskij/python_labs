"""Синтетический корпус для нагрузочных замеров (не для оценки качества).

Записи генерируются детерминированно по seed: случайные программы из небольшой
грамматики (8–20 операторов), часть записей — производные более ранних записей
того же задания (копия, переименование, переформатирование). Задания имеют
общий шаблон из нескольких строк. Метки происхождения не создаются: корпус
нужен только для нагрузки.

Запуск: ``python scripts/synthetic.py N OUT.jsonl [--seed 2026] [--assignments 10]``.
"""

from __future__ import annotations

import argparse
import json
import random
import re
from collections.abc import Iterator
from pathlib import Path

NAMES = [
    "data", "items", "values", "result", "total", "count", "index", "item", "value", "acc",
    "buffer", "left", "right", "current", "parts", "words", "table", "pairs", "key", "size",
]
FUNCS = ["helper", "process", "compute", "build", "check", "transform", "merge", "parse"]
TEMPLATE = (
    "import sys\n\n\n"
    "def read_input(stream):\n"
    "    return stream.read().split()\n\n\n"
)
FOOTER = '\n\nif __name__ == "__main__":\n    print(solve(read_input(sys.stdin)))\n'


def assignments(count: int) -> list[dict[str, object]]:
    return [
        {"assignment_id": f"syn-{i:02d}", "allowed_template": TEMPLATE + FOOTER.lstrip("\n"),
         "requirements": []}
        for i in range(count)
    ]


def _expr(rng: random.Random, names: list[str]) -> str:
    a, b = rng.choice(names), rng.choice(names)
    return rng.choice([
        f"{a} + {b}", f"{a} * {rng.randint(1, 9)}", f"len({a})", f"{a}[{rng.randint(0, 3)}]",
        f"max({a}, {b})", f"{a} - {b} // {rng.randint(1, 5)}", f"sorted({a})", f"str({a})",
        f"[{b} for {b} in {a} if {b}]", f"{a}.get({b}, 0)", f"sum({a})", f"{a} % {rng.randint(2, 7)}",
    ])


def _block(rng: random.Random, names: list[str], depth: int) -> list[str]:
    pad = "    " * depth
    lines: list[str] = []
    for _ in range(rng.randint(2, 5) if depth else rng.randint(6, 14)):
        target, other = rng.choice(names), rng.choice(names)
        kind = rng.random()
        if kind < 0.45 or depth >= 2:
            lines.append(f"{pad}{target} = {_expr(rng, names)}")
        elif kind < 0.6:
            lines.append(f"{pad}{target} += {_expr(rng, names)}")
        elif kind < 0.75:
            lines.append(f"{pad}for {other} in {target}:")
            lines += _block(rng, names, depth + 1)
        elif kind < 0.9:
            lines.append(f"{pad}if {target} > {rng.randint(0, 9)}:")
            lines += _block(rng, names, depth + 1)
            if rng.random() < 0.5:
                lines.append(f"{pad}else:")
                lines += _block(rng, names, depth + 1)
        else:
            lines.append(f"{pad}{target}.append({_expr(rng, names)})")
    return lines


def program(rng: random.Random) -> str:
    names = rng.sample(NAMES, rng.randint(4, 8))
    func = rng.choice(FUNCS)
    body = [f"def {func}({names[0]}, {names[1]}):", *_block(rng, names, 1), f"    return {names[2]}", ""]
    body += ["", "def solve(data):", *_block(rng, names + ["data"], 1), f"    return {func}(data, {names[0]})"]
    return TEMPLATE + "\n".join(body) + "\n" + FOOTER


def derive(rng: random.Random, code: str) -> str:
    """Производная: копия, переименование или переформатирование с комментарием."""
    kind = rng.random()
    if kind < 0.3:
        return code
    if kind < 0.7:
        mapping = dict(zip(NAMES, rng.sample(NAMES, len(NAMES)), strict=True))
        return re.sub(r"\b(" + "|".join(NAMES) + r")\b", lambda m: mapping[m.group(1)], code)
    return code.replace("\n\n\ndef solve", "\n\n\n# решение\ndef solve").replace(" = ", "  =  ")


def records(count: int, seed: int, assignment_count: int) -> Iterator[dict[str, object]]:
    rng = random.Random(seed)
    by_assignment: dict[str, list[str]] = {}
    for number in range(count):
        assignment_id = f"syn-{number % assignment_count:02d}"
        previous = by_assignment.setdefault(assignment_id, [])
        code = derive(rng, rng.choice(previous)) if previous and rng.random() < 0.2 else program(rng)
        previous.append(code)
        yield {
            "schema_version": 1,
            "submission_id": f"syn-sub-{number:05d}",
            "student_id": f"syn-student-{rng.randrange(count):05d}",
            "assignment_id": assignment_id,
            "submitted_at": "2026-10-01T12:00:00+03:00",
            "text": "Синтетическая запись для нагрузочного замера.",
            "code": code,
            "template_id": None,
            "ai_declaration": {"used": False, "tool": None, "purpose": None, "verified_by_student": True},
        }


def write_corpus(path: Path, count: int, seed: int, assignment_count: int) -> Path:
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for record in records(count, seed, assignment_count):
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    assignments_path = path.with_suffix(".assignments.json")
    assignments_path.write_text(json.dumps(assignments(assignment_count), ensure_ascii=False), encoding="utf-8")
    return assignments_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("count", type=int)
    parser.add_argument("output", type=Path)
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--assignments", type=int, default=10)
    args = parser.parse_args()
    print(write_corpus(args.output, args.count, args.seed, args.assignments))


if __name__ == "__main__":
    main()
