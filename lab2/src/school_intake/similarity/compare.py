"""Сравнение признаков: Jaccard по множествам n-грамм, evidence, top-k.

Модуль не читает файлы и не знает о формате корпуса: он получает готовые
``FeatureSet`` (из конвейера или индекса) и возвращает ``PairResult``.

score — доля общих n-грамм среди всех n-грамм пары (Jaccard) после исключения
n-грамм шаблона. Это мера сходства признаков, а не решение о нарушении:
``review_required`` означает только необходимость ручного разбора.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import asdict, dataclass
from typing import Any, Literal

from ..errors import SimilarityError
from .config import Method, SimilarityConfig
from .features import FeatureSet, Gram, Span

PairKind = Literal["cross_student", "same_student"]
PairStatus = Literal["ok", "insufficient_data", "invalid_code"]
Signal = Literal["review_required", "below_threshold", "uncertain", "not_applicable"]


def jaccard(left: frozenset[Gram], right: frozenset[Gram]) -> float | None:
    """|A ∩ B| / |A ∪ B|; при пустом объединении — None (недостаточно данных)."""
    union = len(left) + len(right) - (shared := len(left & right))
    if union == 0:
        return None
    return shared / union


@dataclass(frozen=True, slots=True)
class LineRange:
    """Включительный диапазон строк (с 1) в исходном поле ``code`` сдачи."""

    submission_id: str
    start_line: int
    end_line: int
    field: Literal["code"] = "code"


@dataclass(frozen=True, slots=True)
class PairResult:
    left_id: str
    right_id: str
    assignment_id: str
    kind: PairKind
    method: Method
    status: PairStatus
    score: float | None
    raw_score: float | None  # Jaccard без исключения шаблона — для объяснения
    shared: int
    union: int
    template_shared: int
    signal: Signal
    evidence: tuple[LineRange, ...]
    template_evidence: tuple[LineRange, ...]
    fallback: bool
    explanation: str
    config_hash: str

    @property
    def review_required(self) -> bool:
        return self.signal == "review_required"

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "review_required": self.review_required}


def _ranges(submission_id: str, spans: Iterable[Span]) -> tuple[LineRange, ...]:
    return tuple(LineRange(submission_id, start, end) for start, end in spans)


def _format_ranges(spans: Iterable[Span]) -> str:
    return ", ".join(f"{a}" if a == b else f"{a}–{b}" for a, b in spans) or "—"


def _signal(kind: PairKind, score: float | None, threshold: float) -> Signal:
    if kind == "same_student":
        return "not_applicable"
    if score is None:
        return "uncertain"
    return "review_required" if score >= threshold else "below_threshold"


def _check_pair(left: FeatureSet, right: FeatureSet) -> PairKind:
    if left.submission_id == right.submission_id:
        raise SimilarityError("Работа не сравнивается сама с собой", field="submission_id")
    if left.assignment_id != right.assignment_id:
        raise SimilarityError("Сравниваются только сдачи одного задания", field="assignment_id")
    return "same_student" if left.student_id == right.student_id else "cross_student"


def _effective(left: FeatureSet, right: FeatureSet) -> tuple[FeatureSet, FeatureSet, bool]:
    """Признаки, которые реально сравниваются, и флаг отката AST -> token."""
    fallback = left.fallback or right.fallback
    if fallback:
        # Обе стороны сравниваются одним методом: токеновые признаки второй стороны — из token_view.
        left = left if left.method == "token" else (left.token_view or left)
        right = right if right.method == "token" else (right.token_view or right)
    return left, right, fallback


def pair_score(left: FeatureSet, right: FeatureSet) -> float | None:
    """Только score пары: тот же Jaccard, что в ``compare_pair``, без evidence и объяснения.

    Используется в ``scan_pairs``: полный результат строится лишь для выводимых пар.
    """
    _check_pair(left, right)
    left, right, _ = _effective(left, right)
    if left.status == "invalid_code" or right.status == "invalid_code":
        return None
    shared = len(left.content_set & right.content_set)
    union = len(left.content_set) + len(right.content_set) - shared
    return shared / union if union else None


def compare_pair(
    left: FeatureSet, right: FeatureSet, config: SimilarityConfig, *, config_hash: str | None = None
) -> PairResult:
    """Сравнение двух сдач одного задания. Self-match и разные задания — ошибка вызова."""
    kind = _check_pair(left, right)
    config_hash = config_hash or config.config_hash()
    fallback_notes = [f"{f.submission_id}: {f.error}" for f in (left, right) if f.fallback]
    left, right, fallback = _effective(left, right)
    method: Method = "token" if fallback else config.method

    if left.status == "invalid_code" or right.status == "invalid_code":
        broken = [f"{f.submission_id}: {f.error}" for f in (left, right) if f.status == "invalid_code"]
        explanation = (
            "Код не разобран, сходство не вычислено (score=null). " + "; ".join(broken)
            + ". Нужен ручной просмотр; для AST можно включить on_syntax_error=token_fallback."
        )
        return PairResult(
            left.submission_id, right.submission_id, left.assignment_id, kind, config.method,
            "invalid_code", None, None, 0, 0, 0, _signal(kind, None, config.threshold), (), (),
            fallback, explanation, config_hash,
        )

    shared_set = left.content_set & right.content_set
    union = len(left.content_set) + len(right.content_set) - len(shared_set)
    score = len(shared_set) / union if union else None
    raw_score = jaccard(left.gram_set, right.gram_set)
    template_shared_set = left.template_set & right.template_set
    signal = _signal(kind, score, config.threshold)

    evidence = _ranges(left.submission_id, left.spans_of(shared_set)) + _ranges(
        right.submission_id, right.spans_of(shared_set)
    )
    left_template = left.spans_of(template_shared_set)
    right_template = right.spans_of(template_shared_set)
    template_evidence = _ranges(left.submission_id, left_template) + _ranges(
        right.submission_id, right_template
    )

    parts: list[str] = []
    if score is None:
        status: PairStatus = "insufficient_data"
        if left.gram_set or right.gram_set:
            parts.append("Все n-граммы обеих работ относятся к шаблону: недостаточно данных, score=null.")
        else:
            parts.append("У обеих работ нет n-грамм (пустой код или только комментарии): score=null.")
    else:
        status = "ok"
        parts.append(
            f"Общих {config.ngram_size}-грамм ({method}): {len(shared_set)} из {union}, score={score:.3f}."
        )
        if not left.content_set or not right.content_set:
            parts.append("У одной из работ нет признаков вне шаблона.")
    if template_shared_set:
        where = (
            f"строки {_format_ranges(left_template)} у {left.submission_id} и "
            f"{_format_ranges(right_template)} у {right.submission_id}"
        )
        if config.exclude_template:
            parts.append(
                f"Общих n-грамм разрешённого шаблона: {len(template_shared_set)} ({where}); в score не входят."
            )
        else:
            parts.append(
                f"Общих n-грамм шаблона: {len(template_shared_set)} ({where}); входят в score "
                "(exclude_template=false)."
            )
    if fallback:
        parts.append(
            "AST не построен, пара сравнена token baseline (on_syntax_error=token_fallback): "
            + "; ".join(fallback_notes) + "."
        )
    if kind == "same_student":
        parts.append("Версии одного студента: учитываются отдельно, не кандидат на ручной разбор.")
    parts.append("Score — мера сходства признаков, а не доказательство нарушения.")

    return PairResult(
        left_id=left.submission_id,
        right_id=right.submission_id,
        assignment_id=left.assignment_id,
        kind=kind,
        method=method,
        status=status,
        score=score,
        raw_score=raw_score,
        shared=len(shared_set),
        union=union,
        template_shared=len(template_shared_set),
        signal=signal,
        evidence=evidence,
        template_evidence=template_evidence,
        fallback=fallback,
        explanation=" ".join(parts),
        config_hash=config_hash,
    )


def iter_pairs(
    groups: Iterable[list[FeatureSet]], config: SimilarityConfig
) -> Iterator[PairResult]:
    """Все пары внутри каждой группы (одно задание), без self-match, лениво."""
    config_hash = config.config_hash()
    for group in groups:
        for i, left in enumerate(group):
            for right in group[i + 1 :]:
                yield compare_pair(left, right, config, config_hash=config_hash)


def scan_pairs(
    groups: Iterable[list[FeatureSet]],
    config: SimilarityConfig,
    *,
    min_score: float = 0.0,
    counts: Counter[str] | None = None,
) -> Iterator[PairResult]:
    """Полный перебор пар; выдаются пары с score >= min_score и все пары с score=null.

    ``counts`` получает число пар по ``kind:signal`` для всех пар, включая отброшенные.

    Оптимизация (по профилю cProfile, см. REPORT.md): для каждой пары сначала считается только
    score (``pair_score``), а evidence, диапазоны шаблона и объяснение строятся ``compare_pair``
    лишь для выводимых пар. Score вычисляется теми же множествами и той же формулой, поэтому
    результат совпадает с полным перебором ``iter_pairs`` + фильтр (tests/test_scan_equivalence.py).
    """
    config_hash = config.config_hash()
    threshold = config.threshold
    for group in groups:
        for i, left in enumerate(group):
            for right in group[i + 1 :]:
                score = pair_score(left, right)
                if counts is not None:
                    kind: PairKind = "same_student" if left.student_id == right.student_id else "cross_student"
                    counts[f"{kind}:{_signal(kind, score, threshold)}"] += 1
                if score is None or score >= min_score:
                    yield compare_pair(left, right, config, config_hash=config_hash)


def _rank_key(result: PairResult, own_id: str) -> tuple[int, float, str]:
    other = result.right_id if result.left_id == own_id else result.left_id
    return (result.score is None, -(result.score or 0.0), other)


@dataclass(frozen=True, slots=True)
class TopK:
    submission_id: str
    candidates: tuple[PairResult, ...]  # другие студенты того же задания, по убыванию score
    own_versions: tuple[PairResult, ...]  # другие версии того же студента — отдельно

    def to_dict(self) -> dict[str, Any]:
        return {
            "submission_id": self.submission_id,
            "candidates": [r.to_dict() for r in self.candidates],
            "own_versions": [r.to_dict() for r in self.own_versions],
        }


def top_k(
    target: FeatureSet, group: Iterable[FeatureSet], k: int, config: SimilarityConfig
) -> TopK:
    """Top-k кандидатов для сдачи: только то же задание, без самой работы.

    Пары с score=null (недостаточно данных, некорректный код) идут в конце списка.
    """
    if k < 1:
        raise SimilarityError("k должно быть >= 1", field="k")
    config_hash = config.config_hash()
    candidates: list[PairResult] = []
    own: list[PairResult] = []
    for other in group:
        if other.submission_id == target.submission_id or other.assignment_id != target.assignment_id:
            continue
        result = compare_pair(target, other, config, config_hash=config_hash)
        (own if result.kind == "same_student" else candidates).append(result)
    candidates.sort(key=lambda r: _rank_key(r, target.submission_id))
    own.sort(key=lambda r: _rank_key(r, target.submission_id))
    return TopK(target.submission_id, tuple(candidates[:k]), tuple(own))
