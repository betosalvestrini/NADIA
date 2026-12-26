"""Hardware-aware model catalog and recommendation engine."""

from nadia.catalog.recommender import (
    DEFAULT_CUSTOM_CATALOG,
    add_custom_model,
    evaluate_model,
    find_model,
    inspect_filename_warnings,
    load_catalog,
    recommend_models,
)
from nadia.catalog.schema import (
    CompatibilityStatus,
    ModelArch,
    ModelRecommendation,
    ModelSpec,
    QuantTier,
)

__all__ = [
    "CompatibilityStatus",
    "DEFAULT_CUSTOM_CATALOG",
    "ModelArch",
    "ModelRecommendation",
    "ModelSpec",
    "QuantTier",
    "add_custom_model",
    "evaluate_model",
    "find_model",
    "inspect_filename_warnings",
    "load_catalog",
    "recommend_models",
]
