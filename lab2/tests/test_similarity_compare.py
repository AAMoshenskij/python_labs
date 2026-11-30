"""Сравнение пар и top-k: обязательные проверки ЛР 2 и приёмка этапа А."""

from __future__ import annotations

import pytest

from conftest import CORPUS_DIR, features_of
from school_intake.errors import SimilarityError
from school_intake.evaluation import load_corpus
from school_intake.similarity import (
    FeatureIndex,
    SimilarityConfig,
    build_index,
    compare_pair,
    iter_pairs,
    jaccard,
    top_k,
)
from school_intake.similarity.features import FeatureSet
from school_intake.sources import JSONLSource

METHODS = ["token", "ast"]

SOLUTION = (
    "from typing import Iterable\n\n"
    "def solve(values: Iterable[int]) -> int:\n"
    "    return sum(x * x for x in values if x >= 0)\n"
)
RENAMED = SOLUTION.replace("values", "items").replace("x", "item")
INDEPENDENT = (
    "from typing import Iterable\n\n"
    "def solve(values: Iterable[int]) -> int:\n"
    "    result = 0\n"
    "    for value in values:\n"
    "        if value >= 0:\n"
    "            result += value ** 2\n"
    "    return result\n"
)
TEMPLATE = (
    "import sys\n\n\n"
    "def read_words(stream):\n"
    "    return stream.read().lower().split()\n\n\n"
    "def main():\n"
    "    words = read_words(sys.stdin)\n"
    "    for word, count in top_words(words, 3):\n"
    "        print(word, count)\n\n\n"
    'if __name__ == "__main__":\n'
    "    main()\n"
)
TEMPLATE_A = TEMPLATE + (
    "\n\ndef top_words(words, n):\n"
    "    counts = {}\n"
    "    for w in words:\n"
    "        counts[w] = counts.get(w, 0) + 1\n"
    "    return sorted(counts.items(), key=lambda kv: -kv[1])[:n]\n"
)
TEMPLATE_B = TEMPLATE + (
    "\n\ndef top_words(words, n):\n"
    "    unique = sorted(set(words))\n"
    "    unique.sort(key=words.count, reverse=True)\n"
    "    return [(u, words.count(u)) for u in unique[:n]]\n"
)


def pair(
    left_code: str, right_code: str, method: str = "token", *, template: str = "", **options: object
) -> tuple[FeatureSet, FeatureSet, SimilarityConfig]:
    config = SimilarityConfig(method=method, **options)  # type: ignore[arg-type]
    left = features_of(left_code, "sub-a", "student-a", method=method, template=template, **options)
    right = features_of(right_code, "sub-b", "student-b", method=method, template=template, **options)
    return left, right, config


def test_jaccard_definition() -> None:
    a, b = frozenset({("a",), ("b",), ("c",)}), frozenset({("b",), ("c",), ("d",)})
    assert jaccard(a, b) == 2 / 4
    assert jaccard(frozenset(), frozenset()) is None
    assert jaccard(a, frozenset()) == 0.0


@pytest.mark.parametrize("method", METHODS)
def test_identical_code_gets_maximum_score(method: str) -> None:
    result = compare_pair(*pair(SOLUTION, SOLUTION, method))
    assert result.status == "ok" and result.score == 1.0 and result.review_required
    assert result.evidence and result.shared == result.union > 0


@pytest.mark.parametrize("method", METHODS)
def test_formatting_change_keeps_maximum_score(method: str) -> None:
    reformatted = SOLUTION.replace("x * x", "x*x").replace("def ", "# комментарий\ndef ")
    assert compare_pair(*pair(SOLUTION, reformatted, method)).score == 1.0


def test_renamed_variables_token_vs_ast() -> None:
    token = compare_pair(*pair(SOLUTION, RENAMED, "token"))
    ast = compare_pair(*pair(SOLUTION, RENAMED, "ast"))
    assert token.score is not None and token.score < 0.5
    assert ast.score == 1.0


