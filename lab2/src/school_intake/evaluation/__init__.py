"""Оценка качества методов сходства на размеченном учебном корпусе (ЛР 2, этап Б)."""

from .corpus import Corpus, LabeledPair, Provenance, Split, check_corpus, check_no_leakage, load_corpus
from .experiment import NamedConfig, load_experiment, render_markdown, run_experiment
from .metrics import Confusion, ThresholdChoice, confusion, select_threshold

__all__ = [
    "Confusion",
    "Corpus",
    "LabeledPair",
    "NamedConfig",
    "Provenance",
    "Split",
    "ThresholdChoice",
    "check_corpus",
    "check_no_leakage",
    "confusion",
    "load_corpus",
    "load_experiment",
    "render_markdown",
    "run_experiment",
    "select_threshold",
]
