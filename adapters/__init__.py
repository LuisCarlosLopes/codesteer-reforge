"""Camada plugável de Source Adapters do CodeSteer Reforge."""

from adapters.base import (
    DetectionResult,
    LegacyScreenItem,
    NormalizedArtifacts,
    SourceAdapter,
    build_unreadable_binary_gap_rules,
    to_legacy_screens_dict,
)
from adapters.default_atlas import DefaultAtlasAdapter
from adapters.delphi import DelphiAdapter
from adapters.registry import AdapterRegistry, create_default_registry
from adapters.vb6 import VB6Adapter

__all__ = [
    "AdapterRegistry",
    "DefaultAtlasAdapter",
    "DelphiAdapter",
    "DetectionResult",
    "LegacyScreenItem",
    "NormalizedArtifacts",
    "SourceAdapter",
    "VB6Adapter",
    "build_unreadable_binary_gap_rules",
    "create_default_registry",
    "to_legacy_screens_dict",
]
