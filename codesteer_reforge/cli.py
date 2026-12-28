"""CLI principal Typer do CodeSteer Reforge."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Annotated, Any

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from codesteer_reforge import __version__
from codesteer_reforge.doctor import DoctorCheck, run_doctor
from codesteer_reforge.eval_runner import run_eval_suite
from codesteer_reforge.ide_selector import (
    IDE_DISPLAY_NAMES,
    SelectionCancelledError,
    select_ides_interactively,
)
from codesteer_reforge.installer import (
    SUPPORTED_IDES,
    VALID_SCOPES,
    install_reforge_assets,
)
from codesteer_reforge.paths import (
    list_reforge_modules,
    resolve_klm_budget_path,
    resolve_reforge_dir,
    validate_module_slug,
)
from codesteer_reforge.slice_exporter import (
    DEFAULT_EXPORT_FORMAT,
    VALID_EXPORT_FORMATS,
    ExportPreconditionError,
    export_handoff_bundle,
    export_slice,
)
from codesteer_reforge.ui_kit.preview_server import create_preview_server
from codesteer_reforge.ui_kit.scaffolder import scaffold_prototype
from codesteer_reforge.updater import (
    AUTO_CHECK_TIMEOUT_SECONDS,
    DEFAULT_BRANCH,
    DEFAULT_GITHUB_REPO,
    VALID_UPDATE_METHODS,
    check_for_updates,
    format_update_notice,
    perform_update,
    should_skip_auto_update_check,
)
from scripts._platform import configure_utf8_stdio
from scripts.adapter_runner import run_adapter
from scripts.data_extractor import extract_static_data_catalog
from scripts.evidence import (
    DEFAULT_DELIVERY_BUDGET_BYTES,
    VALID_AUTHORITIES,
    VALID_INSPECT_VIEWS,
    VALID_SOURCE_KINDS,
    import_evidence_to_bundle,
    inspect_reforge_view,
    verify_evidence_bundle,
)
from scripts.klm_calc import evaluate_klm_budget, format_klm_markdown
from scripts.ledger_check import VALID_PHASES, check_reforge_dir
from scripts.prototype_check import check_prototype
from scripts.trace import (
    GATES,
    PHASES,
    advance_phase,
    initialize_state,
    load_state,
    record_gate_approval,
    record_judgement,
)

console = Console()
err_console = Console(stderr=True)
_JSON_EMITTED_IN_CURRENT_RUN: bool = False

# Subdiretórios padrão criados exclusivamente dentro de .reforge/ (ou .reforge/modules/<slug>/) durante o init.
REFORGE_STANDARD_SUBDIRS: tuple[Path, ...] = (
    Path("discovery"),
    Path("reimagine"),
    Path("reimagine") / "workspaces",
    Path("reimagine") / "contracts",
    Path("prototype"),
    Path("verification"),
    Path("verification") / "parity-tests",
    Path("handoff"),
    Path("handoff") / "slices",
)

# Artefatos chave inspecionados pelo comando status.
STATUS_TRACKED_ARTIFACTS: tuple[str, ...] = (
    "discovery/rule-ledger.yaml",
    "discovery/legacy-screens.yaml",
    "discovery/data-catalog.yaml",
    "reimagine/rule-decisions.yaml",
    "reimagine/ux-consolidation-map.yaml",
    "reimagine/target-data-model.yaml",
    "reimagine/thin-slices.yaml",
    "reimagine/klm-budget.yaml",
    "reimagine/DESIGN.md",
    "reimagine/intended-divergence-log.md",
    "prototype/index.html",
    "verification/chesterton-judgement.md",
    "verification/ux-judgement.md",
    "verification/parity-matrix.yaml",
)

app = typer.Typer(
    name="codesteer-reforge",
    help=(
        "CLI determinística do CodeSteer Reforge — engenharia reversa, reimaginação "
        "de domínio/UX, verificação de paridade e handoff agnóstico de Thin Slices "
        "para qualquer harness ou fluxo de implementação."
    ),
    no_args_is_help=True,
    rich_markup_mode="rich",
)


def _emit_json(payload: dict[str, Any]) -> None:
    """Imprime JSON puro em stdout sem formatação ANSI para consumo por scripts e testes."""
    global _JSON_EMITTED_IN_CURRENT_RUN
    _JSON_EMITTED_IN_CURRENT_RUN = True
    typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))


def _resolve_cli_reforge_dir(target: Path, module: str | None) -> Path:
    """Resolve o diretório Reforge validando o slug de módulo com erro amigável na CLI."""
    try:
        return resolve_reforge_dir(target, module=module)
    except ValueError as exc:
        err_console.print(f"[bold red]Erro no parâmetro --module:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc


def _resolve_cli_klm_path(target: Path, module: str | None) -> Path:
    """Resolve klm-budget.yaml considerando --module com erro amigável na CLI."""
    try:
        return resolve_klm_budget_path(target, module=module)
    except ValueError as exc:
        err_console.print(f"[bold red]Erro no parâmetro --module:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc


def _build_modules_summary(modules: list[tuple[str, Path]]) -> list[dict[str, Any]]:
    """Coleta resumo estruturado de todos os módulos inicializados em .reforge/modules/."""
    summary: list[dict[str, Any]] = []
    for slug, module_dir in modules:
        try:
            mod_state = load_state(module_dir)
            gates = mod_state.get("gates", {})
            summary.append(
                {
                    "module": slug,
                    "reforge_dir": str(module_dir),
                    "initialized": True,
                    "current_phase": mod_state.get("current_phase", "-"),
                    "adapter": mod_state.get("adapter", "-"),
                    "atlas_indexed": bool(mod_state.get("atlas_indexed", False)),
                    "gate_1": gates.get("gate_1", {}).get("status", "pending"),
                    "gate_2": gates.get("gate_2", {}).get("status", "pending"),
                    "gate_3": gates.get("gate_3", {}).get("status", "pending"),
                }
            )
        except FileNotFoundError:
            summary.append(
                {
                    "module": slug,
                    "reforge_dir": str(module_dir),
                    "initialized": False,
                    "current_phase": "uninitialized",
                    "adapter": "-",
                    "atlas_indexed": False,
                    "gate_1": "pending",
                    "gate_2": "pending",
                    "gate_3": "pending",
                }
            )
    return summary


def _render_modules_table(modules_summary: list[dict[str, Any]], title: str) -> None:
    """Exibe tabela Rich consolidada dos módulos inicializados em .reforge/modules/."""
    table = Table(title=title)
    table.add_column("Módulo", style="bold cyan")
    table.add_column("Fase")
    table.add_column("Gate 1")
    table.add_column("Gate 2")
    table.add_column("Gate 3")
    table.add_column("Adaptador")
    table.add_column("Atlas")
    for item in modules_summary:
        atlas_str = "[green]Ativo[/green]" if item["atlas_indexed"] else "[yellow]Fallback[/yellow]"
        table.add_row(
            str(item["module"]),
            str(item["current_phase"]),
            str(item["gate_1"]),
            str(item["gate_2"]),
            str(item["gate_3"]),
            str(item["adapter"]),
            atlas_str,
        )
    console.print(table)


def _version_callback(value: bool) -> None:
    """Exibe a versão atual da CLI e encerra imediatamente."""
    if value:
        typer.echo(f"codesteer-reforge {__version__}")
        raise typer.Exit(code=0)


def _notify_if_update_available() -> None:
    """Executa verificação automática com cache TTL e emite aviso discreto em stderr se houver atualização."""
    if _JSON_EMITTED_IN_CURRENT_RUN or "--json" in sys.argv:
        return
    if should_skip_auto_update_check():
        return
    result = check_for_updates(force=False, timeout=AUTO_CHECK_TIMEOUT_SECONDS)
    if result.update_available:
        err_console.print(f"[bold yellow]Aviso:[/bold yellow] {format_update_notice(result)}")


@app.callback()
def main_callback(
    ctx: typer.Context,
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            "-v",
            help="Exibe a versão instalada do CodeSteer Reforge e encerra.",
            callback=_version_callback,
            is_eager=True,
        ),
    ] = False,
    no_update_check: Annotated[
        bool,
        typer.Option(
            "--no-update-check",
            help="Desabilita a verificação automática de atualizações da CLI nesta execução.",
        ),
    ] = False,
) -> None:
    """Ponto de entrada raiz da CLI do CodeSteer Reforge."""
    global _JSON_EMITTED_IN_CURRENT_RUN
    _JSON_EMITTED_IN_CURRENT_RUN = False
    configure_utf8_stdio()
    _ = version

    if (
        not no_update_check
        and not ctx.resilient_parsing
        and ctx.invoked_subcommand not in {None, "update"}
    ):
        ctx.call_on_close(_notify_if_update_available)


@app.command("status")
def status_cmd(
    repo: Annotated[
        Path,
        typer.Option(
            "--repo",
            "-r",
            help="Caminho do repositório legado ou diretamente do diretório .reforge/.",
        ),
    ] = Path("."),
    module: Annotated[
        str | None,
        typer.Option(
            "--module",
            "-m",
            help="Slug do módulo em projetos grandes (isola artefatos em .reforge/modules/<slug>/).",
        ),
    ] = None,
    as_json: Annotated[
        bool,
        typer.Option("--json", help="Emite o status completo em formato JSON."),
    ] = False,
) -> None:
    """Exibe o estado físico atual da sessão em state.json e presença dos artefatos."""
    reforge_dir = _resolve_cli_reforge_dir(repo, module)
    discovered_modules = list_reforge_modules(repo) if module is None else []

    try:
        state = load_state(reforge_dir)
    except FileNotFoundError as exc:
        # Em projetos grandes multi-módulo sem state.json raiz, exibe visão consolidada dos módulos.
        if module is None and discovered_modules:
            modules_summary = _build_modules_summary(discovered_modules)
            payload = {
                "initialized": True,
                "multi_module": True,
                "repo_path": str(repo.expanduser().resolve()),
                "module_count": len(modules_summary),
                "modules": modules_summary,
            }
            if as_json:
                _emit_json(payload)
                return
            _render_modules_table(
                modules_summary,
                title="CodeSteer Reforge — Painel Consolidado de Módulos (.reforge/modules/)",
            )
            console.print(
                "[dim]Dica: use --module <slug> para inspecionar os detalhes e artefatos de um módulo específico.[/dim]"
            )
            return

        if as_json:
            _emit_json(
                {
                    "initialized": False,
                    "module": module,
                    "reforge_dir": str(reforge_dir),
                    "error": str(exc),
                }
            )
        else:
            mod_flag = f" --module {module}" if module else ""
            err_console.print(
                f"[bold red]Sessão não inicializada:[/bold red] {exc}\n"
                f"Execute [cyan]codesteer-reforge init --repo {repo}{mod_flag}[/cyan] para inicializar."
            )
        raise typer.Exit(code=1) from exc

    artifacts_status = {
        rel_path: (reforge_dir / rel_path).is_file() for rel_path in STATUS_TRACKED_ARTIFACTS
    }
    payload: dict[str, Any] = {
        "initialized": True,
        "reforge_dir": str(reforge_dir),
        "state": state,
        "artifacts": artifacts_status,
    }
    active_module = module or state.get("module")
    if active_module:
        payload["module"] = active_module
    if discovered_modules:
        payload["modules"] = _build_modules_summary(discovered_modules)

    if as_json:
        _emit_json(payload)
        return

    atlas_label = (
        "[green]Ativo (.code-index)[/green]"
        if state.get("atlas_indexed")
        else "[cyan]Modo autônomo (Atlas sugerido/opcional; sem .code-index)[/cyan]"
    )
    module_line = f"[bold]Módulo:[/bold] [magenta]{active_module}[/magenta]\n" if active_module else ""
    header = (
        f"[bold]Projeto:[/bold] {state.get('project', '-')}\n"
        f"{module_line}"
        f"[bold]Repositório:[/bold] {state.get('repo_path', '-')}\n"
        f"[bold]Diretório Reforge:[/bold] {reforge_dir}\n"
        f"[bold]Fase atual:[/bold] [cyan]{state.get('current_phase', '-')}[/cyan]\n"
        f"[bold]Adaptador:[/bold] {state.get('adapter', '-')}\n"
        f"[bold]CodeSteer Atlas (opcional):[/bold] {atlas_label}"
    )
    console.print(Panel(header, title="CodeSteer Reforge — Status da Sessão", expand=False))

    gates_table = Table(title="Gates HITL")
    gates_table.add_column("Gate", style="bold")
    gates_table.add_column("Status")
    gates_table.add_column("Aprovado por")
    gates_table.add_column("Observações")

    gates = state.get("gates", {})
    for gate_key in GATES:
        gate_info = gates.get(gate_key, {})
        raw_status = str(gate_info.get("status", "pending"))
        color = "green" if raw_status == "approved" else ("red" if raw_status == "rejected" else "yellow")
        notes = str(gate_info.get("notes") or "-")
        if gate_key == "gate_3":
            slices = gate_info.get("slices") or {}
            if slices:
                approved_slices = [s for s, info in slices.items() if info.get("approved")]
                notes = f"Fatias aprovadas: {', '.join(approved_slices) or 'nenhuma'}"
        gates_table.add_row(
            gate_key,
            f"[{color}]{raw_status}[/{color}]",
            str(gate_info.get("approved_by") or "-"),
            notes,
        )
    console.print(gates_table)

    artifacts_table = Table(title="Artefatos Físicos")
    artifacts_table.add_column("Artefato", style="cyan")
    artifacts_table.add_column("Presente")
    for rel_path, exists in artifacts_status.items():
        mark = "[green]SIM[/green]" if exists else "[dim]NÃO[/dim]"
        artifacts_table.add_row(rel_path, mark)
    console.print(artifacts_table)

    if discovered_modules:
        _render_modules_table(
            payload["modules"],
            title="Módulos Paralelos Detectados (.reforge/modules/)",
        )


@app.command("init")
def init_cmd(
    repo: Annotated[
        Path,
        typer.Option(
            "--repo",
            "-r",
            help="Caminho do repositório legado alvo (leitura estritamente read-only).",
        ),
    ] = Path("."),
    module: Annotated[
        str | None,
        typer.Option(
            "--module",
            "-m",
            help="Slug do módulo em projetos grandes (isola tudo em .reforge/modules/<slug>/).",
        ),
    ] = None,
    project: Annotated[
        str | None,
        typer.Option(
            "--project",
            "-p",
            help="Nome lógico do projeto (padrão: nome do diretório do repositório).",
        ),
    ] = None,
    write_inventory: Annotated[
        bool,
        typer.Option(
            "--write-inventory",
            help="Grava discovery/legacy-screens.yaml automaticamente dentro do diretório Reforge.",
        ),
    ] = False,
    as_json: Annotated[
        bool,
        typer.Option("--json", help="Emite o resultado da inicialização em JSON."),
    ] = False,
) -> None:
    """Inicializa .reforge/ (ou .reforge/modules/<slug>/) de forma 100% isolada e read-only sobre o legado."""
    resolved_repo = repo.expanduser().resolve()
    if not resolved_repo.exists() or not resolved_repo.is_dir():
        err_console.print(f"[bold red]Erro:[/bold red] Repositório não encontrado: {repo}")
        raise typer.Exit(code=1)

    normalized_module: str | None = None
    if module is not None:
        try:
            normalized_module = validate_module_slug(module)
        except ValueError as exc:
            err_console.print(f"[bold red]Erro no parâmetro --module:[/bold red] {exc}")
            raise typer.Exit(code=1) from exc

    project_name = (project or resolved_repo.name).strip()
    reforge_dir = resolve_reforge_dir(resolved_repo, module=normalized_module)

    # Cria exclusivamente subdiretórios dentro de .reforge/, nunca toca no código legado.
    reforge_dir.mkdir(parents=True, exist_ok=True)
    for rel_subdir in REFORGE_STANDARD_SUBDIRS:
        (reforge_dir / rel_subdir).mkdir(parents=True, exist_ok=True)

    try:
        adapter_result = run_adapter(
            repo_path=resolved_repo,
            output_dir=reforge_dir,
            write_inventory=write_inventory,
        )
    except (FileNotFoundError, KeyError, RuntimeError, ValueError) as exc:
        err_console.print(f"[bold red]Erro ao detectar stack via SourceAdapter:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc

    atlas_indexed = (resolved_repo / ".code-index").is_dir()
    state = initialize_state(
        reforge_dir=reforge_dir,
        project=project_name,
        repo_path=resolved_repo,
        adapter_name=str(adapter_result["adapter"]),
        atlas_indexed=atlas_indexed,
        module=normalized_module,
    )

    payload: dict[str, Any] = {
        "reforge_dir": str(reforge_dir),
        "module": normalized_module,
        "state": state,
        "adapter_detection": adapter_result["detection"],
        "artifacts": adapter_result["artifacts"],
        "screen_count": adapter_result["inventory"]["screen_count"],
        "inventory_written_path": adapter_result.get("inventory_written_path"),
        "gap_alerts_written_path": adapter_result.get("gap_alerts_written_path"),
    }

    if as_json:
        _emit_json(payload)
        return

    detection = adapter_result["detection"]
    artifacts = adapter_result["artifacts"]
    langs = ", ".join(detection.get("detected_languages") or []) or "nenhuma detectada"
    converted_count = len(artifacts.get("converted_files") or {})
    unreadable_count = len(artifacts.get("unreadable_binaries") or [])
    atlas_status = (
        "[green]Índice .code-index encontrado[/green]"
        if atlas_indexed
        else "[cyan]Opcional/Sugerido — operando em modo autônomo (dica: 'atlas-index --workspace .' reduz tokens em bases grandes)[/cyan]"
    )
    module_line = f"[bold]Módulo:[/bold] [magenta]{normalized_module}[/magenta]\n" if normalized_module else ""
    body = (
        f"[bold]Projeto:[/bold] {project_name}\n"
        f"{module_line}"
        f"[bold]Diretório isolado:[/bold] {reforge_dir}\n"
        f"[bold]Adaptador selecionado:[/bold] {adapter_result['adapter']} "
        f"(confiança {detection['confidence']:.2f})\n"
        f"[bold]Linguagens detectadas:[/bold] {langs}\n"
        f"[bold]CodeSteer Atlas:[/bold] {atlas_status}\n"
        f"[bold]Arquivos normalizados em staging:[/bold] {converted_count}\n"
        f"[bold]Binários ilegíveis (GAP):[/bold] {unreadable_count}\n"
        f"[bold]Telas inventariadas:[/bold] {adapter_result['inventory']['screen_count']}"
    )
    if adapter_result.get("inventory_written_path"):
        body += f"\n[bold]Inventário gravado em:[/bold] {adapter_result['inventory_written_path']}"
    if adapter_result.get("gap_alerts_written_path"):
        body += f"\n[bold]Alertas GAP gravados em:[/bold] {adapter_result['gap_alerts_written_path']}"

    console.print(Panel(body, title="CodeSteer Reforge Inicializado (Read-Only no Legado)", expand=False))
    for warning in detection.get("warnings") or []:
        console.print(f"[yellow]Aviso:[/yellow] {warning}")


@app.command("adapt")
def adapt_cmd(
    repo: Annotated[
        Path,
        typer.Option(
            "--repo",
            "-r",
            help="Caminho do repositório legado alvo (estritamente read-only).",
        ),
    ] = Path("."),
    module: Annotated[
        str | None,
        typer.Option(
            "--module",
            "-m",
            help="Slug do módulo em projetos grandes (usa .reforge/modules/<slug>/ como saída padrão).",
        ),
    ] = None,
    output: Annotated[
        Path | None,
        typer.Option(
            "--output",
            "-o",
            help="Diretório de saída do Reforge (sobrescreve o padrão .reforge/ ou .reforge/modules/<slug>/).",
        ),
    ] = None,
    adapter: Annotated[
        str | None,
        typer.Option(
            "--adapter",
            "-a",
            help="Nome explícito do SourceAdapter (padrão: detecção automática).",
        ),
    ] = None,
    write_inventory: Annotated[
        bool,
        typer.Option(
            "--write-inventory",
            help="Grava discovery/legacy-screens.yaml no diretório de saída (.reforge).",
        ),
    ] = False,
    as_json: Annotated[
        bool,
        typer.Option("--json", help="Emite o resultado completo da execução em JSON."),
    ] = False,
) -> None:
    """Detecta a stack do legado e extrai inventário de UI via SourceAdapter em modo read-only."""
    resolved_repo = repo.expanduser().resolve()
    # run_adapter só cria staging/discovery quando requires_staging=True ou write_inventory=True.
    effective_output = output if output is not None else _resolve_cli_reforge_dir(resolved_repo, module)

    try:
        result = run_adapter(
            repo_path=resolved_repo,
            output_dir=effective_output,
            adapter_name=adapter,
            write_inventory=write_inventory,
        )
    except (FileNotFoundError, KeyError, RuntimeError, ValueError) as exc:
        err_console.print(f"[bold red]Erro ao executar SourceAdapter:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc

    if as_json:
        _emit_json(result)
        return

    detection = result["detection"]
    artifacts = result["artifacts"]
    inventory = result["inventory"]
    langs = ", ".join(detection.get("detected_languages") or []) or "nenhuma detectada"
    converted_count = len(artifacts.get("converted_files") or {})
    unreadable_count = len(artifacts.get("unreadable_binaries") or [])
    module_line = f"[bold]Módulo:[/bold] [magenta]{module}[/magenta]\n" if module else ""
    body = (
        f"[bold]SourceAdapter:[/bold] {result['adapter']} (confiança {detection['confidence']:.2f})\n"
        f"{module_line}"
        f"[bold]Repositório:[/bold] {result['repo_path']}\n"
        f"[bold]Linguagens:[/bold] {langs}\n"
        f"[bold]Staging obrigatório:[/bold] {'sim' if detection['requires_staging'] else 'não'}\n"
        f"[bold]Arquivos normalizados em staging:[/bold] {converted_count}\n"
        f"[bold]Binários ilegíveis (GAP):[/bold] {unreadable_count}\n"
        f"[bold]Telas inventariadas:[/bold] {inventory['screen_count']}"
    )
    if result.get("inventory_written_path"):
        body += f"\n[bold]Inventário gravado em:[/bold] {result['inventory_written_path']}"
    if result.get("gap_alerts_written_path"):
        body += f"\n[bold]Alertas GAP gravados em:[/bold] {result['gap_alerts_written_path']}"

    console.print(Panel(body, title="Resultado do SourceAdapter", expand=False))
    for warning in detection.get("warnings") or []:
        console.print(f"[yellow]Aviso:[/yellow] {warning}")


@app.command("install")
def install_cmd(
    ide: Annotated[
        str | None,
        typer.Option(
            "--ide",
            help=(
                f"IDE alvo: 'all' ou lista separada por vírgula ({', '.join(SUPPORTED_IDES)}). "
                "Se omitido, abre uma lista interativa de seleção."
            ),
        ),
    ] = None,
    scope: Annotated[
        str,
        typer.Option(
            "--scope",
            help=f"Escopo de instalação dos ativos: {', '.join(VALID_SCOPES)}.",
        ),
    ] = "project",
    target: Annotated[
        Path,
        typer.Option(
            "--target",
            "-t",
            help="Diretório raiz do projeto alvo (usado quando --scope project).",
        ),
    ] = Path("."),
    dry_run: Annotated[
        bool,
        typer.Option("--dry-run", help="Simula a operação sem criar nem remover arquivos/symlinks."),
    ] = False,
    uninstall: Annotated[
        bool,
        typer.Option(
            "--uninstall",
            help="Remove apenas symlinks e arquivos TOML gerenciados pelo CodeSteer Reforge (preserva arquivos reais).",
        ),
    ] = False,
    force: Annotated[
        bool,
        typer.Option(
            "--force",
            help="Substitui arquivos ou symlinks externos conflitantes no destino.",
        ),
    ] = False,
    copy_mode: Annotated[
        bool,
        typer.Option(
            "--copy",
            help="Usa cópias gerenciadas (rastreadas por SHA-256) em vez de symlinks (também ativado automaticamente no Windows sem privilégio de symlink).",
        ),
    ] = False,
    as_json: Annotated[
        bool,
        typer.Option("--json", help="Emite o relatório estruturado da instalação em JSON."),
    ] = False,
) -> None:
    """Distribui skills e subagentes de .reforge/ para as IDEs/harnesses suportados (symlinks/cópia gerenciada + TOML no Codex)."""
    selected_ide_arg: str | list[str]
    if ide is None:
        if as_json:
            err_console.print(
                "[bold red]Erro na instalação multi-IDE:[/bold red] "
                "Em modo --json, informe explicitamente --ide (ex.: --ide cursor ou --ide all)."
            )
            raise typer.Exit(code=1)

        try:
            chosen_ides = select_ides_interactively(
                scope=scope,
                uninstall=uninstall,
                dry_run=dry_run,
                console=console,
            )
        except ValueError as exc:
            err_console.print(f"[bold red]Erro na instalação multi-IDE:[/bold red] {exc}")
            raise typer.Exit(code=1) from exc
        except SelectionCancelledError as exc:
            err_console.print(
                "[yellow]Operação cancelada.[/yellow] "
                "Para executar sem menu interativo, informe [cyan]--ide <nome|all>[/cyan]."
            )
            raise typer.Exit(code=130) from exc

        selected_labels = ", ".join(IDE_DISPLAY_NAMES.get(name, name) for name in chosen_ides)
        console.print(f"[bold cyan]IDEs selecionadas:[/bold cyan] {selected_labels}")
        selected_ide_arg = chosen_ides
    else:
        selected_ide_arg = ide

    try:
        report = install_reforge_assets(
            ide=selected_ide_arg,
            scope=scope,
            target_root=target,
            dry_run=dry_run,
            uninstall=uninstall,
            force=force,
            copy_mode=copy_mode,
        )
    except (FileNotFoundError, ValueError) as exc:
        err_console.print(f"[bold red]Erro na instalação multi-IDE:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc

    if as_json:
        _emit_json(report.to_dict())
        if report.has_conflicts:
            raise typer.Exit(code=1)
        return

    mode_label = "DESINSTALAÇÃO" if uninstall else "INSTALAÇÃO"
    if dry_run:
        mode_label += " (DRY-RUN)"

    summary_table = Table(title=f"Distribuição Multi-IDE — {mode_label}")
    summary_table.add_column("Métrica", style="bold")
    summary_table.add_column("Quantidade", justify="right")
    summary_table.add_row("IDEs alvo", ", ".join(report.ides))
    summary_table.add_row("Escopo", report.scope)
    summary_table.add_row("Raiz de destino", str(report.target_root))
    summary_table.add_row("Criados", f"[green]{len(report.created)}[/green]")
    summary_table.add_row("Atualizados", f"[cyan]{len(report.updated)}[/cyan]")
    summary_table.add_row("Ignorados (idempotentes)", f"[dim]{len(report.skipped)}[/dim]")
    summary_table.add_row("Removidos", f"[yellow]{len(report.removed)}[/yellow]")
    summary_table.add_row(
        "Conflitos",
        f"[bold red]{len(report.conflicts)}[/bold red]" if report.conflicts else "0",
    )
    console.print(summary_table)

    if report.conflicts:
        conflict_table = Table(title="Conflitos Detectados (não sobrescritos)")
        conflict_table.add_column("IDE")
        conflict_table.add_column("Destino")
        conflict_table.add_column("Motivo")
        for conflict in report.conflicts:
            conflict_table.add_row(conflict.ide, str(conflict.destination), conflict.reason)
        console.print(conflict_table)
        raise typer.Exit(code=1)


@app.command("check")
def check_cmd(
    target: Annotated[
        Path | None,
        typer.Argument(
            help="Caminho do repositório legado ou diretório de artefatos Reforge.",
        ),
    ] = None,
    repo: Annotated[
        Path | None,
        typer.Option(
            "--repo",
            "--root",
            "-r",
            help="Caminho alternativo do repositório ou diretório Reforge (compatível com --root).",
        ),
    ] = None,
    module: Annotated[
        str | None,
        typer.Option(
            "--module",
            "-m",
            help="Slug do módulo em projetos grandes (valida .reforge/modules/<slug>/).",
        ),
    ] = None,
    phase: Annotated[
        str,
        typer.Option(
            "--phase",
            "-p",
            help=f"Fase a validar: {', '.join(VALID_PHASES)}.",
        ),
    ] = "all",
    strict_gaps: Annotated[
        bool,
        typer.Option(
            "--strict-gaps",
            help="Trata regras com confidence=GAP na fase discovery como erro bloqueante.",
        ),
    ] = False,
    as_json: Annotated[
        bool,
        typer.Option("--json", help="Emite o relatório completo do ledger_check em JSON."),
    ] = False,
) -> None:
    """Valida todos os artefatos YAML contra os JSON Schemas e as 8 invariantes de fechamento."""
    chosen_target = target or repo or Path(".")
    reforge_dir = _resolve_cli_reforge_dir(chosen_target, module)

    try:
        report = check_reforge_dir(
            reforge_dir=reforge_dir,
            phase=phase,
            strict_gaps=strict_gaps,
        )
    except (FileNotFoundError, ValueError) as exc:
        err_console.print(f"[bold red]Erro na validação do ledger:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc

    if as_json:
        _emit_json(report.to_dict())
        raise typer.Exit(code=0 if report.passed else 1)

    status_badge = "[bold green]PASS[/bold green]" if report.passed else "[bold red]FAIL[/bold red]"
    summary = report.summary
    module_line = f"[bold]Módulo:[/bold] [magenta]{module}[/magenta]\n" if module else ""
    panel_body = (
        f"{module_line}"
        f"[bold]Diretório:[/bold] {reforge_dir}\n"
        f"[bold]Fase:[/bold] {report.phase} | [bold]Status:[/bold] {status_badge}\n"
        f"[bold]Regras:[/bold] {summary.get('rules_total', 0)} | "
        f"[bold]Decisões:[/bold] {summary.get('decisions_total', 0)} | "
        f"[bold]Workspaces:[/bold] {summary.get('workspaces_total', 0)} | "
        f"[bold]Paridade:[/bold] {summary.get('parity_entries_total', 0)}\n"
        f"[bold]Erros:[/bold] {len(report.errors)} | [bold]Avisos:[/bold] {len(report.warnings)}"
    )
    console.print(Panel(panel_body, title="Ledger Check — Rastreabilidade Fechada", expand=False))

    if report.errors:
        err_table = Table(title="Erros Bloqueantes")
        err_table.add_column("Código", style="bold red")
        err_table.add_column("Arquivo")
        err_table.add_column("Mensagem")
        for issue in report.errors:
            loc = f"{issue.file} ({issue.path})" if issue.path else issue.file
            err_table.add_row(issue.code, loc, issue.message)
        console.print(err_table)

    if report.warnings:
        warn_table = Table(title="Avisos")
        warn_table.add_column("Código", style="bold yellow")
        warn_table.add_column("Arquivo")
        warn_table.add_column("Mensagem")
        for issue in report.warnings:
            loc = f"{issue.file} ({issue.path})" if issue.path else issue.file
            warn_table.add_row(issue.code, loc, issue.message)
        console.print(warn_table)

    raise typer.Exit(code=0 if report.passed else 1)


@app.command("klm")
def klm_cmd(
    target: Annotated[
        Path | None,
        typer.Argument(
            help="Caminho direto para klm-budget.yaml, diretório .reforge/ ou repositório.",
        ),
    ] = None,
    file: Annotated[
        Path | None,
        typer.Option(
            "--file",
            "--repo",
            "-f",
            help="Caminho alternativo para klm-budget.yaml ou diretório Reforge.",
        ),
    ] = None,
    module: Annotated[
        str | None,
        typer.Option(
            "--module",
            "-m",
            help="Slug do módulo em projetos grandes (lê .reforge/modules/<slug>/reimagine/klm-budget.yaml).",
        ),
    ] = None,
    fail_on_regression: Annotated[
        bool,
        typer.Option(
            "--fail-on-regression",
            help="Retorna código de saída 1 caso exista regressão de tempo em qualquer tarefa.",
        ),
    ] = False,
    min_reduction: Annotated[
        float,
        typer.Option(
            "--min-reduction",
            help="Percentual mínimo de redução exigido no tempo total (padrão: 0.0).",
        ),
    ] = 0.0,
    markdown: Annotated[
        bool,
        typer.Option("--markdown", help="Emite o relatório comparativo formatado em Markdown."),
    ] = False,
    as_json: Annotated[
        bool,
        typer.Option("--json", help="Emite o resultado completo de KLM-GOMS em JSON."),
    ] = False,
) -> None:
    """Calcula o orçamento ergonômico KLM-GOMS comparando fluxo legado vs. novo workspace."""
    chosen_target = target or file or Path(".")
    klm_path = _resolve_cli_klm_path(chosen_target, module)

    try:
        report = evaluate_klm_budget(klm_path=klm_path, min_reduction_pct=min_reduction)
    except (FileNotFoundError, ValueError) as exc:
        err_console.print(f"[bold red]Erro ao calcular KLM-GOMS:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc

    if as_json:
        _emit_json(report.to_dict())
    elif markdown:
        typer.echo(format_klm_markdown(report))
    else:
        title_suffix = f" ({module})" if module else ""
        table = Table(title=f"Orçamento KLM-GOMS — {report.workspace_id}{title_suffix}")
        table.add_column("Tarefa", style="bold")
        table.add_column("Legado (s)", justify="right")
        table.add_column("Alvo (s)", justify="right")
        table.add_column("Redução (%)", justify="right")
        table.add_column("Trocas Tela", justify="center")
        table.add_column("Homing (H)", justify="center")
        table.add_column("Status")

        for task in report.tasks:
            if task.is_regression:
                status_str = "[bold red]REGRESSÃO[/bold red]"
            elif task.meets_recommended_target:
                status_str = "[bold green]PASS (>=30%)[/bold green]"
            else:
                status_str = "[yellow]WARN (<30%)[/yellow]"
            table.add_row(
                f"{task.task_id}: {task.name}",
                f"{task.legacy_time_sec:.2f}",
                f"{task.target_time_sec:.2f}",
                f"{task.time_reduction_pct:.2f}%",
                f"{task.legacy_screen_switches} → {task.target_screen_switches}",
                f"{task.legacy_homing} → {task.target_homing}",
                status_str,
            )

        total_status = (
            "[bold red]REGRESSÃO[/bold red]"
            if report.has_regression
            else (
                "[bold green]META ATINGIDA (>=30%)[/bold green]"
                if report.meets_recommended_target
                else "[yellow]SEM REGRESSÃO (<30%)[/yellow]"
            )
        )
        table.add_row(
            "[bold]TOTAL[/bold]",
            f"[bold]{report.total_legacy_time_sec:.2f}[/bold]",
            f"[bold]{report.total_target_time_sec:.2f}[/bold]",
            f"[bold]{report.total_time_reduction_pct:.2f}%[/bold]",
            f"[bold]{report.total_legacy_screen_switches} → {report.total_target_screen_switches}[/bold]",
            f"[bold]{report.total_legacy_homing} → {report.total_target_homing}[/bold]",
            total_status,
        )
        console.print(table)

    failed = (fail_on_regression and report.has_regression) or (not report.meets_min_reduction)
    raise typer.Exit(code=1 if failed else 0)


@app.command("gate")
def gate_cmd(
    gate_name: Annotated[
        str,
        typer.Argument(help=f"Identificador do gate HITL: {', '.join(GATES)}."),
    ],
    approved_by: Annotated[
        str,
        typer.Option(
            "--approved-by",
            help="Nome ou identificador do revisor humano responsável pela decisão.",
        ),
    ],
    repo: Annotated[
        Path,
        typer.Option(
            "--repo",
            "-r",
            help="Caminho do repositório legado ou diretório .reforge/.",
        ),
    ] = Path("."),
    module: Annotated[
        str | None,
        typer.Option(
            "--module",
            "-m",
            help="Slug do módulo em projetos grandes (.reforge/modules/<slug>/).",
        ),
    ] = None,
    notes: Annotated[
        str,
        typer.Option("--notes", help="Observações ou justificativa da decisão do gate."),
    ] = "",
    reject: Annotated[
        bool,
        typer.Option("--reject", help="Registra rejeição em vez de aprovação do gate."),
    ] = False,
    slice_id: Annotated[
        str | None,
        typer.Option(
            "--slice",
            help="Identificador da fatia entregue (obrigatório para gate_3).",
        ),
    ] = None,
    as_json: Annotated[
        bool,
        typer.Option("--json", help="Emite o estado atualizado em formato JSON."),
    ] = False,
) -> None:
    """Registra aprovação ou rejeição humana de um Gate HITL após validar pré-condições físicas."""
    reforge_dir = _resolve_cli_reforge_dir(repo, module)

    try:
        state = record_gate_approval(
            reforge_dir=reforge_dir,
            gate=gate_name,
            approved_by=approved_by,
            notes=notes,
            approved=not reject,
            slice_id=slice_id,
        )
    except (FileNotFoundError, ValueError) as exc:
        err_console.print(f"[bold red]Erro ao registrar decisão de gate:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc

    if as_json:
        _emit_json(state)
        return

    decision = "[bold red]REJEITADO[/bold red]" if reject else "[bold green]APROVADO[/bold green]"
    module_line = f"[bold]Módulo:[/bold] [magenta]{module}[/magenta]\n" if module else ""
    extra = f"\n[bold]Fatia:[/bold] {slice_id}" if slice_id else ""
    console.print(
        Panel(
            f"{module_line}"
            f"[bold]Gate:[/bold] {gate_name}\n"
            f"[bold]Decisão:[/bold] {decision}\n"
            f"[bold]Responsável:[/bold] {approved_by}{extra}\n"
            f"[bold]Observações:[/bold] {notes or '-'}",
            title="Decisão HITL Registrada em state.json",
            expand=False,
        )
    )


@app.command("advance")
def advance_cmd(
    phase: Annotated[
        str,
        typer.Argument(help=f"Fase alvo para transição: {', '.join(PHASES)}."),
    ],
    repo: Annotated[
        Path,
        typer.Option(
            "--repo",
            "-r",
            help="Caminho do repositório legado ou diretório .reforge/.",
        ),
    ] = Path("."),
    module: Annotated[
        str | None,
        typer.Option(
            "--module",
            "-m",
            help="Slug do módulo em projetos grandes (.reforge/modules/<slug>/).",
        ),
    ] = None,
    actor: Annotated[
        str,
        typer.Option("--actor", help="Identificador do agente ou operador que solicita o avanço."),
    ] = "reforge-orchestrator",
    as_json: Annotated[
        bool,
        typer.Option("--json", help="Emite o estado atualizado em JSON."),
    ] = False,
) -> None:
    """Avança a fase da máquina de estados em state.json validando pré-condições."""
    reforge_dir = _resolve_cli_reforge_dir(repo, module)

    try:
        state = advance_phase(
            reforge_dir=reforge_dir,
            target_phase=phase,
            actor=actor,
        )
    except (FileNotFoundError, ValueError) as exc:
        err_console.print(f"[bold red]Transição de fase bloqueada:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc

    if as_json:
        _emit_json(state)
        return

    module_line = f"[bold]Módulo:[/bold] [magenta]{module}[/magenta]\n" if module else ""
    console.print(
        Panel(
            f"{module_line}"
            f"[bold]Nova fase ativa:[/bold] [cyan]{state['current_phase']}[/cyan]\n"
            f"[bold]Ator:[/bold] {actor}\n"
            f"[bold]Atualizado em:[/bold] {state.get('updated_at', '-')}",
            title="Fase Avançada com Sucesso",
            expand=False,
        )
    )


@app.command("export")
def export_cmd(
    target: Annotated[
        Path,
        typer.Option(
            "--target",
            "-t",
            help="Diretório raiz do projeto alvo onde o pacote completo de handoff será exportado.",
        ),
    ],
    slice_slug: Annotated[
        str | None,
        typer.Option(
            "--slice",
            "-s",
            help="Filtro opcional de uma única Thin Slice (ex.: 001-order-release). Omitido = exporta 100% da aplicação (Blueprint + todas as slices 000..NNN).",
        ),
    ] = None,
    export_format: Annotated[
        str,
        typer.Option(
            "--format",
            "-f",
            help=f"Layout de exportação: {', '.join(VALID_EXPORT_FORMATS)} (padrão: {DEFAULT_EXPORT_FORMAT}).",
        ),
    ] = DEFAULT_EXPORT_FORMAT,
    output_dir: Annotated[
        Path | None,
        typer.Option(
            "--output-dir",
            "-o",
            help="Subdiretório relativo ao projeto alvo (ou caminho absoluto) para gravar o pacote (padrão: reforge-handoff/ ou .memory-bank/).",
        ),
    ] = None,
    repo: Annotated[
        Path,
        typer.Option(
            "--repo",
            "-r",
            help="Caminho do repositório legado ou diretamente do diretório de artefatos Reforge.",
        ),
    ] = Path("."),
    module: Annotated[
        str | None,
        typer.Option(
            "--module",
            "-m",
            help="Slug do módulo em projetos grandes (.reforge/modules/<slug>/); preserva ADRs e constitution.md de múltiplos módulos sem colisão.",
        ),
    ] = None,
    force: Annotated[
        bool,
        typer.Option(
            "--force",
            help="Ignora bloqueios de pré-condição (Gate 2 / ledger_check / juízes) registrando avisos explícitos.",
        ),
    ] = False,
    as_json: Annotated[
        bool,
        typer.Option("--json", help="Emite o relatório da exportação em formato JSON."),
    ] = False,
) -> None:
    """Exporta o Blueprint completo + todas as Thin Slices ordenadas (Zero-Pause) ou uma fatia filtrada."""
    reforge_dir = _resolve_cli_reforge_dir(repo, module)
    normalized_module = validate_module_slug(module) if module is not None else None

    try:
        if slice_slug is not None:
            report: Any = export_slice(
                reforge_dir=reforge_dir,
                slice_slug=slice_slug,
                target_project=target,
                export_format=export_format,
                output_dir=output_dir,
                force=force,
                module=normalized_module,
            )
            is_bundle = False
        else:
            report = export_handoff_bundle(
                reforge_dir=reforge_dir,
                target_project=target,
                export_format=export_format,
                output_dir=output_dir,
                module=normalized_module,
                force=force,
                complete_state=True,
            )
            is_bundle = True
    except (ExportPreconditionError, FileNotFoundError, ValueError) as exc:
        if as_json:
            payload: dict[str, Any] = {"exported": False, "error": str(exc)}
            if isinstance(exc, ExportPreconditionError):
                payload["violations"] = exc.violations
            _emit_json(payload)
        else:
            err_console.print(f"[bold red]Exportação bloqueada:[/bold red]\n{exc}")
        raise typer.Exit(code=1) from exc

    if as_json:
        _emit_json(report.to_dict())
        return

    module_line = f"[bold]Módulo:[/bold] [magenta]{report.module}[/magenta]\n" if report.module else ""
    if is_bundle:
        slices_str = ", ".join(report.slices_exported) if report.slices_exported else "-"
        body = (
            f"{module_line}"
            f"[bold]Modo:[/bold] [green]Full-Application Blueprint + All Slices (Zero-Pause)[/green]\n"
            f"[bold]Fatias exportadas ({len(report.slices_exported)}):[/bold] [cyan]{slices_str}[/cyan]\n"
            f"[bold]Formato:[/bold] {report.export_format}\n"
            f"[bold]Diretório raiz de saída:[/bold] {report.output_dir}\n"
            f"[bold]Arquivos gerados:[/bold] {len(report.written_files)}"
        )
        panel_title = "Handoff Completo da Aplicação Concluído"
        handoff_file = report.output_dir / "HANDOFF.md"
    else:
        body = (
            f"{module_line}"
            f"[bold]Fatia exportada:[/bold] [cyan]{report.slice_slug}[/cyan]\n"
            f"[bold]Formato:[/bold] {report.export_format}\n"
            f"[bold]Diretório raiz de saída:[/bold] {report.output_dir}\n"
            f"[bold]Diretório da fatia:[/bold] {report.slice_output_dir}\n"
            f"[bold]Arquivos gerados:[/bold] {len(report.written_files)}"
        )
        panel_title = "Handoff de Thin Slice Concluído"
        handoff_file = report.slice_output_dir / "HANDOFF.md"
        if not handoff_file.is_file():
            handoff_file = report.slice_output_dir / "SLICE.md"

    console.print(Panel(body, title=panel_title, expand=False))

    files_table = Table(title="Artefatos Gravados no Projeto Alvo")
    files_table.add_column("Caminho Relativo", style="green")
    for path in report.written_files:
        try:
            rel_label = path.relative_to(report.output_dir).as_posix()
        except ValueError:
            rel_label = str(path)
        files_table.add_row(rel_label)
    console.print(files_table)

    for warning in report.warnings:
        console.print(f"[yellow]Aviso:[/yellow] {warning}")

    console.print(
        "\n[bold]Próximo passo no projeto alvo (qualquer harness, IDE, modelo ou equipe):[/bold]\n"
        f"  1. Aponte seu agente/equipe de implementação para o guia executivo: [cyan]{handoff_file}[/cyan]\n"
        "  2. Siga a ordem do DAG em [cyan]slices/execution-plan.yaml[/cyan] começando por [cyan]000-foundation[/cyan] até a última fatia."
    )


@app.command("eval")
def eval_cmd(
    evals_dir: Annotated[
        Path | None,
        typer.Option(
            "--evals-dir",
            help="Diretório customizado de casos de calibração (padrão: evals/ do repositório).",
        ),
    ] = None,
    as_json: Annotated[
        bool,
        typer.Option("--json", help="Emite o relatório completo da suíte de calibração em JSON."),
    ] = False,
) -> None:
    """Executa a suíte determinística de calibração adversarial (evals/cases/*)."""
    try:
        report = run_eval_suite(evals_dir=evals_dir)
    except (FileNotFoundError, ValueError) as exc:
        err_console.print(f"[bold red]Erro ao executar suíte de avaliação:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc

    if as_json:
        _emit_json(report.to_dict())
        raise typer.Exit(code=0 if report.passed else 1)

    table = Table(title="Suíte de Calibração Determinística — CodeSteer Reforge")
    table.add_column("Caso", style="bold")
    table.add_column("Esperado", justify="center")
    table.add_column("Obtido", justify="center")
    table.add_column("Detectores Esperados")
    table.add_column("Detectores Disparados")
    table.add_column("Resultado", justify="center")

    for result in report.results:
        status_cell = "[bold green]PASS[/bold green]" if result.passed else "[bold red]FAIL[/bold red]"
        expected_det = ", ".join(result.expected_detectors) or "-"
        triggered_det = ", ".join(result.triggered_detectors) or "-"
        table.add_row(
            result.case_id,
            result.expected_verdict,
            result.actual_verdict,
            expected_det,
            triggered_det,
            status_cell,
        )

    console.print(table)
    summary_color = "green" if report.passed else "red"
    console.print(
        f"\n[bold {summary_color}]Resumo da calibração:[/bold {summary_color}] "
        f"{report.passed_cases}/{report.total_cases} casos aprovados "
        f"(falhas: {report.failed_cases})."
    )

    if not report.passed:
        for result in report.results:
            if not result.passed:
                err_console.print(
                    f"[red]- Falha em {result.case_id}:[/red] esperado={result.expected_verdict}, "
                    f"obtido={result.actual_verdict}, detectores ausentes={result.missing_detectors}"
                )

    raise typer.Exit(code=0 if report.passed else 1)


@app.command("update")
def update_cmd(
    check_only: Annotated[
        bool,
        typer.Option(
            "--check",
            "-c",
            help="Apenas verifica se há nova versão ou commit disponível, sem instalar nada.",
        ),
    ] = False,
    dry_run: Annotated[
        bool,
        typer.Option(
            "--dry-run",
            help="Exibe o método detectado e os comandos de atualização sem executá-los.",
        ),
    ] = False,
    force: Annotated[
        bool,
        typer.Option(
            "--force",
            help="Força a atualização/reinstalação mesmo se a versão atual já parecer atualizada.",
        ),
    ] = False,
    method: Annotated[
        str,
        typer.Option(
            "--method",
            help=f"Método de atualização: {', '.join(VALID_UPDATE_METHODS)} (padrão: auto).",
        ),
    ] = "auto",
    branch: Annotated[
        str,
        typer.Option(
            "--branch",
            help=f"Branch Git remota utilizada na verificação e atualização (padrão: {DEFAULT_BRANCH}).",
        ),
    ] = DEFAULT_BRANCH,
    repo_slug: Annotated[
        str | None,
        typer.Option(
            "--repo-slug",
            help=f"Repositório GitHub no formato owner/repo (padrão: {DEFAULT_GITHUB_REPO}).",
        ),
    ] = None,
    as_json: Annotated[
        bool,
        typer.Option("--json", help="Emite o resultado completo da verificação/atualização em JSON."),
    ] = False,
) -> None:
    """Verifica e atualiza a CLI do CodeSteer Reforge (detecção automática de uv tool, git clone ou pip)."""
    try:
        report = perform_update(
            check_only=check_only,
            dry_run=dry_run,
            force=force,
            method=method,
            repo=repo_slug,
            branch=branch,
        )
    except ValueError as exc:
        if as_json:
            _emit_json({"updated": False, "error": str(exc)})
        else:
            err_console.print(f"[bold red]Erro no comando update:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc

    if as_json:
        _emit_json(report.to_dict())
        raise typer.Exit(code=1 if report.error else 0)

    check = report.check_result
    installed_label = check.installed_version if check else __version__
    if check and check.installed_commit:
        installed_label += f" ({check.installed_commit[:7]})"

    remote_label = "-"
    if check and check.checked:
        remote_label = check.latest_version or check.installed_version
        if check.latest_commit:
            remote_label += f" ({check.latest_commit[:7]})"

    if report.error:
        status_label = "[bold red]FALHA[/bold red]"
    elif report.updated:
        status_label = "[bold green]ATUALIZADO[/bold green]"
    elif report.dry_run:
        status_label = "[bold cyan]DRY-RUN[/bold cyan]"
    elif check and check.update_available:
        status_label = "[bold yellow]ATUALIZAÇÃO DISPONÍVEL[/bold yellow]"
    else:
        status_label = "[bold green]ATUALIZADO[/bold green]"

    body_lines = [
        f"[bold]Status:[/bold] {status_label}",
        f"[bold]Instalado:[/bold] {installed_label}",
        f"[bold]Remoto ({check.repo if check else (repo_slug or DEFAULT_GITHUB_REPO)}@{branch}):[/bold] {remote_label}",
        f"[bold]Método:[/bold] {report.method}",
        f"[bold]Resumo:[/bold] {report.message}",
    ]
    if check and check.release_url:
        body_lines.append(f"[bold]Referência:[/bold] {check.release_url}")

    console.print(Panel("\n".join(body_lines), title="CodeSteer Reforge — Atualização da CLI", expand=False))

    if report.commands and (report.dry_run or report.updated or report.error):
        console.print("[bold]Comandos:[/bold]")
        for cmd in report.commands:
            console.print(f"  [cyan]{' '.join(cmd)}[/cyan]")

    if report.error:
        err_console.print(f"[bold red]Detalhe do erro:[/bold red] {report.error}")
        raise typer.Exit(code=1)

    if report.updated:
        console.print(
            "\n[dim]Dica: se você instalou skills/juízes com --copy (ex.: Windows sem symlink), "
            "rode 'codesteer-reforge install --ide all --scope global' para sincronizá-los.[/dim]"
        )


def _format_doctor_status(status: str) -> str:
    """Formata o status de uma verificação do doctor com cores Rich."""
    mapping = {
        "ok": "[bold green]OK[/bold green]",
        "warn": "[bold yellow]WARN[/bold yellow]",
        "fail": "[bold red]FAIL[/bold red]",
        "not_configured": "[dim]OPCIONAL[/dim]",
    }
    return mapping.get(status, status)


def _render_doctor_table(title: str, checks: list[DoctorCheck]) -> None:
    """Renderiza uma tabela Rich de verificações do comando doctor."""
    table = Table(title=title)
    table.add_column("Verificação", style="cyan")
    table.add_column("Status", justify="center")
    table.add_column("Resumo")
    table.add_column("Remediação / Dica", style="dim")
    for check in checks:
        table.add_row(
            check.check_id,
            _format_doctor_status(check.status),
            check.summary,
            check.remediation or "-",
        )
    console.print(table)


@app.command("doctor")
def doctor_cmd(
    ide: Annotated[
        str | None,
        typer.Option(
            "--ide",
            help=f"Audita explicitamente IDE(s) específica(s) ({', '.join(SUPPORTED_IDES)} ou 'all').",
        ),
    ] = None,
    scope: Annotated[
        str,
        typer.Option(
            "--scope",
            help=f"Escopo da auditoria de IDEs: {', '.join(VALID_SCOPES)} (padrão: project).",
        ),
    ] = "project",
    target: Annotated[
        Path | None,
        typer.Option(
            "--target",
            "-t",
            help="Diretório do projeto alvo ao auditar --scope project.",
        ),
    ] = None,
    repo: Annotated[
        Path | None,
        typer.Option(
            "--repo",
            "-r",
            help="Repositório legado opcional para verificar sessão .reforge/, evidências e índice Atlas.",
        ),
    ] = None,
    module: Annotated[
        str | None,
        typer.Option(
            "--module",
            "-m",
            help="Slug do módulo em projetos multi-módulo (.reforge/modules/<slug>/).",
        ),
    ] = None,
    as_json: Annotated[
        bool,
        typer.Option("--json", help="Emite o relatório completo de prontidão em JSON."),
    ] = False,
) -> None:
    """Diagnostica prontidão do ambiente, IDEs, ferramentas opcionais (Atlas) e sessão."""
    try:
        normalized_module = validate_module_slug(module) if module is not None else None
        report = run_doctor(
            ide=ide,
            scope=scope,
            target=target,
            repo=repo,
            module=normalized_module,
        )
    except ValueError as exc:
        if as_json:
            _emit_json({"healthy": False, "error": str(exc)})
        else:
            err_console.print(f"[bold red]Erro no comando doctor:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc

    if as_json:
        _emit_json(report.to_dict())
        raise typer.Exit(code=0 if report.healthy else 1)

    status_badge = "[bold green]HEALTHY[/bold green]" if report.healthy else "[bold red]UNHEALTHY[/bold red]"
    header = (
        f"[bold]Estado geral:[/bold] {status_badge} (escopo: {report.scope_mode})\n"
        f"[bold]Versão CLI:[/bold] {report.version}\n"
        f"[bold]Plataforma:[/bold] {report.platform_info.get('os')} / Python {report.platform_info.get('python')}\n"
        f"[bold]Nota:[/bold] O CodeSteer Atlas é opcional/sugerido e nunca bloqueia prontidão."
    )
    console.print(Panel(header, title="CodeSteer Reforge — Doctor (Diagnóstico de Prontidão)", expand=False))

    _render_doctor_table("Ambiente & Ativos Obrigatórios", report.required_checks)
    _render_doctor_table(f"Instalações Multi-IDE ({scope})", report.ide_checks)
    _render_doctor_table("Ferramentas Complementares (Sugeridas / Opcionais)", report.optional_checks)
    if report.session_checks:
        _render_doctor_table("Sessão do Repositório Alvo", report.session_checks)

    if report.remediation_commands:
        console.print("\n[bold]Ações recomendadas:[/bold]")
        for cmd in report.remediation_commands:
            console.print(f"  [cyan]{cmd}[/cyan]")

    raise typer.Exit(code=0 if report.healthy else 1)


@app.command("inspect")
def inspect_cmd(
    target: Annotated[
        Path,
        typer.Argument(
            help="Diretório do repositório legado, .reforge/ ou dossiê standalone.",
        ),
    ] = Path("."),
    module: Annotated[
        str | None,
        typer.Option(
            "--module",
            "-m",
            help="Slug do módulo em projetos grandes (.reforge/modules/<slug>/).",
        ),
    ] = None,
    view: Annotated[
        str,
        typer.Option(
            "--view",
            help=f"Visão projetada: {', '.join(VALID_INSPECT_VIEWS)} (padrão: summary).",
        ),
    ] = "summary",
    offset: Annotated[
        int,
        typer.Option("--offset", min=0, help="Deslocamento inicial da página (padrão: 0)."),
    ] = 0,
    limit: Annotated[
        int,
        typer.Option("--limit", min=1, help="Quantidade máxima de itens por página (padrão: 20)."),
    ] = 20,
    budget_bytes: Annotated[
        int,
        typer.Option(
            "--budget-bytes",
            min=512,
            help=f"Orçamento máximo de entrega inline em bytes UTF-8 (padrão: {DEFAULT_DELIVERY_BUDGET_BYTES}).",
        ),
    ] = DEFAULT_DELIVERY_BUDGET_BYTES,
    confidence: Annotated[
        str | None,
        typer.Option("--confidence", help="Filtra regras por confiança (CONFIRMED, INFERRED ou GAP)."),
    ] = None,
    domain: Annotated[
        str | None,
        typer.Option("--domain", help="Filtra regras por domínio de negócio."),
    ] = None,
    as_json: Annotated[
        bool,
        typer.Option("--json", help="Emite a visão paginada em JSON com metadados de delivery budget."),
    ] = False,
) -> None:
    """Projeta resumos e páginas controladas por orçamento de contexto sobre artefatos .reforge/."""
    reforge_dir = _resolve_cli_reforge_dir(target, module)
    try:
        payload = inspect_reforge_view(
            reforge_dir,
            view=view,
            offset=offset,
            limit=limit,
            budget_bytes=budget_bytes,
            confidence=confidence,
            domain=domain,
        )
    except (FileNotFoundError, ValueError) as exc:
        if as_json:
            _emit_json({"error": str(exc)})
        else:
            err_console.print(f"[bold red]Erro ao inspecionar artefatos:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc

    if as_json:
        _emit_json(payload)
        return

    if view == "summary":
        counts = payload["counts"]
        conf = counts["confidence"]
        body = (
            f"[bold]Projeto:[/bold] {payload['project']}\n"
            f"[bold]Diretório:[/bold] {payload['reforge_dir']}\n"
            f"[bold]Regras:[/bold] {counts['rules_total']} "
            f"(CONFIRMED={conf['CONFIRMED']}, INFERRED={conf['INFERRED']}, GAP={conf['GAP']})\n"
            f"[bold]Unknowns ativos (lifecycle):[/bold] {counts['active_unknown_lifecycle']}\n"
            f"[bold]Decisões:[/bold] {counts['decisions_total']} | "
            f"[bold]Workspaces:[/bold] {counts['workspaces_total']} | "
            f"[bold]Paridade:[/bold] {counts['parity_entries_total']}\n"
            f"[bold]Telas legadas:[/bold] {counts['legacy_screens_total']} | "
            f"[bold]Binários GAP:[/bold] {counts['unreadable_binaries_total']}\n"
            f"[bold]Evidências autenticadas:[/bold] {counts['evidence_records_total']}"
        )
        console.print(Panel(body, title="CodeSteer Reforge — Resumo Compacto (inspect)", expand=False))
        if payload.get("binary_gap_hint"):
            console.print(f"[yellow]Dica:[/yellow] {payload['binary_gap_hint']}")
        return

    items = payload.get("items") or []
    delivery = payload.get("delivery") or {}
    table = Table(
        title=(
            f"Inspect [{view}] — {delivery.get('returned_items', len(items))}/"
            f"{delivery.get('total_items', len(items))} item(ns) "
            f"(offset={delivery.get('offset', 0)}, bytes={delivery.get('returned_bytes', 0)}/"
            f"{delivery.get('budget_bytes', budget_bytes)})"
        )
    )
    table.add_column("ID / Chave", style="bold cyan")
    table.add_column("Resumo")
    table.add_column("Detalhes", style="dim")

    for item in items:
        key = str(
            item.get("id")
            or item.get("rule_id")
            or item.get("screen_id")
            or item.get("evidence_id")
            or "-"
        )
        title = str(
            item.get("title")
            or item.get("summary")
            or item.get("oracle_type")
            or item.get("source_path")
            or "-"
        )
        detail = str(
            item.get("confidence")
            or item.get("authority")
            or item.get("verdict")
            or item.get("source_path")
            or "-"
        )
        table.add_row(key, title, detail)

    console.print(table)
    if delivery.get("has_more"):
        console.print(
            f"[dim]Próxima página: codesteer-reforge inspect {target} --view {view} "
            f"--offset {delivery['next_offset']} --limit {limit}[/dim]"
        )


evidence_app = typer.Typer(
    help="Gerencia e verifica evidências autenticadas locais ou externas em discovery/evidence-bundle.yaml.",
    no_args_is_help=True,
)
app.add_typer(evidence_app, name="evidence")


@evidence_app.command("import")
def evidence_import_cmd(
    input_file: Annotated[
        Path,
        typer.Argument(
            help="Arquivo local (código, DDL, screenshot) ou JSON estruturado de evidência externa.",
        ),
    ],
    repo: Annotated[
        Path,
        typer.Option(
            "--repo",
            "-r",
            help="Repositório legado ou diretório Reforge destino (grava apenas em discovery/evidence-bundle.yaml).",
        ),
    ] = Path("."),
    module: Annotated[
        str | None,
        typer.Option(
            "--module",
            "-m",
            help="Slug do módulo em projetos grandes (.reforge/modules/<slug>/).",
        ),
    ] = None,
    provider: Annotated[
        str,
        typer.Option(
            "--provider",
            help="Provedor da evidência: auto, local, external_inspector ou codesteer_atlas (padrão: auto).",
        ),
    ] = "auto",
    source_kind: Annotated[
        str | None,
        typer.Option(
            "--source-kind",
            help=f"Tipo de fonte ({', '.join(VALID_SOURCE_KINDS)}).",
        ),
    ] = None,
    authority: Annotated[
        str | None,
        typer.Option(
            "--authority",
            help=f"Autoridade epistêmica ({', '.join(VALID_AUTHORITIES)}).",
        ),
    ] = None,
    location: Annotated[
        str | None,
        typer.Option("--location", help="Localização técnica (ex.: bin/legacy.dll:0x1040 ou arquivo:linha)."),
    ] = None,
    summary: Annotated[
        str | None,
        typer.Option("--summary", help="Resumo objetivo dos fatos constatados."),
    ] = None,
    rule_id: Annotated[
        list[str] | None,
        typer.Option("--rule-id", help="Regra(s) BR-NNN/SH-NNN associadas (pode repetir a flag)."),
    ] = None,
    limitation: Annotated[
        list[str] | None,
        typer.Option("--limitation", help="Limitação explícita da evidência (pode repetir a flag)."),
    ] = None,
    as_json: Annotated[
        bool,
        typer.Option("--json", help="Emite o registro autenticado em JSON."),
    ] = False,
) -> None:
    """Importa evidência local ou JSON estruturado externo autenticando por SHA-256 e evidence_id determinístico."""
    reforge_dir = _resolve_cli_reforge_dir(repo, module)
    try:
        result = import_evidence_to_bundle(
            reforge_dir,
            input_file,
            provider=provider,
            source_kind=source_kind,
            authority=authority,
            location=location,
            summary=summary,
            rule_ids=rule_id,
            limitations=limitation,
        )
    except (FileNotFoundError, ValueError) as exc:
        if as_json:
            _emit_json({"imported": False, "error": str(exc)})
        else:
            err_console.print(f"[bold red]Erro ao importar evidência:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc

    if as_json:
        _emit_json(result)
        return

    rec = result["record"]
    body = (
        f"[bold]Status:[/bold] [green]{result['status']}[/green]\n"
        f"[bold]Evidence ID:[/bold] [cyan]{rec['evidence_id']}[/cyan]\n"
        f"[bold]Provedor / Fonte:[/bold] {rec['provider']} ({rec['source_kind']})\n"
        f"[bold]Autoridade:[/bold] {rec['authority']}\n"
        f"[bold]Localização:[/bold] {rec['location']}\n"
        f"[bold]Digest SHA-256:[/bold] {rec['artifact_digest']}\n"
        f"[bold]Bundle:[/bold] {result['bundle_path']} ({result['records_total']} registro(s))"
    )
    if rec.get("upstream_evidence_id"):
        body += f"\n[bold]Upstream ID:[/bold] {rec['upstream_evidence_id']}"
    console.print(Panel(body, title="Evidência Autenticada Registrada", expand=False))


@evidence_app.command("verify")
def evidence_verify_cmd(
    target: Annotated[
        Path,
        typer.Argument(
            help="Repositório legado ou diretório Reforge contendo discovery/evidence-bundle.yaml.",
        ),
    ] = Path("."),
    module: Annotated[
        str | None,
        typer.Option(
            "--module",
            "-m",
            help="Slug do módulo em projetos grandes (.reforge/modules/<slug>/).",
        ),
    ] = None,
    as_json: Annotated[
        bool,
        typer.Option("--json", help="Emite o resultado da auditoria em JSON."),
    ] = False,
) -> None:
    """Verifica schema e autenticidade criptográfica dos registros em discovery/evidence-bundle.yaml."""
    reforge_dir = _resolve_cli_reforge_dir(target, module)
    report = verify_evidence_bundle(reforge_dir)

    if as_json:
        _emit_json(report)
        raise typer.Exit(code=0 if report["valid"] else 1)

    if not report["exists"]:
        console.print(f"[dim]Nenhum evidence-bundle.yaml encontrado em {report['bundle_path']}.[/dim]")
        raise typer.Exit(code=0)

    if report["valid"]:
        console.print(
            f"[bold green]PASS:[/bold green] {report['records_count']} registro(s) autenticado(s) "
            f"em {report['bundle_path']}."
        )
        raise typer.Exit(code=0)

    err_console.print(
        f"[bold red]FAIL:[/bold red] {len(report['issues'])} falha(s) de integridade em {report['bundle_path']}:"
    )
    for issue in report["issues"]:
        err_console.print(f"  - [{issue.get('code')}] {issue.get('message')}")
    raise typer.Exit(code=1)


@app.command("prototype-check")
def prototype_check_cmd(
    target: Annotated[
        Path,
        typer.Argument(
            help="Diretório do projeto, pasta .reforge ou caminho direto para prototype/index.html.",
        ),
    ] = Path("."),
    module: Annotated[
        str | None,
        typer.Option(
            "--module",
            "-m",
            help="Slug do módulo em projetos grandes (.reforge/modules/<slug>/).",
        ),
    ] = None,
    strict: Annotated[
        bool,
        typer.Option(
            "--strict",
            help="Promove alertas (warnings) de higiene visual para erros bloqueantes.",
        ),
    ] = False,
    with_impeccable: Annotated[
        bool,
        typer.Option(
            "--with-impeccable",
            help="Adiciona auditoria read-only do pbakaus/impeccable quando instalado (opcional).",
        ),
    ] = False,
    allow_npx: Annotated[
        bool,
        typer.Option(
            "--allow-npx",
            help="Permite fallback via `npx --no-install impeccable` quando --with-impeccable estiver ativo.",
        ),
    ] = False,
    as_json: Annotated[
        bool,
        typer.Option("--json", help="Emite o resultado determinístico em JSON."),
    ] = False,
) -> None:
    """Audita deterministicamente o protótipo clicável (.reforge/prototype/index.html)."""
    resolved_target = target.expanduser().resolve()
    check_input = (
        resolved_target
        if resolved_target.is_file()
        else _resolve_cli_reforge_dir(target, module)
    )
    report = check_prototype(
        check_input,
        strict=strict,
        with_impeccable=with_impeccable,
        allow_npx=allow_npx,
    )

    if as_json:
        _emit_json(report.to_dict())
        raise typer.Exit(code=0 if report.passed else 2)

    status_badge = "[bold green]PASS[/bold green]" if report.passed else "[bold red]FAIL[/bold red]"
    metrics = report.metrics
    body = (
        f"[bold]Status:[/bold] {status_badge}\n"
        f"[bold]Protótipo:[/bold] {report.prototype_path}\n"
        f"[bold]Modo de Superfície:[/bold] {report.surface_mode}\n"
        f"[bold]Erros:[/bold] {len(report.errors)} | [bold]Alertas:[/bold] {len(report.warnings)}\n"
        f"[bold]Recursos Externos (CDN):[/bold] {metrics.get('external_resources_count', 0)} | "
        f"[bold]Tokens :root:[/bold] {metrics.get('root_tokens_count', 0)} | "
        f"[bold]DESIGN.md:[/bold] {'presente' if metrics.get('design_system_doc_present') else 'ausente'}"
    )
    console.print(Panel(body, title="Auditoria Determinística do Protótipo", expand=False))

    if report.errors:
        err_console.print("[bold red]Erros Bloqueantes:[/bold red]")
        for issue in report.errors:
            err_console.print(f"  - [{issue.code}] ({issue.source}) {issue.message}")

    if report.warnings:
        console.print("[bold yellow]Alertas (Warnings):[/bold yellow]")
        for issue in report.warnings:
            console.print(f"  - [{issue.code}] ({issue.source}) {issue.message}")

    raise typer.Exit(code=0 if report.passed else 2)


@app.command("scaffold-prototype")
def scaffold_prototype_cmd(
    repo: Annotated[
        Path,
        typer.Option(
            "--repo",
            "-r",
            help="Caminho do repositório legado ou diretório .reforge/.",
        ),
    ] = Path("."),
    module: Annotated[
        str | None,
        typer.Option(
            "--module",
            "-m",
            help="Slug do módulo em projetos grandes (.reforge/modules/<slug>/).",
        ),
    ] = None,
    overwrite: Annotated[
        bool,
        typer.Option(
            "--overwrite",
            help="Sobrescreve arquivos existentes em .reforge/prototype/.",
        ),
    ] = False,
    as_json: Annotated[
        bool,
        typer.Option("--json", help="Emite o resultado do scaffolding em formato JSON."),
    ] = False,
) -> None:
    """Gera a base multi-view moderna do protótipo em .reforge/prototype/ a partir do UI Foundation Kit."""
    reforge_dir = _resolve_cli_reforge_dir(repo, module)
    try:
        result = scaffold_prototype(reforge_dir, overwrite=overwrite)
    except (FileNotFoundError, FileExistsError, ValueError) as exc:
        if as_json:
            _emit_json({"scaffolded": False, "error": str(exc)})
        else:
            err_console.print(f"[bold red]Erro ao gerar scaffold do protótipo:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc

    if as_json:
        _emit_json(result)
        return

    written = result.get("written_files") or []
    console.print(
        Panel(
            f"[bold]Diretório:[/bold] {result.get('prototype_dir')}\n"
            f"[bold]Perfil UX:[/bold] {result.get('ux_profile', 'modern-saas')} | "
            f"[bold]Shell:[/bold] {result.get('navigation_shell', 'sidebar')}\n"
            f"[bold]Arquivos gravados:[/bold] {len(written)}",
            title="UI Foundation Kit — Scaffold Multi-View Gerado",
            expand=False,
        )
    )


@app.command("preview")
def preview_cmd(
    repo: Annotated[
        Path,
        typer.Option(
            "--repo",
            "-r",
            help="Caminho do repositório legado ou diretório .reforge/.",
        ),
    ] = Path("."),
    module: Annotated[
        str | None,
        typer.Option(
            "--module",
            "-m",
            help="Slug do módulo em projetos grandes (.reforge/modules/<slug>/).",
        ),
    ] = None,
    port: Annotated[
        int,
        typer.Option(
            "--port",
            "-p",
            min=0,
            max=65535,
            help="Porta local em 127.0.0.1 (0 escolhe automaticamente uma porta livre).",
        ),
    ] = 8765,
) -> None:
    """Serve localmente o protótipo .reforge/prototype/ em 127.0.0.1 (Python puro, offline)."""
    reforge_dir = _resolve_cli_reforge_dir(repo, module)
    prototype_dir = reforge_dir / "prototype"
    try:
        server, url = create_preview_server(prototype_dir, port=port)
    except (FileNotFoundError, OSError, ValueError) as exc:
        err_console.print(f"[bold red]Erro ao iniciar preview local:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc

    console.print(
        Panel(
            f"[bold]URL Local (somente loopback):[/bold] [cyan]{url}[/cyan]\n"
            f"[bold]Diretório servido:[/bold] {prototype_dir}\n"
            "[dim]Pressione Ctrl+C para encerrar.[/dim]",
            title="CodeSteer Reforge — Preview do Protótipo",
            expand=False,
        )
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


@app.command("record-judgement")
def record_judgement_cmd(
    judge: Annotated[
        str,
        typer.Option(
            "--judge",
            "-j",
            help="Nome do juiz read-only: chesterton-sentinel ou ux-quality-judge.",
        ),
    ],
    repo: Annotated[
        Path,
        typer.Option(
            "--repo",
            "-r",
            help="Caminho do repositório legado ou diretório .reforge/.",
        ),
    ] = Path("."),
    module: Annotated[
        str | None,
        typer.Option(
            "--module",
            "-m",
            help="Slug do módulo em projetos grandes (.reforge/modules/<slug>/).",
        ),
    ] = None,
    content: Annotated[
        str | None,
        typer.Option(
            "--content",
            "-c",
            help="Texto Markdown do parecer retornado pelo juiz read-only.",
        ),
    ] = None,
    input_file: Annotated[
        Path | None,
        typer.Option(
            "--file",
            "-f",
            help="Arquivo Markdown contendo o parecer do juiz (alternativa a --content ou stdin).",
        ),
    ] = None,
    actor: Annotated[
        str,
        typer.Option("--actor", help="Ator que registra o parecer (padrão: reforge-orchestrator)."),
    ] = "reforge-orchestrator",
    as_json: Annotated[
        bool,
        typer.Option("--json", help="Emite o resultado do registro em JSON."),
    ] = False,
) -> None:
    """Persiste em .reforge/verification/ o parecer Markdown retornado por um juiz 100% read-only."""
    reforge_dir = _resolve_cli_reforge_dir(repo, module)

    raw_content: str
    if input_file is not None:
        try:
            raw_content = input_file.expanduser().resolve().read_text(encoding="utf-8")
        except OSError as exc:
            err_console.print(f"[bold red]Erro ao ler arquivo de parecer:[/bold red] {exc}")
            raise typer.Exit(code=1) from exc
    elif content is not None:
        raw_content = content
    elif not sys.stdin.isatty():
        raw_content = sys.stdin.read()
    else:
        err_console.print(
            "[bold red]Erro:[/bold red] forneça --content, --file ou envie o parecer via stdin."
        )
        raise typer.Exit(code=1)

    try:
        result = record_judgement(
            reforge_dir=reforge_dir,
            judge=judge,
            content=raw_content,
            actor=actor,
        )
    except (FileNotFoundError, ValueError) as exc:
        if as_json:
            _emit_json({"recorded": False, "error": str(exc)})
        else:
            err_console.print(f"[bold red]Erro ao registrar parecer do juiz:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc

    if as_json:
        _emit_json(result)
        return

    verdict = str(result.get("verdict", "UNKNOWN"))
    verdict_badge = (
        "[bold red]BLOCK[/bold red]"
        if verdict == "BLOCK"
        else ("[bold yellow]WARN[/bold yellow]" if verdict == "WARN" else "[bold green]PASS[/bold green]")
    )
    console.print(
        Panel(
            f"[bold]Juiz:[/bold] {result.get('judge')}\n"
            f"[bold]Veredito:[/bold] {verdict_badge}\n"
            f"[bold]Arquivo gravado:[/bold] {result.get('path')}",
            title="Parecer Adversarial Registrado",
            expand=False,
        )
    )


@app.command("extract-data")
def extract_data_cmd(
    repo: Annotated[
        Path,
        typer.Option(
            "--repo",
            "-r",
            help="Caminho do repositório legado a inspecionar em modo read-only.",
        ),
    ] = Path("."),
    module: Annotated[
        str | None,
        typer.Option(
            "--module",
            "-m",
            help="Slug do módulo em projetos grandes (.reforge/modules/<slug>/).",
        ),
    ] = None,
    write: Annotated[
        bool,
        typer.Option(
            "--write",
            help="Grava o catálogo extraído em .reforge/discovery/data-catalog.yaml.",
        ),
    ] = False,
    as_json: Annotated[
        bool,
        typer.Option("--json", help="Emite o catálogo de dados extraído em formato JSON."),
    ] = False,
) -> None:
    """Extrai deterministicamente tabelas, colunas, constraints, views e procedures estáticas do repositório."""
    import yaml

    resolved_repo = repo.expanduser().resolve()
    try:
        catalog = extract_static_data_catalog(
            working_root=resolved_repo,
            project=resolved_repo.name,
        )
    except (FileNotFoundError, ValueError) as exc:
        err_console.print(f"[bold red]Erro na extração estática de dados:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc

    written_path: Path | None = None
    if write:
        reforge_dir = _resolve_cli_reforge_dir(resolved_repo, module)
        target_path = reforge_dir / "discovery" / "data-catalog.yaml"
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_text(
            yaml.safe_dump(catalog, sort_keys=False, allow_unicode=True),
            encoding="utf-8",
            newline="\n",
        )
        written_path = target_path

    if as_json:
        payload: dict[str, Any] = dict(catalog)
        if written_path is not None:
            payload["written_path"] = str(written_path)
        _emit_json(payload)
        return

    body = (
        f"[bold]Projeto:[/bold] {catalog.get('project')}\n"
        f"[bold]Tabelas:[/bold] {len(catalog.get('tables') or [])} | "
        f"[bold]Views:[/bold] {len(catalog.get('views') or [])} | "
        f"[bold]Programmables:[/bold] {len(catalog.get('programmables') or [])} | "
        f"[bold]Queries embutidas:[/bold] {len(catalog.get('embedded_queries') or [])}"
    )
    if written_path is not None:
        body += f"\n[bold]Gravado em:[/bold] {written_path}"
    console.print(Panel(body, title="Extração Determinística de Dados As-Is", expand=False))


if __name__ == "__main__":
    app()
