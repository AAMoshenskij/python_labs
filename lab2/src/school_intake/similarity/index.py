"""In-memory индекс признаков: assignment_id -> признаки сдач в порядке поступления.

Индекс хранит только признаки (n-граммы, диапазоны строк, флаги шаблона), а не
исходный код. Потоковое чтение не делает индекс константным по памяти: его
размер растёт линейно с суммарным числом n-грамм корпуса (замеры — в REPORT.md).
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from ..errors import SimilarityError
from .features import FeatureSet


@dataclass(frozen=True, slots=True)
class IndexStats:
    submissions: int
    assignments: int
    grams_total: int  # n-граммы с повторами (длина последовательностей)
    grams_unique: int  # сумма размеров множеств по сдачам
    pairs_total: int  # число сравнений полного перебора внутри заданий
    cross_student_pairs: int


class FeatureIndex:
    def __init__(self, features: Iterable[FeatureSet] = ()) -> None:
        self._by_id: dict[str, FeatureSet] = {}
        self._groups: dict[str, list[FeatureSet]] = {}
        for item in features:
            self.add(item)

    def add(self, features: FeatureSet) -> None:
        if features.submission_id in self._by_id:
            raise SimilarityError("Сдача уже есть в индексе", field="submission_id")
        self._by_id[features.submission_id] = features
        self._groups.setdefault(features.assignment_id, []).append(features)

    def get(self, submission_id: str) -> FeatureSet | None:
        return self._by_id.get(submission_id)

    def group(self, assignment_id: str) -> list[FeatureSet]:
        return list(self._groups.get(assignment_id, ()))

    def groups(self) -> Iterator[list[FeatureSet]]:
        for assignment_id in self._groups:
            yield self.group(assignment_id)

    def __len__(self) -> int:
        return len(self._by_id)

    def __iter__(self) -> Iterator[FeatureSet]:
        return iter(self._by_id.values())

    def stats(self) -> IndexStats:
        pairs = cross = 0
        for group in self._groups.values():
            n = len(group)
            pairs += n * (n - 1) // 2
            students: dict[str, int] = {}
            for item in group:
                students[item.student_id] = students.get(item.student_id, 0) + 1
            cross += n * (n - 1) // 2 - sum(c * (c - 1) // 2 for c in students.values())
        return IndexStats(
            submissions=len(self._by_id),
            assignments=len(self._groups),
            grams_total=sum(len(f.grams) for f in self._by_id.values()),
            grams_unique=sum(len(f.gram_set) for f in self._by_id.values()),
            pairs_total=pairs,
            cross_student_pairs=cross,
        )
