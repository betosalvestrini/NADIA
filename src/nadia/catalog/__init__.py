"""Hardware-aware model and multimodal sidecar catalogs & recommenders."""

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
from nadia.catalog.sidecars import (
    FullStackRecommendation,
    SidecarKind,
    SidecarRecommendation,
    SidecarSpec,
    evaluate_sidecar,
    load_sidecars,
    recommend_full_stack,
    recommend_sidecars,
)

__all__ = [
    "CompatibilityStatus",
    "DEFAULT_CUSTOM_CATALOG",
    "FullStackRecommendation",
    "ModelArch",
    "ModelRecommendation",
    "ModelSpec",
    "QuantTier",
    "SidecarKind",
    "SidecarRecommendation",
    "SidecarSpec",
    "add_custom_model",
    "evaluate_model",
    "evaluate_sidecar",
    "find_model",
    "inspect_filename_warnings",
    "load_catalog",
    "load_sidecars",
    "recommend_full_stack",
    "recommend_models",
    "recommend_sidecars",
]
