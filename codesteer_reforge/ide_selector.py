"""Seletor interativo multiplataforma (Linux, Windows e macOS) de IDEs para `codesteer-reforge install`."""

from __future__ import annotations

import io
import os
import re
import sys
from collections.abc import Callable
from typing import TextIO

import typer
from rich.console import Console
from rich.live import Live
from rich.panel import Panel
from rich.text import Text

from codesteer_reforge.installer import (
    GLOBAL_IDE_AGENT_DIRS,
    GLOBAL_IDE_SKILL_DIRS,
    PROJECT_IDE_AGENT_DIRS,
    PROJECT_IDE_SKILL_DIRS,
    SUPPORTED_IDES,
    VALID_SCOPES,
)

# Nomes amigáveis exibidos no menu interativo para cada IDE/harness suportado.
IDE_DISPLAY_NAMES: dict[str, str] = {
    "cursor": "Cursor",
    "claude": "Claude Code",
    "antigravity": "Antigravity",
    "copilot": "GitHub Copilot",
    "kiro": "Kiro",
    "codex": "Codex",
}

ALL_OPTION_TOKENS: frozenset[str] = frozenset({"all", "todas", "todos", "*"})


class SelectionCancelledError(Exception):
    """Exceção levantada quando o usuário cancela a seleção interativa de IDEs."""


def format_ide_destinations(ide: str, scope: str) -> str:
    """Formata o resumo dos diretórios de destino (skills e agents) para exibição no menu."""
    normalized_scope = scope.strip().lower()
    if normalized_scope == "global":
        skills_rel = f"~/{GLOBAL_IDE_SKILL_DIRS[ide].as_posix()}/"
        agents_base = f"~/{GLOBAL_IDE_AGENT_DIRS[ide].as_posix()}/"
    else:
        skills_rel = f"{PROJECT_IDE_SKILL_DIRS[ide].as_posix()}/"
        agents_base = f"{PROJECT_IDE_AGENT_DIRS[ide].as_posix()}/"

    agents_rel = f"{agents_base}*.toml" if ide == "codex" else agents_base
    return f"{skills_rel}, {agents_rel}"


def parse_ide_choice_input(raw_input: str) -> list[str]:
    """Interpreta uma entrada textual de seleção por números, nomes ou 'all'."""
    cleaned = raw_input.strip()
    if not cleaned:
        raise ValueError(
            "Nenhuma opção informada. Informe um ou mais números (ex.: 1 ou 1,3), nomes ou 'all'."
        )

    all_option_number = len(SUPPORTED_IDES) + 1
    tokens = [token.strip().lower() for token in re.split(r"[\s,;]+", cleaned) if token.strip()]
    if not tokens:
        raise ValueError(
            "Nenhuma opção informada. Informe um ou mais números (ex.: 1 ou 1,3), nomes ou 'all'."
        )

    selected: list[str] = []
    for token in tokens:
        if token in ALL_OPTION_TOKENS or token == str(all_option_number):
            return list(SUPPORTED_IDES)

        if token.isdigit():
            idx = int(token)
            if 1 <= idx <= len(SUPPORTED_IDES):
                ide_name = SUPPORTED_IDES[idx - 1]
                if ide_name not in selected:
                    selected.append(ide_name)
                continue
            raise ValueError(
                f"Opção numérica inválida '{token}'. Use números de 1 a {all_option_number} ou 'all'."
            )

        if token in SUPPORTED_IDES:
            if token not in selected:
                selected.append(token)
            continue

        raise ValueError(
            f"Opção inválida '{token}'. Escolha números de 1 a {all_option_number}, "
            f"nomes válidos ({', '.join(SUPPORTED_IDES)}) ou 'all'."
        )

    return selected


def _build_selector_title(scope: str, *, uninstall: bool, dry_run: bool) -> str:
    """Constrói o título do painel interativo conforme o modo de operação."""
    action_label = "desinstalação" if uninstall else "instalação"
    suffix = f"escopo: {scope}, dry-run" if dry_run else f"escopo: {scope}"
    return f"Selecione a(s) IDE(s) para {action_label} ({suffix})"


