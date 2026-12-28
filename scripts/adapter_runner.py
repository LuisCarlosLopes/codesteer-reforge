"""Executor determinístico de Source Adapters em modo estritamente read-only sobre o legado."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator

# Permite execução direta via `python scripts/adapter_runner.py` sem alterar PYTHONPATH.
if __package__ in {None, ""}:
    _ROOT_DIR = Path(__file__).resolve().parent.parent
    if str(_ROOT_DIR) not in sys.path:
        sys.path.insert(0, str(_ROOT_DIR))

from adapters.base import (
    build_unreadable_binary_gap_rules,
    to_data_catalog_dict,
    to_legacy_screens_dict,
)
from adapters.registry import AdapterRegistry, create_default_registry
from scripts._platform import configure_utf8_stdio, resolve_user_path
from scripts.data_extractor import extract_static_data_catalog

_DATA_CATALOG_SCHEMA_PATH: Path = (
    Path(__file__).resolve().parent.parent / "schemas" / "data-catalog.schema.json"
)


@dataclass(frozen=True)
class AdapterRunReport:
    """Relatório consolidado da execução determinística de um SourceAdapter."""

    repo_path: str
    adapter: str
    detection: dict[str, Any]
    artifacts: dict[str, Any]
    inventory: dict[str, Any]
    data_catalog: dict[str, Any]
    surface: dict[str, Any]
    inventory_written_path: str | None = None
    gap_alerts_written_path: str | None = None
    data_catalog_path: str | None = None
    surface_path: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serializa o relatório completo de execução para dicionário JSON/YAML."""
        return {
            "repo_path": self.repo_path,
            "adapter": self.adapter,
            "detection": dict(self.detection),
            "artifacts": dict(self.artifacts),
            "inventory": dict(self.inventory),
            "data_catalog": dict(self.data_catalog),
            "surface": dict(self.surface),
            "inventory_written_path": self.inventory_written_path,
            "gap_alerts_written_path": self.gap_alerts_written_path,
            "data_catalog_path": self.data_catalog_path,
            "surface_path": self.surface_path,
        }


def _validate_data_catalog(data_catalog: dict[str, Any]) -> None:
    """Valida o catálogo As-Is contra `schemas/data-catalog.schema.json` antes da escrita."""
    if not _DATA_CATALOG_SCHEMA_PATH.is_file():
        return
    schema = json.loads(_DATA_CATALOG_SCHEMA_PATH.read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)
    errors = sorted(validator.iter_errors(data_catalog), key=lambda err: list(err.path))
    if errors:
        first = errors[0]
        path_str = ".".join(str(p) for p in first.path) or "<root>"
        raise ValueError(
            f"Catálogo de dados inválido segundo data-catalog.schema.json em '{path_str}': "
            f"{first.message}"
        )


def _write_confined_text(target_path: Path, output_root: Path, content: str) -> str:
    """Grava texto UTF-8 LF garantindo confinamento estrito dentro de `output_root`."""
    resolved_target = target_path.resolve()
    if not resolved_target.is_relative_to(output_root):
        raise ValueError(
            f"Caminho de saída inválido fora de output_dir: {resolved_target}"
        )
    resolved_target.parent.mkdir(parents=True, exist_ok=True)
    resolved_target.write_text(content, encoding="utf-8", newline="\n")
    return str(resolved_target)


def _build_surface_summary(
    project: str,
    adapter_name: str,
    detection_dict: dict[str, Any],
    artifacts_dict: dict[str, Any],
    inventory: dict[str, Any],
    data_catalog: dict[str, Any],
) -> dict[str, Any]:
    """Constrói o resumo determinístico `discovery/surface.json` da superfície do legado."""
    programmables = data_catalog.get("programmables") or []
    return {
        "version": 1,
        "project": project,
        "adapter": adapter_name,
        "detected_languages": list(detection_dict.get("detected_languages") or []),
        "sql_dialect": str(data_catalog.get("sql_dialect") or "ansi_sql"),
        "counts": {
            "screens": int(inventory.get("screen_count", 0)),
            "tables": len(data_catalog.get("tables") or []),
            "views": len(data_catalog.get("views") or []),
            "procedures": sum(1 for p in programmables if p.get("kind") == "procedure"),
            "functions": sum(1 for p in programmables if p.get("kind") == "function"),
            "triggers": sum(1 for p in programmables if p.get("kind") == "trigger"),
            "programmables": len(programmables),
            "embedded_queries": len(data_catalog.get("embedded_queries") or []),
            "unreadable_binaries": len(artifacts_dict.get("unreadable_binaries") or []),
        },
    }


