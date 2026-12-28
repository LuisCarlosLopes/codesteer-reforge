"""Testes de portabilidade multiplataforma (Princípio P8 — Linux, Windows e macOS)."""

from __future__ import annotations

import ast
import io
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from codesteer_reforge.installer import (
    MANAGED_COPY_MANIFEST_FILENAME,
    install_reforge_assets,
)
from codesteer_reforge.paths import validate_module_slug
from codesteer_reforge.slice_exporter import export_handoff_bundle
from scripts import adapter_runner, klm_calc, trace
from scripts._platform import strip_windows_extended_prefix
from tests.conftest import CANONICAL_REFORGE_DIR, EXAMPLE_ORDER_RELEASE_DIR, REPO_ROOT

# Módulos e chamadas exclusivas de POSIX proibidas pelo Princípio P8 (portabilidade Linux/Windows).
_FORBIDDEN_POSIX_MODULES: frozenset[str] = frozenset(
    {"fcntl", "termios", "pty", "pwd", "grp", "resource", "syslog", "posix"}
)
_FORBIDDEN_OS_ATTRS: frozenset[str] = frozenset(
    {"fork", "getuid", "geteuid", "setuid", "setsid", "mkfifo", "chown"}
)
_FORBIDDEN_POSIX_SHELL_PATTERN: re.Pattern[str] = re.compile(
    r"(?:\bxdg-open\b|\bln\s+-s\b)",
)


