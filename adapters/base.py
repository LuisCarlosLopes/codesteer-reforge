"""Contratos base da camada plugável de Source Adapters do CodeSteer Reforge."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol, runtime_checkable


@dataclass(frozen=True)
class DetectionResult:
    """Resultado da detecção automática de stack no repositório legado."""

    adapter_name: str
    matched: bool
    confidence: float  # Intervalo esperado: 0.0 a 1.0
    detected_languages: list[str] = field(default_factory=list)
    requires_staging: bool = False  # True quando houver conversão de encoding/binário
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Serializa o resultado de detecção para dicionário JSON/YAML."""
        return {
            "adapter_name": self.adapter_name,
            "matched": self.matched,
            "confidence": self.confidence,
            "detected_languages": list(self.detected_languages),
            "requires_staging": self.requires_staging,
            "warnings": list(self.warnings),
        }


@dataclass(frozen=True)
class NormalizedArtifacts:
    """Caminhos de artefatos normalizados em staging (nunca altera o legado)."""

    working_root: Path
    converted_files: dict[str, str] = field(default_factory=dict)  # origem -> staging
    unreadable_binaries: list[str] = field(default_factory=list)  # vira GAP automaticamente

    def to_dict(self) -> dict[str, Any]:
        """Serializa os artefatos normalizados para dicionário JSON/YAML."""
        return {
            "working_root": str(self.working_root),
            "converted_files": dict(self.converted_files),
            "unreadable_binaries": list(self.unreadable_binaries),
        }


@dataclass(frozen=True)
class LegacyScreenItem:
    """Unidade visual extraída de forma determinística do código legado."""

    screen_id: str
    title: str
    source_path: str
    component_count: int
    event_handlers: list[str] = field(default_factory=list)
    referenced_tables: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Serializa a tela legada para dicionário compatível com legacy-screens.yaml."""
        return {
            "screen_id": self.screen_id,
            "title": self.title,
            "source_path": self.source_path,
            "component_count": self.component_count,
            "event_handlers": list(self.event_handlers),
            "referenced_tables": list(self.referenced_tables),
        }


@runtime_checkable
class SourceAdapter(Protocol):
    """Contrato obrigatório para qualquer adaptador de linguagem ou plataforma."""

    name: str

    def detect(self, repo_path: Path) -> DetectionResult:
        """Detecta se o repositório possui assinaturas da stack alvo."""
        ...

    def preprocess(self, repo_path: Path, staging_dir: Path) -> NormalizedArtifacts:
        """Normaliza arquivos em staging_dir sem modificar repo_path."""
        ...

    def extract_ui_inventory(self, working_root: Path) -> list[LegacyScreenItem]:
        """Extrai inventário determinístico de telas/formulários para o discovery."""
        ...


def to_legacy_screens_dict(
    items: list[LegacyScreenItem],
    project: str,
    adapter_name: str,
) -> dict[str, Any]:
    """Serializa uma lista de telas no formato padronizado de discovery/legacy-screens.yaml."""
    return {
        "version": 1,
        "project": project,
        "adapter": adapter_name,
        "screen_count": len(items),
        "screens": [item.to_dict() for item in items],
    }
