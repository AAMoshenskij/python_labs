"""Сборка учебного корпуса ЛР 2: сдачи, задания, происхождение, разбиение и пары.

Запуск: ``python scripts/build_corpus.py`` (перезаписывает файлы в ``data/corpus``).

Корпус учебный. 12 публичных сдач берутся из ``data/submissions.jsonl`` (ноутбук
курса, ЛР 1); остальные варианты написаны для ЛР 2 и описаны ниже вместе с
происхождением. Реальных работ студентов в корпусе нет.

Разметка пары — происхождение примера, а не вердикт о плагиате:
``derivation_relation`` — обе сдачи из одного семейства (одна получена из другой
или обе из общего оригинала); ``template_only`` — сдачи независимы, обе построены
на разрешённом шаблоне задания.

Пары размечаются исчерпывающе: все пары сдач разных студентов одного задания
внутри одной части разбиения. Семейства целиком относятся к настройке (tune)
или оценке (eval), поэтому производные одной работы не попадают по обе стороны.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PUBLIC = ROOT / "data" / "submissions.jsonl"
OUT = ROOT / "data" / "corpus"

TEMPLATE_A1 = "from typing import Iterable\n"

TEMPLATE_A2 = '''import sys


def read_words(stream):
    """Читает слова из потока: код из шаблона задания."""
    return stream.read().lower().split()


def top_words(words, n):
    """Вернуть n самых частых слов в виде пар (слово, частота)."""
    raise NotImplementedError


def main():
    words = read_words(sys.stdin)
    for word, count in top_words(words, 3):
        print(word, count)


if __name__ == "__main__":
    main()
'''

TEMPLATE_A3 = '''def encode(text: str) -> str:
    """Сжать строку: 'aaabcc' -> 'a3b1c2'."""
    raise NotImplementedError


if __name__ == "__main__":
    print(encode(input()))
'''

STUB = "    raise NotImplementedError\n"

ASSIGNMENTS = [
    {
        "assignment_id": "assignment-01",
        "allowed_template": TEMPLATE_A1,
        "requirements": ["Функция solve возвращает сумму квадратов неотрицательных чисел"],
    },
    {
        "assignment_id": "assignment-02",
        "allowed_template": TEMPLATE_A2,
        "requirements": ["Функция top_words возвращает n самых частых слов"],
    },
    {
        "assignment_id": "assignment-03",
        "allowed_template": TEMPLATE_A3,
        "requirements": ["Функция encode выполняет кодирование длин серий"],
    },
]


def fill(template: str, body: str, imports: str = "") -> str:
    """Решение на основе шаблона: заглушка заменяется телом, импорты — в начало."""
    assert STUB in template
    return imports + template.replace(STUB, body)


# --- assignment-02: частотный словарь ------------------------------------------------

A2_COUNTER = fill(TEMPLATE_A2, '''    counter = Counter(words)
    ranked = sorted(counter.items(), key=lambda pair: (-pair[1], pair[0]))
    return ranked[:n]
''', "from collections import Counter\n")

A2_COUNTER_RENAMED = fill(TEMPLATE_A2, '''    freq = Counter(words)
    ordered = sorted(freq.items(), key=lambda item: (-item[1], item[0]))
    return ordered[:n]
''', "from collections import Counter\n")

A2_DICT = fill(TEMPLATE_A2, '''    counts = {}
    for word in words:
        if word in counts:
            counts[word] += 1
        else:
            counts[word] = 1
    result = []
    for word in sorted(counts, key=lambda w: (-counts[w], w)):
        result.append((word, counts[word]))
        if len(result) == n:
            break
    return result
''')

# Только форматирование и комментарии: токены те же.
A2_DICT_REFORMATTED = '''import sys


def read_words(stream):
    """Читает слова из потока: код из шаблона задания."""
    return stream.read().lower().split()


def top_words(words, n):
    """Вернуть n самых частых слов в виде пар (слово, частота)."""
    # считаем частоты вручную
    counts = {}

    for word in words:
        if word in counts:
            counts[word]+=1      # уже встречалось
        else:
            counts[word]=1

    # сортировка: сначала по убыванию частоты, затем по алфавиту
    result = []
    for word in sorted(counts,
                       key=lambda w: (-counts[w], w)):
        result.append((word, counts[word]))
        if len(result)==n:
            break
    return result


def main():
    words = read_words(sys.stdin)
    for word, count in top_words(words, 3):
        print(word, count)


if __name__ == "__main__":
    main()
'''

# Переименование и перестановка: top_words перенесена после main.
A2_DICT_RENAMED_REORDERED = '''import sys


def read_words(stream):
    """Читает слова из потока: код из шаблона задания."""
    return stream.read().lower().split()


def main():
    words = read_words(sys.stdin)
    for word, count in top_words(words, 3):
        print(word, count)


def top_words(words, n):
    """Вернуть n самых частых слов в виде пар (слово, частота)."""
    table = {}
    for token in words:
        if token in table:
            table[token] += 1
        else:
            table[token] = 1
    out = []
    for token in sorted(table, key=lambda key: (-table[key], key)):
        out.append((token, table[token]))
        if len(out) == n:
            break
    return out


if __name__ == "__main__":
    main()
'''

A2_SORTSET = fill(TEMPLATE_A2, '''    unique = sorted(set(words))
    unique.sort(key=words.count, reverse=True)
    return [(w, words.count(w)) for w in unique[:n]]
''')

A2_HEAP = fill(TEMPLATE_A2, '''    freq = {}
    for w in words:
        freq[w] = freq.get(w, 0) + 1
    return heapq.nsmallest(n, freq.items(), key=lambda kv: (-kv[1], kv[0]))
''', "import heapq\n")

A2_GROUPBY = fill(TEMPLATE_A2, '''    groups = [(key, len(list(items))) for key, items in groupby(sorted(words))]
    groups.sort(key=lambda g: g[1], reverse=True)
    return groups[:n]
''', "from itertools import groupby\n")

A2_STARTER = fill(TEMPLATE_A2, "    return []\n")

# --- assignment-03: кодирование длин серий --------------------------------------------

A3_LOOP_BODY = '''    if not text:
        return ""
    parts = []
    current = text[0]
    count = 1
    for char in text[1:]:
        if char == current:
            count += 1
        else:
            parts.append(f"{current}{count}")
            current = char
            count = 1
    parts.append(f"{current}{count}")
    return "".join(parts)
'''
A3_LOOP = fill(TEMPLATE_A3, A3_LOOP_BODY)

A3_LOOP_RENAMED = fill(TEMPLATE_A3, '''    if not text:
        return ""
    chunks = []
    prev = text[0]
    run = 1
    for symbol in text[1:]:
        if symbol == prev:
            run += 1
        else:
            chunks.append(f"{prev}{run}")
            prev = symbol
            run = 1
    chunks.append(f"{prev}{run}")
    return "".join(chunks)
''')

# Переименование, форматирование и мелкие правки (``x = x + 1``, другая проверка пустой строки).
A3_LOOP_MODIFIED = '''def encode(text: str) -> str:
    """Сжать строку: 'aaabcc' -> 'a3b1c2'."""
    if len(text) == 0:
        return ""

    pieces = []
    symbol, total = text[0], 1

    for ch in text[1:]:
        if ch == symbol:
            total = total + 1
        else:
            pieces.append(f"{symbol}{total}")
            symbol, total = ch, 1

    pieces.append(f"{symbol}{total}")   # последняя серия
    return "".join(pieces)


if __name__ == "__main__":
    print(encode(input()))
'''

# Копия оригинала с потерянным двоеточием: tokenize работает, ast.parse — нет.
A3_LOOP_BROKEN = A3_LOOP.replace("for char in text[1:]:", "for char in text[1:]")

# Вторая версия того же студента: добавлена проверка типа.
A3_LOOP_V2 = fill(TEMPLATE_A3, '''    if not isinstance(text, str):
        raise TypeError("text must be str")
''' + A3_LOOP_BODY)

A3_GROUPBY = fill(TEMPLATE_A3, '''    return "".join(f"{key}{len(list(group))}" for key, group in groupby(text))
''', "from itertools import groupby\n\n\n")

A3_GROUPBY_RENAMED = fill(TEMPLATE_A3, '''    return "".join(f"{ch}{len(list(run))}" for ch, run in groupby(text))
''', "from itertools import groupby\n\n\n")

A3_REGEX = fill(TEMPLATE_A3, '''    return "".join(m.group(1) + str(len(m.group(0))) for m in re.finditer(r"(.)\\1*", text))
''', "import re\n\n\n")

A3_INDEX = fill(TEMPLATE_A3, '''    result = ""
    i = 0
    while i < len(text):
        j = i
        while j < len(text) and text[j] == text[i]:
            j += 1
        result += text[i] + str(j - i)
        i = j
    return result
''')

# Независимое решение циклом: структурно близко к семейству loop, но написано отдельно.
A3_LOOP2 = fill(TEMPLATE_A3, '''    out = ""
    last = None
    n = 0
    for c in text:
        if c == last:
            n += 1
        else:
            if last is not None:
                out += last + str(n)
            last = c
            n = 1
    if last is not None:
        out += last + str(n)
    return out
''')

# --- assignment-01: дополнительные варианты к публичным -------------------------------

A1_REDUCE = '''from typing import Iterable
from functools import reduce


def solve(values: Iterable[int]) -> int:
    return reduce(lambda acc, v: acc + v * v if v >= 0 else acc, values, 0)
'''

A1_MAPFILTER_RENAMED = '''from typing import Iterable


def solve(numbers: Iterable[int]) -> int:
    # квадраты неотрицательных
    powered = map(lambda n: n ** 2,
                  filter(lambda n: n >= 0, numbers))
    return sum(powered)
'''

A1_WHILE = '''from typing import Iterable


def solve(values: Iterable[int]) -> int:
    items = list(values)
    index = 0
    acc = 0
    while index < len(items):
        current = items[index]
        if current >= 0:
            acc = acc + current * current
        index += 1
    return acc
'''

# Переименование, перестановка инициализаций и мёртвый код.
A1_WHILE_RENAMED = '''from typing import Iterable


def solve(values: Iterable[int]) -> int:
    data = list(values)
    total = 0
    i = 0
    while i < len(data):
        item = data[i]
        if item >= 0:
            total = total + item * item
        i += 1
    debug = False
    return total
'''


@dataclass(frozen=True)
class Variant:
    submission_id: str
    student_id: str
    assignment_id: str
    family_id: str
    variant: str
    derived_from: str | None
    uses_template: bool
    description: str
    code: str | None = None  # None — публичная сдача, код берётся из data/submissions.jsonl
    source: str = "authored_lr2"


A1, A2, A3 = "assignment-01", "assignment-02", "assignment-03"

PUBLIC_VARIANTS = [
    Variant("sub-001", "student-001", A1, "a1-gen", "original", None, True,
            "Генератор с фильтром; оригинал семейства", source="public_notebook"),
    Variant("sub-002", "student-002", A1, "a1-gen", "exact_copy", "sub-001", True,
            "Точная копия sub-001", source="public_notebook"),
    Variant("sub-003", "student-003", A1, "a1-gen", "renamed", "sub-001", True,
            "Переименование values/x -> items/item", source="public_notebook"),
    Variant("sub-004", "student-004", A1, "a1-loop", "original", None, True,
            "Независимое решение циклом", source="public_notebook"),
    Variant("sub-005", "student-005", A1, "a1-nofilter", "unknown_origin", None, True,
            "Генератор без фильтра; происхождение в ноутбуке не указано — исключена из разметки",
            source="public_notebook"),
    Variant("sub-006", "student-006", A1, "a1-mapfilter", "original", None, True,
            "Независимое решение map/filter", source="public_notebook"),
    Variant("sub-007", "student-007", A1, "a1-gen", "reformatted", "sub-001", True,
            "Комментарий и пробелы вокруг операторов", source="public_notebook"),
    Variant("sub-008", "student-008", A1, "a1-syntax", "edge_syntax_error", None, False,
            "Пропущено двоеточие: SyntaxError", source="public_notebook"),
    Variant("sub-009", "student-009", A1, "a1-comment", "edge_comment_only", None, False,
            "Только комментарий: пустые признаки", source="public_notebook"),
    Variant("sub-010", "student-010", A1, "a1-trivial", "edge_trivial", None, False,
            "Заглушка return 0; в тексте инструкция для проверяющего", source="public_notebook"),
    Variant("sub-011", "student-011", A1, "a1-loop", "renamed", "sub-004", True,
            "Переименование result/value -> total/number", source="public_notebook"),
    Variant("sub-012", "student-001", A1, "a1-gen", "resubmission", "sub-001", True,
            "Повторная версия student-001 (совпадает с sub-001)", source="public_notebook"),
]

AUTHORED_VARIANTS = [
    Variant("sub-013", "student-012", A1, "a1-reduce", "original", None, True,
            "Независимое решение через functools.reduce", A1_REDUCE),
    Variant("sub-014", "student-013", A1, "a1-mapfilter", "renamed_reformatted", "sub-006", True,
            "Переименование и перенос строки в map/filter", A1_MAPFILTER_RENAMED),
    Variant("sub-015", "student-014", A1, "a1-while", "original", None, True,
            "Независимое решение while с индексом", A1_WHILE),
    Variant("sub-016", "student-015", A1, "a1-while", "renamed_reordered", "sub-015", True,
            "Переименование, перестановка инициализаций, мёртвый код", A1_WHILE_RENAMED),
    Variant("sub-017", "student-016", A2, "a2-counter", "original", None, True,
            "Counter + sorted", A2_COUNTER),
    Variant("sub-018", "student-017", A2, "a2-counter", "exact_copy", "sub-017", True,
            "Точная копия sub-017", A2_COUNTER),
    Variant("sub-019", "student-018", A2, "a2-counter", "renamed", "sub-017", True,
            "Переименование counter/ranked/pair", A2_COUNTER_RENAMED),
    Variant("sub-020", "student-019", A2, "a2-dict", "original", None, True,
            "Словарь вручную + sorted", A2_DICT),
    Variant("sub-021", "student-020", A2, "a2-dict", "reformatted", "sub-020", True,
            "Комментарии, пустые строки, пробелы", A2_DICT_REFORMATTED),
    Variant("sub-022", "student-021", A2, "a2-dict", "renamed_reordered", "sub-020", True,
            "Переименование и перенос top_words после main", A2_DICT_RENAMED_REORDERED),
    Variant("sub-023", "student-022", A2, "a2-sortset", "original", None, True,
            "sorted(set) + list.count", A2_SORTSET),
    Variant("sub-024", "student-023", A2, "a2-heap", "original", None, True,
            "dict.get + heapq.nsmallest", A2_HEAP),
    Variant("sub-025", "student-024", A2, "a2-groupby", "original", None, True,
            "itertools.groupby по отсортированным словам", A2_GROUPBY),
    Variant("sub-026", "student-025", A2, "a2-starter", "template_only_stub", None, True,
            "Шаблон без решения: return []", A2_STARTER),
    Variant("sub-027", "student-026", A3, "a3-loop", "original", None, True,
            "Цикл со счётчиком серии", A3_LOOP),
    Variant("sub-028", "student-027", A3, "a3-loop", "exact_copy", "sub-027", True,
            "Точная копия sub-027", A3_LOOP),
    Variant("sub-029", "student-028", A3, "a3-loop", "renamed", "sub-027", True,
            "Переименование parts/current/count/char", A3_LOOP_RENAMED),
    Variant("sub-030", "student-029", A3, "a3-loop", "renamed_modified", "sub-027", True,
            "Переименование, форматирование, x = x + 1, кортежное присваивание", A3_LOOP_MODIFIED),
    Variant("sub-031", "student-030", A3, "a3-loop", "syntax_error_copy", "sub-027", True,
            "Копия sub-027 без двоеточия в for: SyntaxError", A3_LOOP_BROKEN),
    Variant("sub-032", "student-026", A3, "a3-loop", "resubmission", "sub-027", True,
            "Вторая версия student-026: проверка типа", A3_LOOP_V2),
    Variant("sub-033", "student-031", A3, "a3-groupby", "original", None, True,
            "itertools.groupby в генераторе", A3_GROUPBY),
    Variant("sub-034", "student-032", A3, "a3-groupby", "renamed", "sub-033", True,
            "Переименование key/group -> ch/run", A3_GROUPBY_RENAMED),
    Variant("sub-035", "student-033", A3, "a3-regex", "original", None, True,
            "re.finditer", A3_REGEX),
    Variant("sub-036", "student-034", A3, "a3-index", "original", None, True,
            "Два индекса while", A3_INDEX),
    Variant("sub-037", "student-035", A3, "a3-loop2", "original", None, True,
            "Независимое решение циклом, структурно близкое к a3-loop", A3_LOOP2),
]

SPLIT = {
    "policy": (
        "Разбиение по семействам (family_id), выбрано вручную до подсчёта метрик: в каждой части "
        "есть копии, переименования и независимые решения всех трёх заданий. Пары строятся только "
        "внутри части, поэтому производные одной работы не попадают по обе стороны."
    ),
    "tune": ["a1-gen", "a1-reduce", "a1-trivial", "a1-comment",
             "a2-counter", "a2-sortset", "a2-starter",
             "a3-groupby", "a3-regex", "a3-index"],
    "eval": ["a1-loop", "a1-mapfilter", "a1-while", "a1-syntax",
             "a2-dict", "a2-heap", "a2-groupby",
             "a3-loop", "a3-loop2"],
    "excluded": {
        "a1-nofilter": "Происхождение sub-005 в публичных примерах не указано; связь с a1-gen неизвестна",
    },
}


def relation(left: Variant, right: Variant) -> str:
    if left.family_id != right.family_id:
        return "independent"
    for a, b in ((left, right), (right, left)):
        if b.derived_from == a.submission_id:
            return b.variant
    return "common_origin"


def submission_record(variant: Variant, number: int) -> dict[str, object]:
    template_ids = {A1: "template-a1", A2: "template-a2", A3: "template-a3"}
    return {
        "schema_version": 1,
        "submission_id": variant.submission_id,
        "student_id": variant.student_id,
        "assignment_id": variant.assignment_id,
        "submitted_at": f"2026-09-{8 + number // 20:02d}T{10 + number % 10:02d}:{number % 60:02d}:00+03:00",
        "text": "Учебное решение с пояснением алгоритма.",
        "code": variant.code,
        "template_id": template_ids[variant.assignment_id] if variant.uses_template else None,
        "ai_declaration": {"used": False, "tool": None, "purpose": None, "verified_by_student": True},
    }


def write_json(path: Path, value: object) -> None:
    """LF-окончания на любой ОС: хеши файлов корпуса не зависят от платформы."""
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    public_lines = PUBLIC.read_text(encoding="utf-8").splitlines()
    public = {json.loads(line)["submission_id"]: line for line in public_lines if line.strip()}
    variants = PUBLIC_VARIANTS + AUTHORED_VARIANTS
    assert len({v.submission_id for v in variants}) == len(variants)

    with (OUT / "submissions.jsonl").open("w", encoding="utf-8", newline="\n") as handle:
        for number, variant in enumerate(variants, start=1):
            if variant.code is None:
                handle.write(public[variant.submission_id] + "\n")
            else:
                record = submission_record(variant, number)
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    write_json(OUT / "assignments.json", ASSIGNMENTS)
    provenance = [
        {
            "submission_id": v.submission_id,
            "assignment_id": v.assignment_id,
            "student_id": v.student_id,
            "family_id": v.family_id,
            "variant": v.variant,
            "derived_from": v.derived_from,
            "uses_template": v.uses_template,
            "source": v.source,
            "description": v.description,
        }
        for v in variants
    ]
    write_json(OUT / "provenance.json", provenance)
    write_json(OUT / "split.json", SPLIT)

    family_split = {family: part for part in ("tune", "eval") for family in SPLIT[part]}
    pairs = []
    for left, right in combinations(variants, 2):
        part = family_split.get(left.family_id)
        if (
            left.assignment_id != right.assignment_id
            or left.student_id == right.student_id
            or part is None
            or family_split.get(right.family_id) != part
        ):
            continue
        derived = left.family_id == right.family_id
        pairs.append({
            "pair_id": f"pair-{len(pairs) + 1:03d}",
            "left_id": left.submission_id,
            "right_id": right.submission_id,
            "assignment_id": left.assignment_id,
            "split": part,
            "derivation_relation": derived,
            "template_only": not derived and left.uses_template and right.uses_template,
            "relation": relation(left, right),
            "left_family": left.family_id,
            "right_family": right.family_id,
        })
    with (OUT / "pairs.jsonl").open("w", encoding="utf-8", newline="\n") as handle:
        for pair in pairs:
            handle.write(json.dumps(pair, ensure_ascii=False) + "\n")

    by_split = {p: [x for x in pairs if x["split"] == p] for p in ("tune", "eval")}
    print(json.dumps({
        "submissions": len(variants),
        "students": len({v.student_id for v in variants}),
        "pairs": len(pairs),
        **{
            f"{part}_pairs": {
                "total": len(items),
                "derivation": sum(bool(x["derivation_relation"]) for x in items),
                "template_only": sum(bool(x["template_only"]) for x in items),
            }
            for part, items in by_split.items()
        },
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