def test_p8_scripts_and_core_have_no_posix_only_dependencies() -> None:
    """Guarda arquitetural P8: scripts/, codesteer_reforge/ e adapters/ não usam APIs exclusivas de POSIX."""
    protected_dirs = (
        REPO_ROOT / "scripts",
        REPO_ROOT / "codesteer_reforge",
        REPO_ROOT / "adapters",
    )
    inspected = 0
    violations: list[str] = []

    for base_dir in protected_dirs:
        for path in sorted(base_dir.rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            inspected += 1
            rel_path = path.relative_to(REPO_ROOT).as_posix()
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=rel_path)

            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top_module = alias.name.split(".", 1)[0]
                        if top_module in _FORBIDDEN_POSIX_MODULES:
                            violations.append(f"{rel_path}:{node.lineno} -> import {alias.name}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    top_module = node.module.split(".", 1)[0]
                    if top_module in _FORBIDDEN_POSIX_MODULES:
                        violations.append(f"{rel_path}:{node.lineno} -> from {node.module} import ...")
                elif (
                    isinstance(node, ast.Attribute)
                    and isinstance(node.value, ast.Name)
                    and node.value.id == "os"
                    and node.attr in _FORBIDDEN_OS_ATTRS
                ):
                    violations.append(f"{rel_path}:{node.lineno} -> os.{node.attr}")

            for line_no, line in enumerate(source.splitlines(), start=1):
                stripped = line.strip()
                if stripped.startswith("#"):
                    continue
                match = _FORBIDDEN_POSIX_SHELL_PATTERN.search(line)
                if match is not None:
                    violations.append(f"{rel_path}:{line_no} -> '{match.group(0)}' em: {stripped}")

    assert inspected > 0
    assert violations == [], (
        "Violação do Princípio P8 (compatibilidade Linux/Windows): encontradas dependências POSIX-only:\n"
        + "\n".join(violations)
    )


def test_configure_utf8_stdio_upgrades_legacy_cp1252_stream_for_unicode_output(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Garante que scripts com setas/emojis UTF-8 não levantam UnicodeEncodeError em consoles cp1252 do Windows."""
    raw_out = io.BytesIO()
    raw_err = io.BytesIO()
    legacy_stdout = io.TextIOWrapper(raw_out, encoding="cp1252", errors="strict")
    legacy_stderr = io.TextIOWrapper(raw_err, encoding="cp1252", errors="strict")

    monkeypatch.setattr(sys, "stdout", legacy_stdout)
    monkeypatch.setattr(sys, "stderr", legacy_stderr)

    # Sem reconfigure, caracteres como '→' ou '🔴' falhariam em cp1252; klm_calc.main chama configure_utf8_stdio().
    klm_path = EXAMPLE_ORDER_RELEASE_DIR / "reimagine" / "klm-budget.yaml"
    rc = klm_calc.main([str(klm_path), "--markdown"])
    assert rc == 0

    legacy_stdout.flush()
    assert legacy_stdout.encoding.lower().replace("-", "") == "utf8"
    assert legacy_stderr.encoding.lower().replace("-", "") == "utf8"
    decoded = raw_out.getvalue().decode("utf-8")
    assert "6 → 0" in decoded
    assert "Orçamento KLM-GOMS" in decoded


def test_strip_windows_extended_prefix() -> None:
    """Normaliza prefixos estendidos \\\\?\\ e \\\\?\\UNC\\ retornados por os.readlink no Windows."""
    assert strip_windows_extended_prefix(r"\\?\C:\Users\dev\.reforge") == r"C:\Users\dev\.reforge"
    assert (
        strip_windows_extended_prefix(r"\\?\UNC\server\share\repo\.reforge")
        == r"\\server\share\repo\.reforge"
    )
    assert strip_windows_extended_prefix("/home/user/.reforge") == "/home/user/.reforge"


@pytest.mark.parametrize("reserved_slug", ["con", "prn", "aux", "nul", "com1", "com9", "lpt1", "lpt9"])
def test_validate_module_slug_rejects_windows_reserved_device_names(reserved_slug: str) -> None:
    """Bloqueia nomes reservados de dispositivo do Windows para evitar falhas em NTFS/FAT."""
    with pytest.raises(ValueError, match="reservado"):
        validate_module_slug(reserved_slug)


def test_installer_windows_symlink_privilege_denied_falls_back_to_managed_copy_lifecycle(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Simula WinError 1314 (Windows sem privilégio de symlink) e valida ciclo completo de cópia gerenciada."""
    # Cria cópia isolada do diretório canônico para poder simular atualização da fonte canônica.
    canonical_copy = tmp_path / "canonical_reforge"
    shutil.copytree(CANONICAL_REFORGE_DIR, canonical_copy)
    target_project = tmp_path / "windows-project"
    target_project.mkdir()

    def _deny_symlink(*_args: object, **_kwargs: object) -> None:
        err = OSError("A required privilege is not held by the client")
        err.winerror = 1314  # type: ignore[attr-defined]
        raise err

    monkeypatch.setattr(os, "symlink", _deny_symlink)

    # 1. Instalação inicial: 6 skills + 2 juízes = 8 ativos por IDE (2 IDEs = 16).
    first = install_reforge_assets(
        ide="cursor,codex",
        scope="project",
        target_root=target_project,
        canonical_dir=canonical_copy,
    )
    assert first.has_conflicts is False
    assert len(first.created) == 2 * 8

    skill_dest = target_project / ".cursor" / "skills" / "legacy-excavator"
    agent_dest = target_project / ".cursor" / "agents" / "chesterton-sentinel.md"
    codex_skill_dest = target_project / ".agents" / "skills" / "legacy-excavator"
    codex_agent_dest = target_project / ".codex" / "agents" / "chesterton-sentinel.toml"

    assert skill_dest.is_dir() and not skill_dest.is_symlink()
    assert (skill_dest / "SKILL.md").is_file()
    assert agent_dest.is_file() and not agent_dest.is_symlink()
    assert codex_skill_dest.is_dir() and not codex_skill_dest.is_symlink()
    assert codex_agent_dest.is_file()
    assert (skill_dest.parent / MANAGED_COPY_MANIFEST_FILENAME).is_file()
    assert (agent_dest.parent / MANAGED_COPY_MANIFEST_FILENAME).is_file()

    # 2. Reexecução idempotente: todos os itens devem ser ignorados (skipped).
    second = install_reforge_assets(
        ide="cursor,codex",
        scope="project",
        target_root=target_project,
        canonical_dir=canonical_copy,
    )
    assert second.has_conflicts is False
    assert len(second.created) == 0
    assert len(second.updated) == 0
    assert len(second.skipped) == 2 * 8

    # 3. Atualização da fonte canônica: atualiza cópia gerenciada não modificada automaticamente.
    canonical_agent = canonical_copy / "agents" / "ux-quality-judge.md"
    canonical_agent.write_text(
        canonical_agent.read_text(encoding="utf-8") + "\n<!-- updated-canonical -->\n",
        encoding="utf-8",
        newline="\n",
    )
    # Modificação manual pelo usuário em outro agente: deve ser protegida como conflito!
    agent_dest.write_text("# Edição manual do usuário\n", encoding="utf-8", newline="\n")

    third = install_reforge_assets(
        ide="cursor",
        scope="project",
        target_root=target_project,
        canonical_dir=canonical_copy,
        force=False,
    )
    assert third.has_conflicts is True
    assert [c.name for c in third.conflicts] == ["chesterton-sentinel.md"]
    assert [u.name for u in third.updated] == ["ux-quality-judge.md"]
    assert "# Edição manual do usuário" in agent_dest.read_text(encoding="utf-8")

    # 4. Uninstall: remove cópias gerenciadas intactas, preserva arquivo editado pelo usuário e limpa manifesto vazio.
    uninstalled = install_reforge_assets(
        ide="cursor,codex",
        scope="project",
        target_root=target_project,
        canonical_dir=canonical_copy,
        uninstall=True,
    )
    assert len(uninstalled.removed) == 2 * 8 - 1
    assert [s.name for s in uninstalled.skipped] == ["chesterton-sentinel.md"]
    assert agent_dest.is_file()
    assert not skill_dest.exists()
    assert not codex_skill_dest.exists()
    assert not codex_agent_dest.exists()
    # Manifesto das skills do cursor ficou vazio e deve ter sido removido automaticamente.
    assert not (skill_dest.parent / MANAGED_COPY_MANIFEST_FILENAME).exists()


def test_generated_artifacts_use_deterministic_lf_newlines(
    isolated_order_release: Path,
    synthetic_legacy_repo: Path,
    tmp_path: Path,
) -> None:
    """Garante que artefatos gerados por trace, adapter_runner e slice_exporter sempre usam LF (\\n)."""
    reforge_dir = synthetic_legacy_repo / ".reforge"
    trace.initialize_state(
        reforge_dir=reforge_dir,
        project="lf-check",
        repo_path=synthetic_legacy_repo,
        adapter_name="default_atlas",
        atlas_indexed=False,
    )
    adapter_runner.run_adapter(
        repo_path=synthetic_legacy_repo,
        output_dir=reforge_dir,
        write_inventory=True,
    )
    target_app = tmp_path / "target-lf"
    export_handoff_bundle(
        reforge_dir=isolated_order_release,
        target_project=target_app,
    )

    generated_files = [
        reforge_dir / "state.json",
        reforge_dir / "trace.jsonl",
        reforge_dir / "discovery" / "legacy-screens.yaml",
        reforge_dir / "discovery" / "data-catalog.yaml",
        reforge_dir / "discovery" / "surface.json",
        target_app / "reforge-handoff" / "HANDOFF.md",
        target_app / "reforge-handoff" / "app-manifest.yaml",
        target_app / "reforge-handoff" / "constitution.md",
        target_app / "reforge-handoff" / "blueprint" / "database" / "schema.sql",
        target_app / "reforge-handoff" / "slices" / "execution-plan.yaml",
        target_app / "reforge-handoff" / "slices" / "000-foundation" / "SLICE.md",
        target_app / "reforge-handoff" / "slices" / "001-order-release" / "SLICE.md",
        target_app / "reforge-handoff" / "slices" / "001-order-release" / "manifest.yaml",
        target_app / "reforge-handoff" / "slices" / "001-order-release" / "rule-subset.yaml",
    ]
    for path in generated_files:
        raw = path.read_bytes()
        assert b"\r\n" not in raw, f"CRLF inesperado encontrado em artefato gerado: {path}"


def test_standalone_scripts_execute_directly_with_python_interpreter(
    synthetic_legacy_repo: Path,
    tmp_path: Path,
) -> None:
    """Valida execução direta via `sys.executable scripts/<script>.py` sem shell POSIX."""
    # 1. scripts/ledger_check.py
    res_ledger = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "scripts" / "ledger_check.py"),
            str(EXAMPLE_ORDER_RELEASE_DIR),
            "--phase",
            "all",
            "--json",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert res_ledger.returncode == 0, res_ledger.stderr
    assert json.loads(res_ledger.stdout)["passed"] is True

    # 2. scripts/klm_calc.py
    res_klm = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "scripts" / "klm_calc.py"),
            str(EXAMPLE_ORDER_RELEASE_DIR / "reimagine" / "klm-budget.yaml"),
            "--fail-on-regression",
            "--min-reduction",
            "30",
            "--json",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert res_klm.returncode == 0, res_klm.stderr
    assert json.loads(res_klm.stdout)["has_regression"] is False

    # 3. scripts/adapter_runner.py
    res_adapter = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "scripts" / "adapter_runner.py"),
            "--repo",
            str(synthetic_legacy_repo),
            "--json",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert res_adapter.returncode == 0, res_adapter.stderr
    assert json.loads(res_adapter.stdout)["inventory"]["screen_count"] == 6

    # 4. scripts/trace.py
    trace_reforge_dir = tmp_path / "standalone-trace" / ".reforge"
    res_trace = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "scripts" / "trace.py"),
            "init",
            "--reforge-dir",
            str(trace_reforge_dir),
            "--project",
            "standalone-check",
            "--repo",
            str(synthetic_legacy_repo),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert res_trace.returncode == 0, res_trace.stderr
    assert json.loads(res_trace.stdout)["current_phase"] == "init"
