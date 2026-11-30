"""Оптимизация scan_pairs не меняет смысл score: сверка с эталонным полным перебором.

Эталон — исходная реализация до оптимизации: полный ``compare_pair`` для каждой пары,
затем фильтр по ``min_score``. Оптимизированный ``scan_pairs`` должен выдавать те же
результаты в том же порядке и те же счётчики исходов по всем парам.
"""

from __future__ import annotations

import sys
from collections import Counter
from collections.abc import Iterable, Iterator
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from conftest import CORPUS_DIR, features_of
from school_intake.evaluation import load_corpus
from school_intake.similarity import (
    FeatureIndex,
    PairResult,
    SimilarityConfig,
    build_index,
    iter_pairs,
    scan_pairs,
)
from school_intake.similarity.features import FeatureSet
from school_intake.sources import JSONLSource

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from synthetic import write_corpus


def reference_scan(
    groups: Iterable[list[FeatureSet]], config: SimilarityConfig, min_score: float, counts: Counter[str]
) -> Iterator[PairResult]:
    for result in iter_pairs(groups, config):
        counts[f"{result.kind}:{result.signal}"] += 1
        if result.score is None or result.score >= min_score:
            yield result


def assert_equivalent(index: FeatureIndex, config: SimilarityConfig, min_score: float) -> int:
    expected_counts: Counter[str] = Counter()
    actual_counts: Counter[str] = Counter()
    expected = list(reference_scan(index.groups(), config, min_score, expected_counts))
    actual = list(scan_pairs(index.groups(), config, min_score=min_score, counts=actual_counts))
    assert actual == expected
    assert actual_counts == expected_counts
    return len(actual)


CONFIGS = [
    SimilarityConfig(method="token", threshold=0.27),
    SimilarityConfig(method="ast", threshold=0.59),
    SimilarityConfig(method="ast", threshold=0.59, on_syntax_error="token_fallback"),
    SimilarityConfig(method="token", threshold=0.5, exclude_template=False),
]


@pytest.mark.parametrize("config", CONFIGS, ids=["token", "ast", "ast-fallback", "token-keep-template"])
@pytest.mark.parametrize("min_score", [0.0, 0.3, 0.95])
def test_corpus_scan_matches_reference(config: SimilarityConfig, min_score: float) -> None:
    corpus = load_corpus(CORPUS_DIR)
    index, _ = build_index(JSONLSource(corpus.submissions_path), corpus.assignments, config)
    emitted = assert_equivalent(index, config, min_score)
    assert emitted > 0


@pytest.mark.parametrize("method", ["token", "ast"])
def test_synthetic_scan_matches_reference(method: str, tmp_path: Path) -> None:
    corpus = tmp_path / "synthetic.jsonl"
    assignments_path = write_corpus(corpus, 120, seed=7, assignment_count=3)
    from school_intake.assignments import load_assignments

    config = SimilarityConfig(method=method, threshold=0.3)  # type: ignore[arg-type]
    index, log = build_index(JSONLSource(corpus), load_assignments(assignments_path), config)
    assert not log.issues and len(index) == 120
    assert_equivalent(index, config, config.threshold)


CODE = st.sampled_from([
    "x = 1\n", "# только комментарий\n", "def f(a):\n    return a + 1\n",
    "def f(b):\n    return b + 1\n", "def f(a)\n    return a\n", "for i in range(3):\n    print(i)\n",
    "import sys\nprint(sys.argv)\n", "",
])


@settings(max_examples=60, deadline=None)
@given(st.lists(st.tuples(CODE, st.integers(0, 2)), min_size=2, max_size=6),
       st.sampled_from(CONFIGS), st.floats(0, 1))
def test_random_groups_scan_matches_reference(
    items: list[tuple[str, int]], config: SimilarityConfig, min_score: float
) -> None:
    group = [
        features_of(code or "pass\n", f"s{i}", f"student-{student}", method=config.method,
                    on_syntax_error=config.on_syntax_error, exclude_template=config.exclude_template,
                    threshold=config.threshold)
        for i, (code, student) in enumerate(items)
    ]
    assert_equivalent(FeatureIndex(group), config, min_score)