def run_adapter(
    repo_path: Path,
    output_dir: Path | None = None,
    adapter_name: str | None = None,
    write_inventory: bool = False,
    registry: AdapterRegistry | None = None,
) -> dict[str, Any]:
    """Executa detecção, pré-processamento seguro e extração de UI e dados via SourceAdapter."""
    resolved_repo = resolve_user_path(repo_path)
    if not resolved_repo.exists() or not resolved_repo.is_dir():
        raise FileNotFoundError(
            f"Diretório do repositório legado não encontrado: {repo_path}"
        )

    active_registry = registry or create_default_registry()
    if adapter_name is not None:
        adapter = active_registry.get(adapter_name)
        detection = adapter.detect(resolved_repo)
    else:
        adapter, detection = active_registry.detect_best(resolved_repo)

    resolved_output = resolve_user_path(output_dir) if output_dir is not None else None

    if detection.requires_staging:
        if resolved_output is None:
            raise ValueError(
                f"O adaptador '{adapter.name}' exige staging; informe 'output_dir' "
                f"(normalmente .reforge) para manter o repositório legado imutável."
            )
        staging_dir = resolved_output / "staging"
        staging_dir.mkdir(parents=True, exist_ok=True)
    else:
        # Quando não há staging, passa um caminho isolado sem criar diretórios no legado.
        staging_dir = (resolved_output / "staging") if resolved_output is not None else Path("staging")

    artifacts = adapter.preprocess(resolved_repo, staging_dir)
    screens = adapter.extract_ui_inventory(artifacts.working_root)
    inventory = to_legacy_screens_dict(
        items=screens,
        project=resolved_repo.name,
        adapter_name=adapter.name,
        unreadable_binaries=artifacts.unreadable_binaries or None,
    )

    extract_data_fn = getattr(adapter, "extract_data_inventory", None)
    if callable(extract_data_fn):
        raw_catalog = extract_data_fn(artifacts.working_root, project=resolved_repo.name)
        data_catalog = to_data_catalog_dict(
            raw_catalog,
            project=resolved_repo.name,
            adapter_name=adapter.name,
        )
    else:
        data_catalog = extract_static_data_catalog(
            working_root=artifacts.working_root,
            project=resolved_repo.name,
            adapter_name=adapter.name,
        )

    _validate_data_catalog(data_catalog)

    detection_dict = detection.to_dict()
    artifacts_dict = artifacts.to_dict()
    surface = _build_surface_summary(
        project=resolved_repo.name,
        adapter_name=adapter.name,
        detection_dict=detection_dict,
        artifacts_dict=artifacts_dict,
        inventory=inventory,
        data_catalog=data_catalog,
    )

    inventory_written_path: str | None = None
    gap_alerts_written_path: str | None = None
    data_catalog_path: str | None = None
    surface_path: str | None = None

    if write_inventory:
        if resolved_output is None:
            raise ValueError(
                "Para gravar artefatos de discovery (--write-inventory), informe --output."
            )
        discovery_dir = resolved_output / "discovery"

        inventory_written_path = _write_confined_text(
            discovery_dir / "legacy-screens.yaml",
            resolved_output,
            yaml.safe_dump(inventory, sort_keys=False, allow_unicode=True),
        )
        data_catalog_path = _write_confined_text(
            discovery_dir / "data-catalog.yaml",
            resolved_output,
            yaml.safe_dump(data_catalog, sort_keys=False, allow_unicode=True),
        )
        surface_path = _write_confined_text(
            discovery_dir / "surface.json",
            resolved_output,
            json.dumps(surface, ensure_ascii=False, indent=2) + "\n",
        )

        if artifacts.unreadable_binaries:
            gap_payload = build_unreadable_binary_gap_rules(
                unreadable_binaries=artifacts.unreadable_binaries,
                project=resolved_repo.name,
            )
            gap_alerts_written_path = _write_confined_text(
                discovery_dir / "unreadable-binaries-gaps.yaml",
                resolved_output,
                yaml.safe_dump(gap_payload, sort_keys=False, allow_unicode=True),
            )

    report = AdapterRunReport(
        repo_path=str(resolved_repo),
        adapter=adapter.name,
        detection=detection_dict,
        artifacts=artifacts_dict,
        inventory=inventory,
        data_catalog=data_catalog,
        surface=surface,
        inventory_written_path=inventory_written_path,
        gap_alerts_written_path=gap_alerts_written_path,
        data_catalog_path=data_catalog_path,
        surface_path=surface_path,
    )
    return report.to_dict()