def render_selector_panel(
    *,
    cursor_index: int,
    selected_ides: set[str],
    scope: str,
    uninstall: bool = False,
    dry_run: bool = False,
) -> Panel:
    """Renderiza o painel interativo Rich com navegação por setas e seleção múltipla."""
    all_selected = len(selected_ides) == len(SUPPORTED_IDES)
    lines: list[Text] = []

    for idx, ide_name in enumerate(SUPPORTED_IDES):
        is_focused = idx == cursor_index
        is_checked = ide_name in selected_ides
        pointer = "❯ " if is_focused else "  "
        checkbox = "[x]" if is_checked else "[ ]"
        display_name = IDE_DISPLAY_NAMES.get(ide_name, ide_name)
        destinations = format_ide_destinations(ide_name, scope)

        line = Text()
        line.append(pointer, style="bold cyan" if is_focused else "")
        line.append(f"{checkbox} ", style="bold green" if is_checked else "dim")
        line.append(f"{idx + 1}. ", style="bold cyan" if is_focused else "cyan")
        line.append(
            f"{display_name:<16}",
            style="bold white" if is_focused else ("green" if is_checked else ""),
        )
        line.append(f" ({destinations})", style="dim")
        lines.append(line)

    all_idx = len(SUPPORTED_IDES)
    all_focused = cursor_index == all_idx
    all_line = Text()
    all_line.append("❯ " if all_focused else "  ", style="bold cyan" if all_focused else "")
    all_line.append("[x] " if all_selected else "[ ] ", style="bold green" if all_selected else "dim")
    all_line.append(f"{all_idx + 1}. ", style="bold cyan" if all_focused else "cyan")
    all_line.append(
        f"{'Todas as IDEs':<16}",
        style="bold white" if all_focused else ("green" if all_selected else ""),
    )
    all_line.append(f" (todas as {len(SUPPORTED_IDES)} IDEs suportadas)", style="dim")
    lines.append(all_line)

    lines.append(Text(""))
    if selected_ides:
        ordered = [
            IDE_DISPLAY_NAMES.get(ide_name, ide_name)
            for ide_name in SUPPORTED_IDES
            if ide_name in selected_ides
        ]
        summary = Text()
        summary.append("Marcadas: ", style="bold")
        summary.append(", ".join(ordered), style="green")
        lines.append(summary)
    else:
        focused_label = (
            "Todas as IDEs"
            if cursor_index == all_idx
            else IDE_DISPLAY_NAMES.get(SUPPORTED_IDES[cursor_index], SUPPORTED_IDES[cursor_index])
        )
        summary = Text()
        summary.append("Enter confirma ", style="dim")
        summary.append(focused_label, style="bold cyan")
        summary.append(" (ou use Espaço para marcar múltiplas IDEs)", style="dim")
        lines.append(summary)

    controls = Text(
        "↑/↓ navegar • Espaço marcar/desmarcar • A marcar todas • Enter confirmar • Esc/Q cancelar",
        style="dim",
    )
    lines.append(controls)

    body = Text("\n").join(lines)
    return Panel(
        body,
        title=_build_selector_title(scope, uninstall=uninstall, dry_run=dry_run),
        border_style="cyan",
        expand=False,
    )


def _supports_tui(
    console: Console,
    stdin_stream: TextIO | None = None,
    stdout_stream: TextIO | None = None,
) -> bool:
    """Detecta se o terminal atual suporta interação em modo raw com setas e Rich Live."""
    if os.environ.get("TERM", "").strip().lower() == "dumb":
        return False

    in_stream = stdin_stream if stdin_stream is not None else sys.stdin
    out_stream = stdout_stream if stdout_stream is not None else sys.stdout
    try:
        if not (in_stream.isatty() and out_stream.isatty()):
            return False
        if not console.is_terminal:
            return False
        if os.name != "nt":
            # Verifica se o descritor POSIX suporta termios.
            in_stream.fileno()
    except (AttributeError, io.UnsupportedOperation, OSError, ValueError):
        return False

    return True


