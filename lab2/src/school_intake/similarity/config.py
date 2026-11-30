"""Явная неизменяемая конфигурация анализа сходства.

``config_hash`` входит в каждый результат пары и в версию отчёта эксперимента:
изменение метода, размера n-граммы, политики шаблона или порога даёт другой хеш.
Шаблоны заданий хешируются отдельно (``templates_hash``), потому что приходят из
``assignments.json``, а не из этой конфигурации.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, replace
from typing import Literal, get_args

from ..errors import SimilarityError
from ..hashing import stable_hash

Method = Literal["token", "ast"]
SyntaxPolicy = Literal["error", "token_fallback"]
METHODS: tuple[Method, ...] = get_args(Method)
SYNTAX_POLICIES: tuple[SyntaxPolicy, ...] = get_args(SyntaxPolicy)

# Пороги review_required по умолчанию для CLI: выбраны на наборе настройки учебного корпуса
# (``school-intake evaluate``, правило — в evaluation/metrics.py). Тест сверяет их с выбором.
DEFAULT_THRESHOLDS: dict[Method, float] = {"token": 0.27, "ast": 0.59}

# Версии представлений: меняются при изменении смысла признаков, а не при ускорении.
METHOD_VERSIONS: dict[Method, str] = {"token": "token-1.0", "ast": "ast-1.0"}


@dataclass(frozen=True, slots=True)
class SimilarityConfig:
    method: Method = "token"
    ngram_size: int = 3
    exclude_template: bool = True
    on_syntax_error: SyntaxPolicy = "error"
    threshold: float = 0.5  # review_required, если score >= threshold
    min_template_tokens: int = 2  # короче — строка шаблона не распознаётся (``pass``, ``)``)

    def __post_init__(self) -> None:
        if self.method not in METHODS:
            raise SimilarityError(f"Неизвестный метод: {self.method!r}", field="method")
        if self.on_syntax_error not in SYNTAX_POLICIES:
            raise SimilarityError("Неизвестная политика SyntaxError", field="on_syntax_error")
        if type(self.ngram_size) is not int or self.ngram_size < 1:
            raise SimilarityError("Размер n-граммы — целое число >= 1", field="ngram_size")
        if type(self.min_template_tokens) is not int or self.min_template_tokens < 1:
            raise SimilarityError("min_template_tokens — целое число >= 1", field="min_template_tokens")
        if (
            type(self.threshold) not in (int, float)
            or not math.isfinite(self.threshold)
            or not 0 <= self.threshold <= 1
        ):
            raise SimilarityError("Порог — конечное число 0..1", field="threshold")
        if type(self.exclude_template) is not bool:
            raise SimilarityError("exclude_template должен быть bool", field="exclude_template")

    @property
    def method_version(self) -> str:
        return METHOD_VERSIONS[self.method]

    def payload(self) -> dict[str, object]:
        return {**asdict(self), "method_version": self.method_version}

    def config_hash(self) -> str:
        return stable_hash(self.payload())

    def feature_payload(self) -> dict[str, object]:
        """Часть конфигурации, от которой зависят признаки (без порога): ключ кеша признаков."""
        payload = self.payload()
        del payload["threshold"]
        return payload

    def with_threshold(self, threshold: float) -> SimilarityConfig:
        return replace(self, threshold=threshold)
