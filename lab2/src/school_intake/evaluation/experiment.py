"""Воспроизводимое сравнение методов на фиксированном учебном корпусе.

Для каждой конфигурации: признаки всех сдач корпуса -> score размеченных пар ->
порог по набору настройки -> метрики на наборе оценки. Порог не подбирается
по оценочным парам. Версия отчёта — хеш версии пакета, файлов корпуса и
конфигураций; время и платформа в версию не входят (записаны отдельно).
"""

from __future__ import annotations

import hashlib
import json
import platform
import statistics
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .. import __version__
from ..errors import CorpusError
from ..hashing import stable_hash
from ..similarity.compare import PairResult, compare_pair
from ..similarity.config import SimilarityConfig
from ..similarity.index import FeatureIndex
from ..similarity.pipeline import build_index
from ..sources import JSONLSource
from ..validation import require_object, require_string
from .corpus import Corpus, LabeledPair
from .metrics import confusion, outcome, select_threshold

PACKAGE_ROOT = Path(__file__).resolve().parent.parent
_CONFIG_KEYS = frozenset({"method", "ngram_size", "exclude_template", "on_syntax_error", "min_template_tokens"})


@dataclass(frozen=True, slots=True)
class NamedConfig:
    name: str
    role: str  # "method" — основное сравнение, "ablation" — дополнительный опыт
    config: SimilarityConfig

    def payload(self) -> dict[str, Any]:
        return {"name": self.name, "role": self.role, "config": self.config.feature_payload()}


def parse_experiment(raw: object) -> tuple[NamedConfig, ...]:
    data = require_object(raw, "experiment")
    items = data.get("configurations")
    if not isinstance(items, list) or not items:
        raise CorpusError("Ожидается непустой список configurations", field="configurations")
    result: list[NamedConfig] = []
    for item in items:
        entry = require_object(item, "configuration")
        unknown = entry.keys() - _CONFIG_KEYS - {"name", "role"}
        if unknown:
            raise CorpusError("Неизвестное поле конфигурации", field=min(unknown))
        options = {key: entry[key] for key in _CONFIG_KEYS & entry.keys()}
        config = SimilarityConfig(**options)  # type: ignore[arg-type]  # значения проверяет __post_init__
        role = require_string(entry.get("role", "method"), "role")
        if role not in ("method", "ablation"):
            raise CorpusError("role: method или ablation", field="role")
        result.append(NamedConfig(require_string(entry["name"], "name"), role, config))
    if len({c.name for c in result}) != len(result):
        raise CorpusError("Повтор имени конфигурации", field="name")
    return tuple(result)


def load_experiment(path: str | Path) -> tuple[NamedConfig, ...]:
    return parse_experiment(json.loads(Path(path).read_text(encoding="utf-8")))


def templates_hash(corpus: Corpus) -> str:
    return stable_hash({a.assignment_id: list(a.templates) for a in corpus.assignments.values()})


