"""Ленивый конвейер read -> validate -> features.

Каждая стадия — генератор: запись проходит конвейер целиком, прежде чем читается
следующая строка файла, поэтому исходный корпус не загружается одной операцией.
Источник закрывается, когда генератор ``read`` исчерпан или закрыт.

Ошибки отдельных записей не останавливают поток: они попадают в ``issues``
(со строкой файла, если она известна). Для проверки повторов ``validate`` хранит
только ``submission_id -> хеш`` (O(число сдач)), а не сами сдачи.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from dataclasses import asdict, dataclass, field
from typing import Any

from ..errors import IntakeError
from ..hashing import submission_hash
from ..models import Assignment, Submission
from ..sources.base import SourceRecord, SubmissionSource
from ..validation import parse_submission
from .config import SimilarityConfig
from .features import FeatureSet, extract_features
from .index import FeatureIndex
from .tokens import TemplateSignatures


@dataclass(frozen=True, slots=True)
class Issue:
    code: str
    field: str
    message: str
    line_no: int | None = None
    submission_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {k: v for k, v in asdict(self).items() if v is not None}


@dataclass
class IssueLog:
    issues: list[Issue] = field(default_factory=list)
    duplicates: list[str] = field(default_factory=list)

    def add(self, issue: Issue) -> None:
        self.issues.append(issue)


def read(source: SubmissionSource) -> Iterator[SourceRecord]:
    with source.open() as records:
        yield from records


def validate(records: Iterable[SourceRecord], log: IssueLog) -> Iterator[Submission]:
    """Схема ЛР 1 + повторы: тот же хеш — duplicate (пропуск), другой — conflict."""
    seen: dict[str, str] = {}
    for record in records:
        if record.error is not None:
            log.add(Issue(record.error.code, record.error.field, record.error.message, record.line_no))
            continue
        try:
            submission = parse_submission(record.raw)
        except IntakeError as exc:
            log.add(Issue(exc.code, exc.field, exc.message, record.line_no))
            continue
        digest = submission_hash(submission)
        previous = seen.get(submission.submission_id)
        if previous is not None:
            if previous == digest:
                log.duplicates.append(submission.submission_id)
            else:
                log.add(Issue(
                    "conflict", "submission_id", "Тот же submission_id с другим содержимым",
                    record.line_no, submission.submission_id,
                ))
            continue
        seen[submission.submission_id] = digest
        yield submission


def template_signatures(
    assignment: Assignment, config: SimilarityConfig
) -> TemplateSignatures:
    return TemplateSignatures.from_templates(assignment.templates, config.min_template_tokens)


def features(
    submissions: Iterable[Submission],
    assignments: Mapping[str, Assignment],
    config: SimilarityConfig,
    log: IssueLog,
) -> Iterator[FeatureSet]:
    """Признаки сдачи; шаблоны задания разбираются один раз и кешируются."""
    cache: dict[str, TemplateSignatures] = {}
    for submission in submissions:
        assignment = assignments.get(submission.assignment_id)
        if assignment is None:
            log.add(Issue(
                "unknown_assignment", "assignment_id", "Задание не найдено в assignments.json",
                submission_id=submission.submission_id,
            ))
            continue
        templates = cache.get(assignment.assignment_id)
        if templates is None:
            templates = cache[assignment.assignment_id] = template_signatures(assignment, config)
            for warning in templates.warnings:
                log.add(Issue("template_warning", "allowed_template", warning))
        yield extract_features(submission, templates, config)


def build_index(
    source: SubmissionSource, assignments: Mapping[str, Assignment], config: SimilarityConfig
) -> tuple[FeatureIndex, IssueLog]:
    """read -> validate -> features -> индекс. Ошибки записей — в журнале."""
    log = IssueLog()
    index = FeatureIndex(features(validate(read(source), log), assignments, config, log))
    return index, log
