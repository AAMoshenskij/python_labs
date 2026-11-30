"""Анализ сходства сдач (ЛР 2): token baseline и AST-метод с нормализацией имён."""

from .compare import LineRange, PairResult, TopK, compare_pair, iter_pairs, jaccard, scan_pairs, top_k
from .config import METHODS, SimilarityConfig
from .features import FeatureSet, extract_features
from .index import FeatureIndex, IndexStats
from .pipeline import Issue, IssueLog, build_index, features, read, validate
from .tokens import TemplateSignatures

__all__ = [
    "METHODS",
    "FeatureIndex",
    "FeatureSet",
    "IndexStats",
    "Issue",
    "IssueLog",
    "LineRange",
    "PairResult",
    "SimilarityConfig",
    "TemplateSignatures",
    "TopK",
    "build_index",
    "compare_pair",
    "extract_features",
    "features",
    "iter_pairs",
    "jaccard",
    "read",
    "scan_pairs",
    "top_k",
    "validate",
]