def code_hash() -> str:
    """SHA-256 исходников пакета: изменение кода меняет версию отчёта."""
    digest = hashlib.sha256()
    for path in sorted(PACKAGE_ROOT.rglob("*.py")):
        digest.update(path.relative_to(PACKAGE_ROOT).as_posix().encode())
        digest.update(path.read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()


def report_version(corpus: Corpus, configs: Sequence[NamedConfig]) -> str:
    return stable_hash({
        "package": __version__,
        "code": code_hash(),
        "data": corpus.data_hashes(),
        "configurations": [c.payload() for c in configs],
    })[:12]


def _index(corpus: Corpus, config: SimilarityConfig) -> FeatureIndex:
    index, log = build_index(JSONLSource(corpus.submissions_path), corpus.assignments, config)
    if log.issues:
        raise CorpusError(f"Ошибки в сдачах корпуса: {[i.to_dict() for i in log.issues]}", field="submissions")
    return index


def score_pairs(
    corpus: Corpus, config: SimilarityConfig, pairs: Sequence[LabeledPair]
) -> list[PairResult]:
    index = _index(corpus, config)
    config_hash = config.config_hash()
    results: list[PairResult] = []
    for pair in pairs:
        left, right = index.get(pair.left_id), index.get(pair.right_id)
        if left is None or right is None:
            raise CorpusError(f"{pair.pair_id}: сдача отсутствует в корпусе", field="left_id")
        results.append(compare_pair(left, right, config, config_hash=config_hash))
    return results


def _mean(values: Sequence[float | None]) -> float | None:
    known = [v for v in values if v is not None]
    return statistics.fmean(known) if known else None


def _group_stats(
    pairs: Sequence[LabeledPair], results: Sequence[PairResult], threshold: float, key: str
) -> dict[str, dict[str, Any]]:
    groups: dict[str, list[tuple[LabeledPair, PairResult]]] = {}
    for pair, result in zip(pairs, results, strict=True):
        name = pair.relation if key == "relation" else ("template_only" if pair.template_only else "other")
        groups.setdefault(name, []).append((pair, result))
    stats: dict[str, dict[str, Any]] = {}
    for name, items in sorted(groups.items()):
        outcomes = [outcome(r.score, threshold) for _, r in items]
        stats[name] = {
            "pairs": len(items),
            "derivation": sum(p.derivation_relation for p, _ in items),
            "review_required": outcomes.count("review_required"),
            "uncertain": outcomes.count("uncertain"),
            "mean_score": _mean([r.score for _, r in items]),
            "mean_raw_score": _mean([r.raw_score for _, r in items]),
        }
    return stats


def evaluate_config(corpus: Corpus, named: NamedConfig) -> dict[str, Any]:
    tune, evaluation = corpus.pairs_of("tune"), corpus.pairs_of("eval")
    tune_results = score_pairs(corpus, named.config, tune)
    choice = select_threshold([p.derivation_relation for p in tune], [r.score for r in tune_results])
    config = named.config.with_threshold(choice.threshold)
    eval_results = score_pairs(corpus, config, evaluation)  # порог фиксирован до оценки
    tune_conf = confusion([p.derivation_relation for p in tune], [r.score for r in tune_results], choice.threshold)
    eval_conf = confusion(
        [p.derivation_relation for p in evaluation], [r.score for r in eval_results], choice.threshold
    )

    errors: list[dict[str, Any]] = []
    pair_rows: list[dict[str, Any]] = []
    for part, pairs, results in (("tune", tune, tune_results), ("eval", evaluation, eval_results)):
        for pair, result in zip(pairs, results, strict=True):
            result_outcome = outcome(result.score, choice.threshold)
            row = {
                "pair_id": pair.pair_id, "split": part, "left_id": pair.left_id, "right_id": pair.right_id,
                "assignment_id": pair.assignment_id, "relation": pair.relation,
                "derivation_relation": pair.derivation_relation, "template_only": pair.template_only,
                "score": result.score, "raw_score": result.raw_score, "template_shared": result.template_shared,
                "status": result.status, "outcome": result_outcome,
            }
            pair_rows.append(row)
            wrong = (result_outcome == "review_required") != pair.derivation_relation
            if part == "eval" and (wrong or result_outcome == "uncertain"):
                kind = (
                    "uncertain" if result_outcome == "uncertain"
                    else "false_positive" if result_outcome == "review_required" else "false_negative"
                )
                evidence = [
                    f"{e.submission_id}:{e.start_line}-{e.end_line}" for e in result.evidence
                ]
                errors.append({**row, "error": kind, "evidence": evidence, "explanation": result.explanation})

    return {
        "name": named.name,
        "role": named.role,
        "config": config.payload(),
        "config_hash": config.config_hash(),
        "threshold": choice.to_dict(),
        "tune": tune_conf.to_dict(),
        "eval": eval_conf.to_dict(),
        "eval_by_relation": _group_stats(evaluation, eval_results, choice.threshold, "relation"),
        "eval_by_template": _group_stats(evaluation, eval_results, choice.threshold, "template"),
        "eval_errors": errors,
        "pairs": pair_rows,
    }


def run_experiment(corpus: Corpus, configs: Sequence[NamedConfig]) -> dict[str, Any]:
    tune, evaluation = corpus.pairs_of("tune"), corpus.pairs_of("eval")
    return {
        "report_version": report_version(corpus, configs),
        "package_version": __version__,
        "code_hash": code_hash(),
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "environment": {"python": platform.python_version(), "platform": platform.platform()},
        "data_hashes": corpus.data_hashes(),
        "templates_hash": templates_hash(corpus),
        "corpus": {
            "submissions": len(corpus.provenance),
            "students": len({p.student_id for p in corpus.provenance.values()}),
            "families": len({p.family_id for p in corpus.provenance.values()}),
            "tune_families": sorted(corpus.split.tune),
            "eval_families": sorted(corpus.split.eval),
            "excluded_families": dict(corpus.split.excluded),
            "pairs": {
                part: {
                    "total": len(items),
                    "derivation": sum(p.derivation_relation for p in items),
                    "template_only": sum(p.template_only for p in items),
                }
                for part, items in (("tune", tune), ("eval", evaluation))
            },
        },
        "configurations": [evaluate_config(corpus, named) for named in configs],
    }


# --- Markdown ------------------------------------------------------------------------


def _f(value: float | None, digits: int = 3) -> str:
    return "—" if value is None else f"{value:.{digits}f}"


def _row(*cells: object) -> str:
    return "| " + " | ".join(str(cell) for cell in cells) + " |"


def _matrix(conf: Mapping[str, Any]) -> list[str]:
    m = conf["matrix"]
    return [
        _row("истина \\ исход", "review_required", "below_threshold", "uncertain"),
        _row("---", "---", "---", "---"),
        *(
            _row(f"derivation_relation={label}", m[key]["review_required"], m[key]["below_threshold"],
                 m[key]["uncertain"])
            for label, key in (("true", "derivation"), ("false", "no_derivation"))
        ),
    ]


def _stats_table(title: str, stats: Mapping[str, Mapping[str, Any]]) -> list[str]:
    lines = [
        _row(title, "пар", "derivation", "review_required", "uncertain", "средний score", "средний raw_score"),
        _row(*["---"] * 7),
    ]
    for name, s in stats.items():
        lines.append(_row(name, s["pairs"], s["derivation"], s["review_required"], s["uncertain"],
                          _f(s["mean_score"]), _f(s["mean_raw_score"])))
    return lines


def render_markdown(report: Mapping[str, Any]) -> str:
    corpus = report["corpus"]
    env = report["environment"]
    pairs = corpus["pairs"]
    hashes = ", ".join(f"{k} `{v[:12]}`" for k, v in report["data_hashes"].items())
    lines = [
        f"# Эксперимент: сравнение методов сходства (версия отчёта `{report['report_version']}`)",
        "",
        (
            f"Пакет {report['package_version']} (код `{report['code_hash'][:12]}`), Python {env['python']}, "
            f"{env['platform']}. Шаблоны заданий: `{report['templates_hash'][:12]}`."
        ),
        "",
        f"Корпус: {corpus['submissions']} сдач, {corpus['students']} студентов, {corpus['families']} семейств. "
        + "; ".join(
            f"пары {part}: {pairs[part]['total']} (derivation {pairs[part]['derivation']}, "
            f"template_only {pairs[part]['template_only']})"
            for part in ("tune", "eval")
        ) + ".",
        "",
        f"Файлы корпуса (SHA-256, 12 символов): {hashes}.",
        "",
        "## Итог на наборе оценки",
        "",
        _row("конфигурация", "роль", "порог (tune)", "F1 tune", "precision", "recall", "F1",
             "доля неопределённых"),
        _row(*["---"] * 8),
    ]
    for c in report["configurations"]:
        e = c["eval"]
        lines.append(_row(c["name"], c["role"], _f(c["threshold"]["threshold"], 4), _f(c["threshold"]["tune_f1"]),
                          _f(e["precision"]), _f(e["recall"]), _f(e["f1"]), _f(e["uncertain_share"])))
    lines += ["", "Правило выбора порога: " + report["configurations"][0]["threshold"]["rule"], ""]
    for c in report["configurations"]:
        lines += [f"## {c['name']}: матрица ошибок (eval)", "", *_matrix(c["eval"]), ""]
        lines += [*_stats_table("отношение (eval)", c["eval_by_relation"]), ""]
        lines += [*_stats_table("шаблон (eval)", c["eval_by_template"]), ""]
        lines += ["Ошибки и неопределённые результаты на eval:", ""]
        if not c["eval_errors"]:
            lines.append("- нет")
        for err in c["eval_errors"]:
            template = ", шаблон" if err["template_only"] else ""
            lines.append(
                f"- `{err['pair_id']}` {err['left_id']}–{err['right_id']} ({err['relation']}{template}): "
                f"**{err['error']}**, score={_f(err['score'])}, raw={_f(err['raw_score'])}"
            )
        lines.append("")
    return "\n".join(lines)
