"""Признаки сдачи: множество n-грамм представления (token или AST) с номерами строк.

Для каждой n-граммы хранится диапазон исходных строк и флаг «лежит на строках
шаблона». Строки шаблона определяются одинаково для обоих методов — по токенам
(см. ``TemplateSignatures``), поэтому AST-метод исключает те же строки, что и
token baseline. Сам код в признаках не хранится, только n-граммы и номера строк.
"""

from __future__ import annotations

import io
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from ..errors import InvalidCodeError
from ..models import Submission
from .ast_repr import ast_units
from .config import Method, SimilarityConfig
from .tokens import TemplateSignatures, Unit, token_units

Gram = tuple[str, ...]
Span = tuple[int, int]
FeatureStatus = Literal["ok", "empty", "invalid_code"]


def count_lines(code: str) -> int:
    """Число строк так, как их нумеруют ``tokenize`` и ``ast`` (разделитель ``\\n``)."""
    return len(io.StringIO(code).readlines())


def merge_lines(lines: Sequence[int] | frozenset[int]) -> tuple[Span, ...]:
    """Набор номеров строк -> отсортированные непересекающиеся диапазоны."""
    ranges: list[Span] = []
    for line in sorted(lines):
        if ranges and line <= ranges[-1][1] + 1:
            ranges[-1] = (ranges[-1][0], max(ranges[-1][1], line))
        else:
            ranges.append((line, line))
    return tuple(ranges)


def merge_spans(spans: Sequence[Span]) -> tuple[Span, ...]:
    """Диапазоны строк -> объединение смежных и пересекающихся диапазонов."""
    merged: list[Span] = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return tuple(merged)


@dataclass(frozen=True, slots=True)
class FeatureSet:
    """Признаки одной сдачи для одной конфигурации.

    ``grams``, ``spans`` и ``template_flags`` — параллельные кортежи в порядке
    появления (с повторами); множества — для сравнения. ``content_set`` — то, что
    сравнивается при исключении шаблона.
    """

    submission_id: str
    student_id: str
    assignment_id: str
    method: Method  # фактический метод: "token" при откате AST -> token
    status: FeatureStatus
    line_count: int
    grams: tuple[Gram, ...]
    spans: tuple[Span, ...]
    template_flags: tuple[bool, ...]
    gram_set: frozenset[Gram]
    template_set: frozenset[Gram]
    content_set: frozenset[Gram]
    template_lines: tuple[Span, ...]
    error: str | None = None
    fallback: bool = False
    # AST + on_syntax_error="token_fallback": токеновые признаки той же сдачи. Нужны, чтобы
    # при откате одной стороны пары обе стороны сравнивались одним методом.
    token_view: FeatureSet | None = None

    def spans_of(self, shared: frozenset[Gram] | set[Gram]) -> tuple[Span, ...]:
        """Объединённые диапазоны строк, на которых встречаются n-граммы из ``shared``."""
        if not shared:
            return ()
        return merge_spans([span for gram, span in zip(self.grams, self.spans, strict=True) if gram in shared])


def _grams(units: Sequence[Unit], size: int, template_lines: frozenset[int]) -> tuple[
    tuple[Gram, ...], tuple[Span, ...], tuple[bool, ...]
]:
    grams: list[Gram] = []
    spans: list[Span] = []
    flags: list[bool] = []
    for index in range(len(units) - size + 1):
        window = units[index : index + size]
        grams.append(tuple(unit.text for unit in window))
        spans.append((min(unit.line for unit in window), max(unit.end_line for unit in window)))
        flags.append(all(unit.line in template_lines for unit in window))
    return tuple(grams), tuple(spans), tuple(flags)


def _feature_set(
    submission: Submission,
    units: Sequence[Unit],
    method: Method,
    template_lines: frozenset[int],
    config: SimilarityConfig,
    *,
    error: str | None = None,
    fallback: bool = False,
    token_view: FeatureSet | None = None,
) -> FeatureSet:
    grams, spans, flags = _grams(units, config.ngram_size, template_lines)
    gram_set = frozenset(grams)
    # n-грамма шаблонная, если хотя бы одно её вхождение целиком лежит на строках шаблона:
    # такой фрагмент доступен любому студенту из шаблона, даже если повторяется в решении.
    template_set = frozenset(g for g, f in zip(grams, flags, strict=True) if f)
    content_set = gram_set - template_set if config.exclude_template else gram_set
    return FeatureSet(
        submission_id=submission.submission_id,
        student_id=submission.student_id,
        assignment_id=submission.assignment_id,
        method=method,
        status="ok" if grams else "empty",
        line_count=count_lines(submission.code),
        grams=grams,
        spans=spans,
        template_flags=flags,
        gram_set=gram_set,
        template_set=template_set,
        content_set=content_set,
        template_lines=merge_lines(template_lines),
        error=error,
        fallback=fallback,
        token_view=token_view,
    )


def _invalid(
    submission: Submission, method: Method, template_lines: frozenset[int], error: str
) -> FeatureSet:
    return FeatureSet(
        submission.submission_id, submission.student_id, submission.assignment_id, method,
        "invalid_code", count_lines(submission.code), (), (), (), frozenset(), frozenset(), frozenset(),
        merge_lines(template_lines), error=error,
    )


def extract_features(
    submission: Submission, templates: TemplateSignatures, config: SimilarityConfig
) -> FeatureSet:
    """Признаки сдачи. Некорректный код не бросает исключение, а даёт status="invalid_code".

    AST-метод при SyntaxError: политика ``error`` — понятная ошибка и score=null в парах;
    ``token_fallback`` — токеновые признаки с явной пометкой ``fallback=True``.
    """
    try:
        tokens = token_units(submission.code)
    except InvalidCodeError as exc:
        # tokenize не справился: AST-разбор такого кода тоже невозможен.
        return _invalid(submission, config.method, frozenset(), exc.message)
    template_lines = templates.template_lines(tokens)
    if config.method == "token":
        return _feature_set(submission, tokens, "token", template_lines, config)

    token_view = (
        _feature_set(submission, tokens, "token", template_lines, config)
        if config.on_syntax_error == "token_fallback"
        else None
    )
    try:
        units = ast_units(submission.code)
    except InvalidCodeError as exc:
        if token_view is None:
            return _invalid(submission, "ast", template_lines, exc.message)
        return _feature_set(
            submission, tokens, "token", template_lines, config, error=exc.message, fallback=True
        )
    return _feature_set(submission, units, "ast", template_lines, config, token_view=token_view)
