"""Метрики обнаружения учебного отношения derivation_relation и выбор порога.

Исход пары: ``review_required`` (score >= порога), ``below_threshold`` или
``uncertain`` (score=null: недостаточно данных или код не разобран).
Неопределённые пары не считаются сигналом: в матрице ошибок они вынесены
в отдельный столбец, а в recall учитываются как пропуск (знаменатель —
все пары с derivation_relation=true). Их доля приводится отдельно.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import Any


def _ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


@dataclass(frozen=True, slots=True)
class Confusion:
    tp: int  # derivation, review_required
    fp: int  # нет derivation, review_required
    fn: int  # derivation, below_threshold
    tn: int  # нет derivation, below_threshold
    uncertain_pos: int  # derivation, score=null
    uncertain_neg: int  # нет derivation, score=null

    @property
    def total(self) -> int:
        return self.tp + self.fp + self.fn + self.tn + self.uncertain_pos + self.uncertain_neg

    @property
    def precision(self) -> float | None:
        return _ratio(self.tp, self.tp + self.fp)

    @property
    def recall(self) -> float | None:
        return _ratio(self.tp, self.tp + self.fn + self.uncertain_pos)

    @property
    def f1(self) -> float | None:
        p, r = self.precision, self.recall
        if p is None or r is None or p + r == 0:
            return 0.0 if (p is not None or r is not None) else None
        return 2 * p * r / (p + r)

    @property
    def uncertain_share(self) -> float | None:
        return _ratio(self.uncertain_pos + self.uncertain_neg, self.total)

    def to_dict(self) -> dict[str, Any]:
        return {
            "matrix": {
                "derivation": {"review_required": self.tp, "below_threshold": self.fn,
                               "uncertain": self.uncertain_pos},
                "no_derivation": {"review_required": self.fp, "below_threshold": self.tn,
                                  "uncertain": self.uncertain_neg},
            },
            "total": self.total,
            "precision": self.precision,
            "recall": self.recall,
            "f1": self.f1,
            "uncertain_share": self.uncertain_share,
        }


def outcome(score: float | None, threshold: float) -> str:
    if score is None:
        return "uncertain"
    return "review_required" if score >= threshold else "below_threshold"


def confusion(labels: Sequence[bool], scores: Sequence[float | None], threshold: float) -> Confusion:
    if len(labels) != len(scores):
        raise ValueError("labels и scores разной длины")
    counts = {"tp": 0, "fp": 0, "fn": 0, "tn": 0, "uncertain_pos": 0, "uncertain_neg": 0}
    for label, score in zip(labels, scores, strict=True):
        result = outcome(score, threshold)
        if result == "uncertain":
            counts["uncertain_pos" if label else "uncertain_neg"] += 1
        elif result == "review_required":
            counts["tp" if label else "fp"] += 1
        else:
            counts["fn" if label else "tn"] += 1
    return Confusion(**counts)


@dataclass(frozen=True, slots=True)
class ThresholdChoice:
    threshold: float
    f1: float
    candidates: int
    rule: str

    def to_dict(self) -> dict[str, Any]:
        return {"threshold": self.threshold, "tune_f1": self.f1, "candidates": self.candidates,
                "rule": self.rule}


RULE = (
    "Кандидаты — середины между соседними различными score набора настройки (и минимальный score); "
    "выбирается максимум F1, при равенстве — меньший порог (сигнал означает только ручной разбор, "
    "поэтому при равном F1 предпочтителен больший recall)."
)


def select_threshold(labels: Sequence[bool], scores: Sequence[float | None]) -> ThresholdChoice:
    """Порог review_required по набору настройки. Оценочный набор сюда не передаётся."""
    distinct = sorted({s for s in scores if s is not None})
    if not distinct:
        raise ValueError("На наборе настройки нет ни одного определённого score")
    candidates = [distinct[0]] + [(a + b) / 2 for a, b in pairwise(distinct)]
    best_threshold, best_f1 = candidates[0], -1.0
    for threshold in candidates:  # по возрастанию: при равенстве остаётся меньший порог
        f1 = confusion(labels, scores, threshold).f1 or 0.0
        if f1 > best_f1:
            best_threshold, best_f1 = threshold, f1
    return ThresholdChoice(best_threshold, best_f1, len(candidates), RULE)