def _normalize_keypress(raw: str) -> str:
    """Normaliza teclas e sequências de setas retornadas por `typer.getchar` (Linux, macOS e Windows)."""
    if not raw:
        return "cancel"
    if raw in {"\x1b[A", "\x1bOA", "\xe0H", "\x00H", "k", "K"}:
        return "up"
    if raw in {"\x1b[B", "\x1bOB", "\xe0P", "\x00P", "j", "J"}:
        return "down"
    if raw in {"\r", "\n"}:
        return "enter"
    if raw == " ":
        return "space"
    if raw in {"\x1b", "\x03", "\x04", "q", "Q"}:
        return "cancel"
    if raw in {"a", "A"}:
        return "all"
    if len(raw) == 1 and raw.isdigit():
        return f"digit:{raw}"
    return "other"


def _read_tui_key() -> str:
    """Lê uma tecla sem eco de forma portável em Linux, macOS e Windows via `typer.getchar`."""
    try:
        raw = typer.getchar(echo=False)
    except (EOFError, KeyboardInterrupt):
        return "cancel"
    return _normalize_keypress(raw)


def run_tui_ide_selector(
    *,
    scope: str = "project",
    uninstall: bool = False,
    dry_run: bool = False,
    console: Console | None = None,
    key_reader: Callable[[], str] | None = None,
) -> list[str]:
    """Executa o menu interativo com setas e checkboxes e retorna as IDEs escolhidas."""
    active_console = console or Console()
    total_options = len(SUPPORTED_IDES) + 1  # IDEs individuais + opção "Todas as IDEs"
    cursor_index = 0
    selected: set[str] = set()

    def _apply_key(key: str) -> list[str] | None:
        nonlocal cursor_index
        if key == "up":
            cursor_index = (cursor_index - 1) % total_options
            return None
        if key == "down":
            cursor_index = (cursor_index + 1) % total_options
            return None
        if key == "all":
            if len(selected) == len(SUPPORTED_IDES):
                selected.clear()
            else:
                selected.update(SUPPORTED_IDES)
            return None
        if key == "space":
            if cursor_index == len(SUPPORTED_IDES):
                if len(selected) == len(SUPPORTED_IDES):
                    selected.clear()
                else:
                    selected.update(SUPPORTED_IDES)
            else:
                ide_name = SUPPORTED_IDES[cursor_index]
                if ide_name in selected:
                    selected.remove(ide_name)
                else:
                    selected.add(ide_name)
            return None
        if key.startswith("digit:"):
            digit = int(key.split(":", 1)[1])
            if 1 <= digit <= len(SUPPORTED_IDES):
                cursor_index = digit - 1
                ide_name = SUPPORTED_IDES[cursor_index]
                if ide_name in selected:
                    selected.remove(ide_name)
                else:
                    selected.add(ide_name)
            elif digit in {0, len(SUPPORTED_IDES) + 1}:
                cursor_index = len(SUPPORTED_IDES)
                if len(selected) == len(SUPPORTED_IDES):
                    selected.clear()
                else:
                    selected.update(SUPPORTED_IDES)
            return None
        if key == "enter":
            if selected:
                return [ide_name for ide_name in SUPPORTED_IDES if ide_name in selected]
            if cursor_index == len(SUPPORTED_IDES):
                return list(SUPPORTED_IDES)
            return [SUPPORTED_IDES[cursor_index]]
        if key == "cancel":
            raise SelectionCancelledError("Seleção de IDE cancelada pelo usuário.")
        return None

    if key_reader is not None:
        while True:
            result = _apply_key(key_reader())
            if result is not None:
                return result

    try:
        with Live(
            render_selector_panel(
                cursor_index=cursor_index,
                selected_ides=selected,
                scope=scope,
                uninstall=uninstall,
                dry_run=dry_run,
            ),
            console=active_console,
            refresh_per_second=12,
            transient=True,
        ) as live:
            while True:
                result = _apply_key(_read_tui_key())
                if result is not None:
                    return result
                live.update(
                    render_selector_panel(
                        cursor_index=cursor_index,
                        selected_ides=selected,
                        scope=scope,
                        uninstall=uninstall,
                        dry_run=dry_run,
                    )
                )
    except KeyboardInterrupt as exc:
        raise SelectionCancelledError("Seleção de IDE cancelada pelo usuário.") from exc


