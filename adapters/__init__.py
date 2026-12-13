"""Camada plugável de Source Adapters do CodeSteer Reforge."""

from adapters.base import (
    DetectionResult,
    LegacyScreenItem,
    NormalizedArtifacts,
    SourceAdapter,
    to_legacy_screens_dict,
)
from adapters.default_atlas import DefaultAtlasAdapter
from adapters.registry import AdapterRegistry, create_default_registry

__all__ = [
    "AdapterRegistry",
    "DefaultAtlasAdapter",
    "DetectionResult",
    "LegacyScreenItem",
    "NormalizedArtifacts",
    "SourceAdapter",
    "create_default_registry",
    "to_legacy_screens_dict",
]