def _format_runner_text(result: dict[str, Any]) -> str:
    """Formata o resumo da execução do adaptador para terminal."""
    detection = result["detection"]
    artifacts = result["artifacts"]
    inventory = result["inventory"]
    surface_counts = (result.get("surface") or {}).get("counts") or {}
    languages = ", ".join(detection.get("detected_languages") or []) or "nenhuma detectada"
    converted_count = len(artifacts.get("converted_files") or {})
    unreadable = artifacts.get("unreadable_binaries") or []
    lines = [
        f"Source Adapter: {result['adapter']} (confiança: {detection['confidence']:.2f})",
        f"Repositório: {result['repo_path']}",
        f"Linguagens detectadas: {languages}",
        f"Staging obrigatório: {'sim' if detection['requires_staging'] else 'não'}",
        f"Arquivos normalizados em staging: {converted_count}",
        f"Binários ilegíveis (GAP): {len(unreadable)}",
        f"Telas legadas inventariadas: {inventory['screen_count']}",
        f"Tabelas de banco inventariadas: {surface_counts.get('tables', 0)}",
        f"Views / Programáveis / Queries: {surface_counts.get('views', 0)} / "
        f"{surface_counts.get('programmables', 0)} / {surface_counts.get('embedded_queries', 0)}",
    ]
    if result.get("inventory_written_path"):
        lines.append(f"Inventário gravado em: {result['inventory_written_path']}")
    if result.get("data_catalog_path"):
        lines.append(f"Catálogo de dados gravado em: {result['data_catalog_path']}")
    if result.get("surface_path"):
        lines.append(f"Superfície resumida gravada em: {result['surface_path']}")
    if result.get("gap_alerts_written_path"):
        lines.append(f"Alertas GAP de binários gravados em: {result['gap_alerts_written_path']}")
    warnings = detection.get("warnings") or []
    if warnings:
        lines.append("Avisos:")
        for warning in warnings:
            lines.append(f"  - {warning}")
    return "\n".join(lines)


def _build_arg_parser() -> argparse.ArgumentParser:
    """Constrói o parser CLI de scripts/adapter_runner.py."""
    parser = argparse.ArgumentParser(
        description="Detecta stack e executa SourceAdapter em modo read-only sobre o legado."
    )
    parser.add_argument(
        "--repo",
        type=Path,
        required=True,
        help="Caminho do repositório legado alvo (somente leitura).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Diretório de trabalho do Reforge (normalmente .reforge) para staging e inventário.",
    )
    parser.add_argument(
        "--adapter",
        default=None,
        help="Nome explícito do adaptador (opcional; padrão: detecção automática).",
    )
    parser.add_argument(
        "--write-inventory",
        action="store_true",
        help="Grava discovery/legacy-screens.yaml, data-catalog.yaml e surface.json dentro de --output.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emite saída completa em formato JSON.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Ponto de entrada CLI do executor de Source Adapters."""
    configure_utf8_stdio()
    parser = _build_arg_parser()
    args = parser.parse_args(argv)

    try:
        result = run_adapter(
            repo_path=args.repo,
            output_dir=args.output,
            adapter_name=args.adapter,
            write_inventory=args.write_inventory,
        )
    except (FileNotFoundError, KeyError, RuntimeError, ValueError) as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 1

    if args.as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(_format_runner_text(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
