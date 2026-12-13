"""Executor determinístico de Source Adapters em modo estritamente read-only sobre o legado."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import yaml

# Permite execução direta via `python scripts/adapter_runner.py` sem alterar PYTHONPATH.
if __package__ in {None, ""}:
    _ROOT_DIR = Path(__file__).resolve().parent.parent
    if str(_ROOT_DIR) not in sys.path:
        sys.path.insert(0, str(_ROOT_DIR))

from adapters.base import build_unreadable_binary_gap_rules, to_legacy_screens_dict
from adapters.registry import AdapterRegistry, create_default_registry
from scripts._platform import configure_utf8_stdio, resolve_user_path


def run_adapter(
    repo_path: Path,
    output_dir: Path | None = None,
    adapter_name: str | None = None,
    write_inventory: bool = False,
    registry: AdapterRegistry | None = None,
) -> dict[str, Any]:
    """Executa detecção, pré-processamento seguro e extração de inventário UI via SourceAdapter."""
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

    inventory_written_path: str | None = None
    gap_alerts_written_path: str | None = None
    if write_inventory:
        if resolved_output is None:
            raise ValueError(
                "Para gravar discovery/legacy-screens.yaml (--write-inventory), informe --output."
            )
        target_path = (resolved_output / "discovery" / "legacy-screens.yaml").resolve()
        # Garantia extra de confinamento: nunca gravar fora de output_dir.
        if not target_path.is_relative_to(resolved_output):
            raise ValueError(
                f"Caminho de saída inválido fora de output_dir: {target_path}"
            )
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_text(
            yaml.safe_dump(inventory, sort_keys=False, allow_unicode=True),
            encoding="utf-8",
            newline="\n",
        )
        inventory_written_path = str(target_path)

        if artifacts.unreadable_binaries:
            gap_path = (resolved_output / "discovery" / "unreadable-binaries-gaps.yaml").resolve()
            if not gap_path.is_relative_to(resolved_output):
                raise ValueError(
                    f"Caminho de saída inválido fora de output_dir: {gap_path}"
                )
            gap_payload = build_unreadable_binary_gap_rules(
                unreadable_binaries=artifacts.unreadable_binaries,
                project=resolved_repo.name,
            )
            gap_path.write_text(
                yaml.safe_dump(gap_payload, sort_keys=False, allow_unicode=True),
                encoding="utf-8",
                newline="\n",
            )
            gap_alerts_written_path = str(gap_path)

    return {
        "repo_path": str(resolved_repo),
        "adapter": adapter.name,
        "detection": detection.to_dict(),
        "artifacts": artifacts.to_dict(),
        "inventory": inventory,
        "inventory_written_path": inventory_written_path,
        "gap_alerts_written_path": gap_alerts_written_path,
    }


def _format_runner_text(result: dict[str, Any]) -> str:
    """Formata o resumo da execução do adaptador para terminal."""
    detection = result["detection"]
    artifacts = result["artifacts"]
    inventory = result["inventory"]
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
    ]
    if result.get("inventory_written_path"):
        lines.append(f"Inventário gravado em: {result['inventory_written_path']}")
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
        help="Grava discovery/legacy-screens.yaml dentro de --output.",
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