@pytest.mark.parametrize("method", METHODS)
def test_independent_solutions_are_below_default_threshold(method: str) -> None:
    result = compare_pair(*pair(SOLUTION, INDEPENDENT, method, threshold=0.6))
    assert result.status == "ok" and result.score is not None and result.score < 0.35
    assert result.signal == "below_threshold"


@pytest.mark.parametrize("method", METHODS)
def test_allowed_template_is_explained_not_accused(method: str) -> None:
    with_template = compare_pair(*pair(TEMPLATE_A, TEMPLATE_B, method, template=TEMPLATE, threshold=0.5))
    without = compare_pair(*pair(TEMPLATE_A, TEMPLATE_B, method, template=TEMPLATE, threshold=0.5,
                                 exclude_template=False))
    assert with_template.raw_score is not None and with_template.score is not None
    assert with_template.score < with_template.raw_score
    assert with_template.template_shared > 0 and with_template.template_evidence
    assert "шаблона" in with_template.explanation and "не входят" in with_template.explanation
    assert not with_template.review_required
    assert without.score == with_template.raw_score and "exclude_template=false" in without.explanation


@pytest.mark.parametrize("method", METHODS)
def test_only_template_gives_insufficient_data(method: str) -> None:
    result = compare_pair(*pair(TEMPLATE, TEMPLATE, method, template=TEMPLATE))
    assert result.status == "insufficient_data" and result.score is None
    assert result.signal == "uncertain" and not result.review_required
    assert result.raw_score == 1.0 and "шаблону" in result.explanation


@pytest.mark.parametrize("method", METHODS)
def test_empty_features_give_null_score(method: str) -> None:
    both_empty = compare_pair(*pair("# комментарий\n", "\n\n# другой\n", method))
    assert both_empty.status == "insufficient_data" and both_empty.score is None
    assert both_empty.signal == "uncertain" and both_empty.evidence == ()
    one_empty = compare_pair(*pair("# комментарий\n", SOLUTION, method))
    assert one_empty.score == 0.0 and one_empty.status == "ok"


def test_syntax_error_handling() -> None:
    broken = SOLUTION.replace("-> int:", "-> int")
    token = compare_pair(*pair(SOLUTION, broken, "token"))
    assert token.status == "ok" and token.score is not None and token.score > 0.8

    ast = compare_pair(*pair(SOLUTION, broken, "ast"))
    assert ast.status == "invalid_code" and ast.score is None and ast.signal == "uncertain"
    assert "SyntaxError" in ast.explanation and "строка 3" in ast.explanation

    fallback = compare_pair(*pair(SOLUTION, broken, "ast", on_syntax_error="token_fallback"))
    assert fallback.fallback and fallback.method == "token"
    assert fallback.score == token.score  # обе стороны сравнены токенами
    assert "token_fallback" in fallback.explanation


def test_self_match_and_other_assignment_are_rejected() -> None:
    config = SimilarityConfig()
    left = features_of(SOLUTION, "sub-a", "student-a")
    with pytest.raises(SimilarityError):
        compare_pair(left, left, config)
    other = features_of(SOLUTION, "sub-b", "student-b", assignment_id="assignment-02")
    with pytest.raises(SimilarityError):
        compare_pair(left, other, config)


def test_repeated_version_of_student_is_separate() -> None:
    config = SimilarityConfig()
    v1 = features_of(SOLUTION, "sub-1", "student-a")
    v2 = features_of(SOLUTION, "sub-2", "student-a")
    other = features_of(SOLUTION, "sub-3", "student-b")
    result = compare_pair(v1, v2, config)
    assert result.kind == "same_student" and result.signal == "not_applicable" and result.score == 1.0
    assert not result.review_required
    kinds = {(r.left_id, r.right_id): r.kind for r in iter_pairs([[v1, v2, other]], config)}
    assert kinds == {("sub-1", "sub-2"): "same_student", ("sub-1", "sub-3"): "cross_student",
                     ("sub-2", "sub-3"): "cross_student"}
    top = top_k(v1, [v1, v2, other], 5, config)
    assert [r.right_id for r in top.candidates] == ["sub-3"]
    assert [r.right_id for r in top.own_versions] == ["sub-2"]


