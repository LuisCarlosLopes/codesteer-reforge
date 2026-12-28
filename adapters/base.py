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


@dataclass(frozen=True)
class LegacyDataInventory:
    """Inventário determinístico de banco de dados extraído de um repositório legado (As-Is)."""

    project: str
    source_adapter: str
    sql_dialect: str = "ansi_sql"
    tables: list[dict[str, Any]] = field(default_factory=list)
    views: list[dict[str, Any]] = field(default_factory=list)
    programmables: list[dict[str, Any]] = field(default_factory=list)
    embedded_queries: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Serializa o inventário de dados para o contrato de `schemas/data-catalog.schema.json`."""
        return {
            "version": 1,
            "project": self.project,
            "source_adapter": self.source_adapter,
            "sql_dialect": self.sql_dialect,
            "tables": list(self.tables),
            "views": list(self.views),
            "programmables": list(self.programmables),
            "embedded_queries": list(self.embedded_queries),
        }


@runtime_checkable
class SourceAdapter(Protocol):
    """Contrato obrigatório para qualquer adaptador de linguagem ou plataforma.

    Adaptadores concretos podem opcionalmente expor `extract_data_inventory(working_root, project="")`
    para enriquecer `discovery/data-catalog.yaml`; o método permanece opcional no Protocol para
    preservar retrocompatibilidade com adaptadores customizados.
    """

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
    unreadable_binaries: list[str] | None = None,
) -> dict[str, Any]:
    """Serializa uma lista de telas no formato padronizado de discovery/legacy-screens.yaml."""
    payload: dict[str, Any] = {
        "version": 1,
        "project": project,
        "adapter": adapter_name,
        "screen_count": len(items),
        "screens": [item.to_dict() for item in items],
    }
    if unreadable_binaries:
        payload["unreadable_binaries"] = list(unreadable_binaries)
    return payload


def to_data_catalog_dict(
    inventory: LegacyDataInventory | dict[str, Any],
    project: str | None = None,
    adapter_name: str | None = None,
) -> dict[str, Any]:
    """Normaliza `LegacyDataInventory` ou dicionário para o formato de `discovery/data-catalog.yaml`."""
    raw = inventory.to_dict() if isinstance(inventory, LegacyDataInventory) else dict(inventory)
    resolved_project = (project or str(raw.get("project") or "")).strip() or "legacy-project"
    resolved_adapter = (
        adapter_name or str(raw.get("source_adapter") or "")
    ).strip() or "default_atlas"
    sql_dialect = str(raw.get("sql_dialect") or "ansi_sql").strip() or "ansi_sql"

    return {
        "version": 1,
        "project": resolved_project,
        "source_adapter": resolved_adapter,
        "sql_dialect": sql_dialect,
        "tables": list(raw.get("tables") or []),
        "views": list(raw.get("views") or []),
        "programmables": list(raw.get("programmables") or []),
        "embedded_queries": list(raw.get("embedded_queries") or []),
    }


def build_unreadable_binary_gap_rules(
    unreadable_binaries: list[str],
    project: str,
    start_index: int = 900,
) -> dict[str, Any]:
    """Gera rascunho de entradas GAP compatível com rule-ledger.schema.json para binários ilegíveis."""
    rules: list[dict[str, Any]] = []
    for offset, binary_ref in enumerate(sorted(set(unreadable_binaries))):
        rule_id = f"BR-{start_index + offset:03d}"
        rules.append(
            {
                "id": rule_id,
                "domain": "binary_dependency_gap",
                "title": f"Artefato binário sem código-fonte: {binary_ref}",
                "statement": (
                    f"O artefato '{binary_ref}' não possui código-fonte legível localmente; "
                    f"exige triagem humana no Gate 1 para confirmar se contém regras ou relatórios críticos."
                ),
                "confidence": "GAP",
                "ui_impact": False,
                "origin": {
                    "source": "code",
                    "location": f"{binary_ref}:binary",
                    "legacy_screens": [],
                },
                "invariants": [],
            }
        )
    return {
        "version": 1,
        "project": project,
        "rules": rules,
    }
