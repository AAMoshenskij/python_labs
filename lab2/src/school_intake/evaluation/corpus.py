"""Учебный корпус: происхождение сдач, разбиение по семействам и размеченные пары.

Разметка пары — происхождение примера (``derivation_relation``, ``template_only``),
а не вердикт о плагиате. Загрузка проверяет согласованность разметки и отсутствие
утечки семейств между набором настройки (tune) и оценки (eval).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from ..assignments import load_assignments
from ..errors import CorpusError, LeakageError
from ..models import Assignment
from ..validation import require_bool, require_fields, require_object, require_string

SplitName = Literal["tune", "eval"]
SPLITS: tuple[SplitName, ...] = ("tune", "eval")

FILES = {
    "submissions": "submissions.jsonl",
    "assignments": "assignments.json",
    "provenance": "provenance.json",
    "split": "split.json",
    "pairs": "pairs.jsonl",
}

_PROVENANCE_FIELDS = frozenset({
    "submission_id", "assignment_id", "student_id", "family_id", "variant", "derived_from",
    "uses_template", "source", "description",
})
_PAIR_FIELDS = frozenset({
    "pair_id", "left_id", "right_id", "assignment_id", "split", "derivation_relation",
    "template_only", "relation", "left_family", "right_family",
})


@dataclass(frozen=True, slots=True)
class Provenance:
    submission_id: str
    assignment_id: str
    student_id: str
    family_id: str
    variant: str
    derived_from: str | None
    uses_template: bool
    source: str
    description: str


@dataclass(frozen=True, slots=True)
class LabeledPair:
    pair_id: str
    left_id: str
    right_id: str
    assignment_id: str
    split: SplitName
    derivation_relation: bool
    template_only: bool
    relation: str
    left_family: str
    right_family: str


@dataclass(frozen=True, slots=True)
class Split:
    tune: frozenset[str]
    eval: frozenset[str]
    excluded: Mapping[str, str]
    policy: str

    def part_of(self, family_id: str) -> SplitName | None:
        if family_id in self.tune:
            return "tune"
        if family_id in self.eval:
            return "eval"
        return None


@dataclass(frozen=True)
class Corpus:
    directory: Path
    assignments: Mapping[str, Assignment]
    provenance: Mapping[str, Provenance]
    split: Split
    pairs: tuple[LabeledPair, ...]

    @property
    def submissions_path(self) -> Path:
        return self.directory / FILES["submissions"]

    def pairs_of(self, part: SplitName) -> tuple[LabeledPair, ...]:
        return tuple(p for p in self.pairs if p.split == part)

    def data_hashes(self) -> dict[str, str]:
        """SHA-256 файлов корпуса: входит в версию отчёта эксперимента."""
        # CRLF -> LF: хеш не зависит от настройки git autocrlf на Windows.
        return {
            name: hashlib.sha256((self.directory / file).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
            for name, file in FILES.items()
        }


def _optional_string(value: object, name: str) -> str | None:
    return None if value is None else require_string(value, name)


def _parse_provenance(raw: object) -> Provenance:
    data = require_object(raw, "provenance")
    require_fields(data, _PROVENANCE_FIELDS)
    return Provenance(
        submission_id=require_string(data["submission_id"], "submission_id"),
        assignment_id=require_string(data["assignment_id"], "assignment_id"),
        student_id=require_string(data["student_id"], "student_id"),
        family_id=require_string(data["family_id"], "family_id"),
        variant=require_string(data["variant"], "variant"),
        derived_from=_optional_string(data["derived_from"], "derived_from"),
        uses_template=require_bool(data["uses_template"], "uses_template"),
        source=require_string(data["source"], "source"),
        description=require_string(data["description"], "description"),
    )


def _parse_pair(raw: object) -> LabeledPair:
    data = require_object(raw, "pair")
    require_fields(data, _PAIR_FIELDS)
    split = require_string(data["split"], "split")
    if split not in SPLITS:
        raise CorpusError("split должен быть tune или eval", field="split")
    return LabeledPair(
        pair_id=require_string(data["pair_id"], "pair_id"),
        left_id=require_string(data["left_id"], "left_id"),
        right_id=require_string(data["right_id"], "right_id"),
        assignment_id=require_string(data["assignment_id"], "assignment_id"),
        split="tune" if split == "tune" else "eval",
        derivation_relation=require_bool(data["derivation_relation"], "derivation_relation"),
        template_only=require_bool(data["template_only"], "template_only"),
        relation=require_string(data["relation"], "relation"),
        left_family=require_string(data["left_family"], "left_family"),
        right_family=require_string(data["right_family"], "right_family"),
    )


def _parse_split(raw: object) -> Split:
    data = require_object(raw, "split")
    require_fields(data, frozenset({"policy", "tune", "eval", "excluded"}))
    parts: dict[str, frozenset[str]] = {}
    for name in SPLITS:
        items = data[name]
        if not isinstance(items, list):
            raise CorpusError("Ожидается список family_id", field=name)
        parts[name] = frozenset(require_string(item, name) for item in items)
    excluded = require_object(data["excluded"], "excluded")
    return Split(
        tune=parts["tune"],
        eval=parts["eval"],
        excluded={key: require_string(value, f"excluded.{key}") for key, value in excluded.items()},
        policy=require_string(data["policy"], "policy"),
    )


def _jsonl(path: Path) -> Iterator[object]:
    with path.open("r", encoding="utf-8") as handle:
        for number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError as exc:
                raise CorpusError(f"{path.name}: строка {number}: {exc.msg}", field="json") from exc


def check_no_leakage(split: Split, provenance: Mapping[str, Provenance], pairs: tuple[LabeledPair, ...]) -> None:
    """Семейство — только в одной части; обе сдачи пары — из семейств части этой пары."""
    both = split.tune & split.eval
    if both:
        raise LeakageError(f"Семейства в tune и eval одновременно: {sorted(both)}", field="split")
    seen_in: dict[str, SplitName] = {}
    for pair in pairs:
        for submission_id in (pair.left_id, pair.right_id):
            family = provenance[submission_id].family_id
            part = split.part_of(family)
            if part != pair.split:
                raise LeakageError(
                    f"{pair.pair_id}: семейство {family} относится к {part}, а пара — к {pair.split}",
                    field="split",
                )
            previous = seen_in.setdefault(submission_id, pair.split)
            if previous != pair.split:
                raise LeakageError(f"Сдача {submission_id} в парах tune и eval", field="split")


def check_corpus(
    assignments: Mapping[str, Assignment],
    provenance: Mapping[str, Provenance],
    split: Split,
    pairs: tuple[LabeledPair, ...],
) -> None:
    """Согласованность разметки с происхождением; затем проверка утечки."""
    pair_ids: set[str] = set()
    keys: set[tuple[str, str]] = set()
    for pair in pairs:
        if pair.pair_id in pair_ids:
            raise CorpusError(f"Повтор pair_id {pair.pair_id}", field="pair_id")
        pair_ids.add(pair.pair_id)
        key = (min(pair.left_id, pair.right_id), max(pair.left_id, pair.right_id))
        if key in keys:
            raise CorpusError(f"{pair.pair_id}: пара размечена дважды", field="pair_id")
        keys.add(key)
        if pair.left_id == pair.right_id:
            raise CorpusError(f"{pair.pair_id}: self-match в разметке", field="right_id")
        missing = [s for s in (pair.left_id, pair.right_id) if s not in provenance]
        if missing:
            raise CorpusError(f"{pair.pair_id}: нет происхождения для {missing}", field="left_id")
        left, right = provenance[pair.left_id], provenance[pair.right_id]
        if not left.assignment_id == right.assignment_id == pair.assignment_id:
            raise CorpusError(f"{pair.pair_id}: сдачи разных заданий", field="assignment_id")
        if pair.assignment_id not in assignments:
            raise CorpusError(f"{pair.pair_id}: задание не описано", field="assignment_id")
        if left.student_id == right.student_id:
            raise CorpusError(f"{pair.pair_id}: версии одного студента не размечаются", field="student_id")
        if (pair.left_family, pair.right_family) != (left.family_id, right.family_id):
            raise CorpusError(f"{pair.pair_id}: семейства не совпадают с provenance", field="family_id")
        if pair.derivation_relation != (left.family_id == right.family_id):
            raise CorpusError(f"{pair.pair_id}: derivation_relation противоречит family_id", field="derivation")
        if pair.template_only and (
            pair.derivation_relation or not (left.uses_template and right.uses_template)
        ):
            raise CorpusError(f"{pair.pair_id}: template_only только для независимых сдач с шаблоном",
                              field="template_only")
    check_no_leakage(split, provenance, pairs)


def load_corpus(directory: str | Path) -> Corpus:
    root = Path(directory)
    assignments = load_assignments(root / FILES["assignments"])
    provenance_raw = json.loads((root / FILES["provenance"]).read_text(encoding="utf-8"))
    if not isinstance(provenance_raw, list):
        raise CorpusError("provenance.json: ожидается список", field="provenance")
    provenance: dict[str, Provenance] = {}
    for item in provenance_raw:
        record = _parse_provenance(item)
        if record.submission_id in provenance:
            raise CorpusError(f"Повтор {record.submission_id} в provenance", field="submission_id")
        provenance[record.submission_id] = record
    split = _parse_split(json.loads((root / FILES["split"]).read_text(encoding="utf-8")))
    pairs = tuple(_parse_pair(item) for item in _jsonl(root / FILES["pairs"]))
    check_corpus(assignments, provenance, split, pairs)
    return Corpus(root, assignments, provenance, split, pairs)
