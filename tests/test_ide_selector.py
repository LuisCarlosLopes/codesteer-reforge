"""Testes do seletor interativo multiplataforma de IDEs e sua integração com `codesteer-reforge install`."""

from __future__ import annotations

from pathlib import Path

import pytest
from rich.console import Console
from typer.testing import CliRunner

from codesteer_reforge.cli import app
from codesteer_reforge.ide_selector import (
    SelectionCancelledError,
    format_ide_destinations,
    parse_ide_choice_input,
    render_numbered_options_panel,
    render_selector_panel,
    run_prompt_ide_selector,
    run_tui_ide_selector,
)
from codesteer_reforge.installer import SUPPORTED_IDES

runner = CliRunner()


def test_parse_ide_choice_input_supports_numbers_names_and_all() -> None:
    """Valida parsing de números, nomes, combinações, deduplicação e atalhos para 'all'."""
    assert parse_ide_choice_input("1") == ["cursor"]
    assert parse_ide_choice_input("3") == ["antigravity"]
    assert parse_ide_choice_input("1, 6") == ["cursor", "codex"]
    assert parse_ide_choice_input("2 4") == ["claude", "copilot"]
    assert parse_ide_choice_input("1, cursor, codex, 6") == ["cursor", "codex"]
    assert parse_ide_choice_input("7") == list(SUPPORTED_IDES)
    assert parse_ide_choice_input("all") == list(SUPPORTED_IDES)
    assert parse_ide_choice_input("todas") == list(SUPPORTED_IDES)
    assert parse_ide_choice_input("*") == list(SUPPORTED_IDES)


@pytest.mark.parametrize("raw_value", ["", "   ", "0", "8", "vscode", "1,invalida"])
def test_parse_ide_choice_input_rejects_invalid_values(raw_value: str) -> None:
    """Entradas vazias ou fora da lista suportada devem falhar com mensagem clara."""
    with pytest.raises(ValueError):
        parse_ide_choice_input(raw_value)


def test_tui_selector_single_selection_via_arrows_and_enter() -> None:
    """Navegar com setas e pressionar Enter sem marcar checkboxes seleciona a IDE destacada."""
    keys = iter(["down", "down", "enter"])
    selected = run_tui_ide_selector(key_reader=lambda: next(keys))
    assert selected == ["antigravity"]


def test_tui_selector_multi_selection_via_space_and_enter() -> None:
    """Marcar múltiplas IDEs com Espaço e confirmar com Enter retorna todas na ordem canônica."""
    keys = iter(["space", "down", "down", "down", "down", "down", "space", "enter"])
    selected = run_tui_ide_selector(key_reader=lambda: next(keys))
    assert selected == ["cursor", "codex"]


def test_tui_selector_all_option_and_toggle_shortcuts() -> None:
    """Seta para cima no topo alcança 'Todas as IDEs' e atalho 'all' alterna todas as opções."""
    # Wrap-around do topo para "Todas as IDEs" + Enter.
    keys_wrap = iter(["up", "enter"])
    assert run_tui_ide_selector(key_reader=lambda: next(keys_wrap)) == list(SUPPORTED_IDES)

    # Atalho 'all' marca todas; segundo 'all' limpa e Enter confirma a IDE sob o cursor.
    keys_toggle = iter(["all", "all", "digit:6", "enter"])
    assert run_tui_ide_selector(key_reader=lambda: next(keys_toggle)) == ["codex"]


def test_tui_selector_cancel_raises_selection_cancelled() -> None:
    """Pressionar Esc/Q/Ctrl+C no menu interativo deve levantar SelectionCancelledError."""
    keys = iter(["down", "cancel"])
    with pytest.raises(SelectionCancelledError):
        run_tui_ide_selector(key_reader=lambda: next(keys))


def test_prompt_selector_reprompts_on_invalid_input_and_handles_eof() -> None:
    """Fallback numerado reexibe erro para entrada inválida e cancela com EOF."""
    capture_console = Console(record=True, force_terminal=False)
    answers = iter(["99", "2, 6"])
    chosen = run_prompt_ide_selector(
        scope="global",
        console=capture_console,
        prompt_fn=lambda _msg: next(answers),
    )
    assert chosen == ["claude", "codex"]
    rendered = capture_console.export_text()
    assert "Entrada inválida" in rendered
    assert "~/.codex/agents/*.toml" in rendered

    def _raise_eof(_msg: str) -> str:
        raise EOFError

    with pytest.raises(SelectionCancelledError):
        run_prompt_ide_selector(
            scope="project",
            console=Console(record=True, force_terminal=False),
            prompt_fn=_raise_eof,
        )