def test_symmetry_of_score_and_evidence() -> None:
    left, right, config = pair(SOLUTION, INDEPENDENT)
    forward, backward = compare_pair(left, right, config), compare_pair(right, left, config)
    assert forward.score == backward.score and forward.raw_score == backward.raw_score
    assert set(forward.evidence) == set(backward.evidence)


# --- корпус: top-k, evidence ----------------------------------------------------------


@pytest.fixture(scope="module")
def corpus_indexes() -> dict[str, tuple[FeatureIndex, SimilarityConfig]]:
    corpus = load_corpus(CORPUS_DIR)
    result = {}
    for method in METHODS:
        config = SimilarityConfig(method=method)  # type: ignore[arg-type]
        index, log = build_index(JSONLSource(corpus.submissions_path), corpus.assignments, config)
        assert not log.issues
        result[method] = (index, config)
    return result


@pytest.mark.parametrize("method", METHODS)
def test_topk_excludes_self_and_other_assignments(
    method: str, corpus_indexes: dict[str, tuple[FeatureIndex, SimilarityConfig]]
) -> None:
    index, config = corpus_indexes[method]
    for target in index:
        result = top_k(target, list(index), 5, config)  # передаём весь корпус: фильтр внутри top_k
        assert len(result.candidates) <= 5
        for item in result.candidates + result.own_versions:
            other = item.right_id if item.left_id == target.submission_id else item.left_id
            assert other != target.submission_id
            other_features = index.get(other)
            assert other_features is not None and other_features.assignment_id == target.assignment_id
        assert all(index.get(r.right_id).student_id != target.student_id  # type: ignore[union-attr]
                   for r in result.candidates)
        scores = [r.score for r in result.candidates]
        known = [s for s in scores if s is not None]
        assert known == sorted(known, reverse=True)
        assert scores[: len(known)] == known  # null — в конце


def test_topk_validates_k(corpus_indexes: dict[str, tuple[FeatureIndex, SimilarityConfig]]) -> None:
    index, config = corpus_indexes["token"]
    target = index.get("sub-001")
    assert target is not None
    with pytest.raises(SimilarityError):
        top_k(target, index.group(target.assignment_id), 0, config)


def test_exact_copy_is_top_candidate(corpus_indexes: dict[str, tuple[FeatureIndex, SimilarityConfig]]) -> None:
    index, config = corpus_indexes["token"]
    target = index.get("sub-017")
    assert target is not None
    first = top_k(target, index.group(target.assignment_id), 3, config).candidates[0]
    assert first.right_id == "sub-018" and first.score == 1.0


@pytest.mark.parametrize("method", METHODS)
def test_evidence_points_to_existing_lines(
    method: str, corpus_indexes: dict[str, tuple[FeatureIndex, SimilarityConfig]]
) -> None:
    index, config = corpus_indexes[method]
    count = 0
    for result in iter_pairs(index.groups(), config):
        for item in result.evidence + result.template_evidence:
            features = index.get(item.submission_id)
            assert features is not None and item.submission_id in (result.left_id, result.right_id)
            assert 1 <= item.start_line <= item.end_line <= features.line_count
            count += 1
        if result.status == "ok" and result.shared:
            assert {e.submission_id for e in result.evidence} == {result.left_id, result.right_id}
        assert result.score is None or 0.0 <= result.score <= 1.0
    assert count > 0


def test_corpus_pairs_counts(corpus_indexes: dict[str, tuple[FeatureIndex, SimilarityConfig]]) -> None:
    index, config = corpus_indexes["token"]
    stats = index.stats()
    results = list(iter_pairs(index.groups(), config))
    assert len(results) == stats.pairs_total
    assert sum(r.kind == "cross_student" for r in results) == stats.cross_student_pairs
    assert {(r.left_id, r.right_id) for r in results if r.kind == "same_student"} == {
        ("sub-001", "sub-012"), ("sub-027", "sub-032"),
    }
