"""Property-based тесты (углубление Core): симметрия и диапазон score, evidence при AST-нормализации.

Программы строятся из небольшой грамматики: структура (шаблоны операторов и
привязки имён) генерируется отдельно от имён, поэтому одну программу можно
отрисовать с двумя согласованными наборами имён — это и есть переименование.
"""

from __future__ import annotations

import keyword
from collections.abc import Mapping
from dataclasses import dataclass

from hypothesis import given, settings
from hypothesis import strategies as st

from conftest import features_of
from school_intake.similarity import SimilarityConfig, compare_pair, jaccard
from school_intake.similarity.ast_repr import ast_units
from school_intake.similarity.features import FeatureSet

SLOTS = ["n0", "n1", "n2", "n3", "n4"]  # абстрактные имена; конкретные даёт отрисовка
STATEMENTS = [
    "{a} = {i}",
    "{a} = {b} + {i}",
    "{a} += {b} * {i}",
    "for {a} in range({i}):\n    {b} = {a} * {i}",
    "if {a} > {i}:\n    {b} = {a}\nelse:\n    {b} = {i}",
    "def {f}({a}, {b}):\n    return {a} - {b}",
    "print({a}, {b})",
    "{a} = [{b} for {b} in range({i}) if {b} % 2]",
    "# комментарий {i}",
    "",
    "while {a} < {i}:\n    {a} += 1",
    "{a} = sum({b} for {b} in ({i}, {i}))",
]
FUNCTIONS = ["f0", "f1"]


@dataclass(frozen=True)
class Program:
    statements: tuple[tuple[int, str, str, int, str], ...]  # (шаблон, a, b, число, функция)

    def render(self, names: Mapping[str, str]) -> str:
        lines = [
            STATEMENTS[index].format(a=names[a], b=names[b], i=number, f=names[f])
            for index, a, b, number, f in self.statements
        ]
        return "\n".join(lines) + "\n"


@st.composite
def programs(draw: st.DrawFn) -> Program:
    statement = st.tuples(
        st.integers(0, len(STATEMENTS) - 1), st.sampled_from(SLOTS), st.sampled_from(SLOTS),
        st.integers(0, 9), st.sampled_from(FUNCTIONS),
    )
    return Program(tuple(draw(st.lists(statement, min_size=1, max_size=8))))


IDENTIFIER = st.from_regex(r"[a-z][a-z0-9_]{0,6}", fullmatch=True).filter(
    lambda s: not keyword.iskeyword(s) and s not in dir(__builtins__) and s not in ("print", "range", "sum")
)


@st.composite
def namings(draw: st.DrawFn) -> dict[str, str]:
    """Согласованное переименование: разные слоты получают разные имена."""
    keys = SLOTS + FUNCTIONS
    values = draw(st.lists(IDENTIFIER, min_size=len(keys), max_size=len(keys), unique=True))
    return dict(zip(keys, values, strict=True))


IDENTITY = {name: name for name in SLOTS + FUNCTIONS}
METHOD = st.sampled_from(["token", "ast"])


def feats(code: str, sid: str, method: str) -> FeatureSet:
    return features_of(code, sid, f"student-{sid}", method=method)


@settings(max_examples=150, deadline=None)
@given(programs(), programs(), METHOD)
def test_score_is_symmetric_and_in_range(left: Program, right: Program, method: str) -> None:
    config = SimilarityConfig(method=method)  # type: ignore[arg-type]
    a = feats(left.render(IDENTITY), "a", method)
    b = feats(right.render(IDENTITY), "b", method)
    forward, backward = compare_pair(a, b, config), compare_pair(b, a, config)
    assert forward.score == backward.score and forward.raw_score == backward.raw_score
    assert set(forward.evidence) == set(backward.evidence)
    for value in (forward.score, forward.raw_score):
        assert value is None or 0.0 <= value <= 1.0
    assert (forward.score is None) == (not (a.content_set | b.content_set))


@settings(max_examples=100, deadline=None)
@given(programs(), METHOD)
def test_self_similarity_is_one(program: Program, method: str) -> None:
    code = program.render(IDENTITY)
    a, b = feats(code, "a", method), feats(code, "b", method)
    result = compare_pair(a, b, SimilarityConfig(method=method))  # type: ignore[arg-type]
    if a.gram_set:
        assert result.score == 1.0
    else:
        assert result.score is None and result.status == "insufficient_data"


@settings(max_examples=150, deadline=None)
@given(programs(), namings())
def test_ast_normalization_preserves_structure_and_lines(program: Program, names: dict[str, str]) -> None:
    original, renamed = program.render(IDENTITY), program.render(names)
    assert [(u.text, u.line) for u in ast_units(original)] == [(u.text, u.line) for u in ast_units(renamed)]


@settings(max_examples=100, deadline=None)
@given(programs(), programs(), namings())
def test_ast_evidence_survives_renaming(left: Program, right: Program, names: dict[str, str]) -> None:
    config = SimilarityConfig(method="ast")
    other = feats(right.render(IDENTITY), "b", "ast")
    plain = compare_pair(feats(left.render(IDENTITY), "a", "ast"), other, config)
    renamed = compare_pair(feats(left.render(names), "a", "ast"), other, config)
    assert plain.score == renamed.score
    assert plain.evidence == renamed.evidence  # те же исходные строки, несмотря на другие имена
    line_count = len(left.render(IDENTITY).splitlines())
    assert all(1 <= e.start_line <= e.end_line <= line_count for e in plain.evidence if e.submission_id == "a")


@settings(max_examples=100, deadline=None)
@given(st.frozensets(st.tuples(st.integers(0, 5))), st.frozensets(st.tuples(st.integers(0, 5))))
def test_jaccard_properties(a: frozenset[tuple[int]], b: frozenset[tuple[int]]) -> None:
    value = jaccard(a, b)  # type: ignore[arg-type]
    assert value == jaccard(b, a)  # type: ignore[arg-type]
    if not a | b:
        assert value is None
    else:
        assert value == len(a & b) / len(a | b)