def test_selector_panels_render_all_ides_and_destinations() -> None:
    """Garante que os painéis TUI e numerado listam todas as 6 IDEs + 'Todas as IDEs'."""
    assert format_ide_destinations("codex", "project") == ".agents/skills/, .codex/agents/*.toml"
    assert format_ide_destinations("codex", "global") == "~/.agents/skills/, ~/.codex/agents/*.toml"

    tui_console = Console(record=True, width=120, force_terminal=False)
    tui_console.print(
        render_selector_panel(
            cursor_index=2,
            selected_ides={"cursor", "codex"},
            scope="project",
            uninstall=False,
            dry_run=True,
        )
    )
    tui_text = tui_console.export_text()
    for expected in ("Cursor", "Claude Code", "Antigravity", "GitHub Copilot", "Kiro", "Codex", "Todas as IDEs"):
        assert expected in tui_text
    assert "dry-run" in tui_text

    num_console = Console(record=True, width=120, force_terminal=False)
    num_console.print(render_numbered_options_panel(scope="global", uninstall=True, dry_run=False))
    num_text = num_console.export_text()
    assert "desinstalação" in num_text
    assert "~/.gemini/antigravity/skills/" in num_text


def test_cli_install_without_ide_opens_interactive_list_and_installs_selected(tmp_path: Path) -> None:
    """`codesteer-reforge install` sem `--ide` abre a lista de IDEs e instala apenas as escolhidas."""
    target_project = tmp_path / "interactive-install"
    target_project.mkdir()

    result = runner.invoke(
        app,
        ["--no-update-check", "install", "--target", str(target_project)],
        input="1,6\n",
    )

    assert result.exit_code == 0, result.output
    assert "Selecione a(s) IDE(s) para instalação" in result.output
    assert "IDEs selecionadas: Cursor, Codex" in result.output
    assert (target_project / ".cursor" / "skills" / "reforge-orchestrator" / "SKILL.md").is_file()
    assert (target_project / ".agents" / "skills" / "reforge-orchestrator" / "SKILL.md").is_file()
    assert (target_project / ".codex" / "agents" / "chesterton-sentinel.toml").is_file()
    # IDEs não escolhidas não devem ser criadas.
    assert not (target_project / ".claude").exists()
    assert not (target_project / ".agent").exists()
    assert not (target_project / ".kiro").exists()


def test_cli_install_without_ide_handles_uninstall_and_cancel(tmp_path: Path) -> None:
    """Suporta seleção interativa em `--uninstall` e cancelamento limpo em EOF."""
    target_project = tmp_path / "interactive-uninstall"
    target_project.mkdir()

    # Instala cursor e claude via --ide (sem abrir prompt).
    setup = runner.invoke(
        app,
        ["--no-update-check", "install", "--ide", "cursor,claude", "--target", str(target_project)],
    )
    assert setup.exit_code == 0, setup.output
    assert "Selecione a(s) IDE(s)" not in setup.output

    # Desinstala apenas cursor (opção 1) via lista interativa.
    uninstall_res = runner.invoke(
        app,
        ["--no-update-check", "install", "--uninstall", "--target", str(target_project)],
        input="1\n",
    )
    assert uninstall_res.exit_code == 0, uninstall_res.output
    assert "desinstalação" in uninstall_res.output
    assert not (target_project / ".cursor" / "skills" / "reforge-orchestrator").exists()
    assert (target_project / ".claude" / "skills" / "reforge-orchestrator" / "SKILL.md").is_file()

    # Sem input (EOF) deve cancelar com código 130 e orientar uso de --ide.
    cancelled = runner.invoke(
        app,
        ["--no-update-check", "install", "--target", str(target_project)],
        input="",
    )
    assert cancelled.exit_code == 130
    assert "Operação cancelada" in cancelled.output
    assert "--ide" in cancelled.output


def test_cli_install_json_without_ide_and_invalid_scope_fail_fast(tmp_path: Path) -> None:
    """`--json` sem `--ide` e `--scope` inválido falham imediatamente sem abrir prompt."""
    json_res = runner.invoke(
        app,
        ["--no-update-check", "install", "--json", "--target", str(tmp_path)],
    )
    assert json_res.exit_code == 1
    assert "--ide" in json_res.output

    scope_res = runner.invoke(
        app,
        ["--no-update-check", "install", "--scope", "invalido", "--target", str(tmp_path)],
    )
    assert scope_res.exit_code == 1
    assert "Escopo inválido" in scope_res.output
    assert "Selecione a(s) IDE(s)" not in scope_res.output