def render_numbered_options_panel(
    *,
    scope: str,
    uninstall: bool = False,
    dry_run: bool = False,
) -> Panel:
    """Renderiza lista numerada de IDEs para fallback em terminais sem modo raw."""
    lines: list[Text] = []
    for idx, ide_name in enumerate(SUPPORTED_IDES, start=1):
        display_name = IDE_DISPLAY_NAMES.get(ide_name, ide_name)
        destinations = format_ide_destinations(ide_name, scope)
        line = Text()
        line.append(f"  {idx}. ", style="bold cyan")
        line.append(f"{display_name:<16}", style="bold")
        line.append(f"[{ide_name}]", style="dim")
        line.append(f"  ({destinations})", style="dim")
        lines.append(line)

    all_idx = len(SUPPORTED_IDES) + 1
    all_line = Text()
    all_line.append(f"  {all_idx}. ", style="bold cyan")
    all_line.append(f"{'Todas as IDEs':<16}", style="bold")
    all_line.append("[all]", style="dim")
    all_line.append(f"  (todas as {len(SUPPORTED_IDES)} IDEs suportadas)", style="dim")
    lines.append(all_line)

    return Panel(
        Text("\n").join(lines),
        title=_build_selector_title(scope, uninstall=uninstall, dry_run=dry_run),
        border_style="cyan",
        expand=False,
    )


def run_prompt_ide_selector(
    *,
    scope: str = "project",
    uninstall: bool = False,
    dry_run: bool = False,
    console: Console | None = None,
    prompt_fn: Callable[[str], str] | None = None,
) -> list[str]:
    """Executa a seleção numerada via prompt de texto (fallback universal e testável)."""
    active_console = console or Console()
    active_console.print(
        render_numbered_options_panel(scope=scope, uninstall=uninstall, dry_run=dry_run)
    )

    prompt_text = (
        f"Escolha a(s) IDE(s) por número (1-{len(SUPPORTED_IDES) + 1}) ou nome "
        "(separados por vírgula, ex.: 1,3 ou all)"
    )

    def _default_prompt(message: str) -> str:
        return str(typer.prompt(message, show_default=False))

    reader = prompt_fn or _default_prompt
    while True:
        try:
            raw_choice = reader(prompt_text)
        except (typer.Abort, EOFError, KeyboardInterrupt) as exc:
            raise SelectionCancelledError("Seleção de IDE cancelada pelo usuário.") from exc

        try:
            return parse_ide_choice_input(raw_choice)
        except ValueError as exc:
            active_console.print(f"[bold red]Entrada inválida:[/bold red] {exc}")


def select_ides_interactively(
    scope: str = "project",
    *,
    uninstall: bool = False,
    dry_run: bool = False,
    console: Console | None = None,
) -> list[str]:
    """Abre a lista interativa de IDEs (TUI com setas em TTY ou prompt numerado em fallback)."""
    normalized_scope = scope.strip().lower()
    if normalized_scope not in VALID_SCOPES:
        raise ValueError(
            f"Escopo inválido '{scope}'. Use um de: {', '.join(VALID_SCOPES)}."
        )

    active_console = console or Console()
    if _supports_tui(active_console):
        try:
            return run_tui_ide_selector(
                scope=normalized_scope,
                uninstall=uninstall,
                dry_run=dry_run,
                console=active_console,
            )
        except OSError:
            # Se o terminal negar configuração raw, cai automaticamente no prompt numerado.
            return run_prompt_ide_selector(
                scope=normalized_scope,
                uninstall=uninstall,
                dry_run=dry_run,
                console=active_console,
            )

    return run_prompt_ide_selector(
        scope=normalized_scope,
        uninstall=uninstall,
        dry_run=dry_run,
        console=active_console,
    )
