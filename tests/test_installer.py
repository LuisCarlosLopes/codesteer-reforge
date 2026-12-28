"""Testes do instalador multi-IDE (6 skills, 2 juízes e formatos nativos) em codesteer_reforge/installer.py."""

from __future__ import annotations

import json
import os
import re
import shutil
import tomllib
from pathlib import Path

import pytest
import yaml

from codesteer_reforge.installer import (
    CLAUDE_READONLY_DISALLOWED_TOOLS,
    GLOBAL_IDE_AGENT_DIRS,
    GLOBAL_IDE_SKILL_DIRS,
    MANAGED_COPY_MANIFEST_FILENAME,
    MANAGED_HTML_COMMENT_PREFIX,
    PROJECT_IDE_AGENT_DIRS,
    PROJECT_IDE_SKILL_DIRS,
    SUPPORTED_IDES,
    discover_canonical_assets,
    install_reforge_assets,
    render_codex_agent_toml,
)
from tests.conftest import CANONICAL_REFORGE_DIR

EXPECTED_SKILL_COUNT: int = 6
EXPECTED_AGENT_COUNT: int = 2
# 5 IDEs * (6 skills + 2 agents) + antigravity * (6 skills + 2 agents + 2 judge skills) = 50
EXPECTED_ALL_IDE_ACTIONS: int = (
    len(SUPPORTED_IDES) * (EXPECTED_SKILL_COUNT + EXPECTED_AGENT_COUNT) + EXPECTED_AGENT_COUNT
)


def _can_create_symlinks(base_dir: Path) -> bool:
    """Detecta em runtime se o sistema operacional atual permite criar symlinks sem elevação."""
    probe_target = base_dir / "_symlink_probe_target"
    probe_link = base_dir / "_symlink_probe_link"
    probe_target.mkdir(exist_ok=True)
    try:
        os.symlink(probe_target, probe_link, target_is_directory=True)
        return True
    except OSError:
        return False
    finally:
        if probe_link.is_symlink() or probe_link.exists():
            probe_link.unlink()
        if probe_target.exists():
            probe_target.rmdir()


def _parse_frontmatter(path: Path) -> dict:
    """Extrai o frontmatter YAML de um arquivo Markdown gerado."""
    text = path.read_text(encoding="utf-8")
    match = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    assert match is not None, f"Frontmatter ausente em {path}"
    data = yaml.safe_load(match.group(1))
    assert isinstance(data, dict)
    return data


def test_install_reforge_assets_all_six_ides_project_scope(tmp_path: Path) -> None:
    """Valida criação e formatos nativos das 6 skills e 2 juízes nas 6 IDEs/harnesses suportados."""
    symlinks_ok = _can_create_symlinks(tmp_path)
    skills, agents = discover_canonical_assets(CANONICAL_REFORGE_DIR)
    assert len(skills) == EXPECTED_SKILL_COUNT
    assert len(agents) == EXPECTED_AGENT_COUNT
    assert {a.stem for a in agents} == {"chesterton-sentinel", "ux-quality-judge"}
    assert "codex" in SUPPORTED_IDES
    assert len(SUPPORTED_IDES) == 6

    target_project = tmp_path / "target-project"
    target_project.mkdir()

    report = install_reforge_assets(
        ide="all",
        scope="project",
        target_root=target_project,
        canonical_dir=CANONICAL_REFORGE_DIR,
    )

    assert report.has_conflicts is False
    assert report.ides == list(SUPPORTED_IDES)
    assert len(report.created) == EXPECTED_ALL_IDE_ACTIONS
    assert len(report.skipped) == 0
    assert len(report.updated) == 0

    for ide_name in SUPPORTED_IDES:
        skills_dir = target_project / PROJECT_IDE_SKILL_DIRS[ide_name]
        agents_dir = target_project / PROJECT_IDE_AGENT_DIRS[ide_name]

        for skill_dir in skills:
            link_path = skills_dir / skill_dir.name
            if symlinks_ok:
                assert link_path.is_symlink()
                assert link_path.resolve() == skill_dir.resolve()
            else:
                assert link_path.is_dir()
            assert (link_path / "SKILL.md").is_file()

        for agent_file in agents:
            if ide_name == "codex":
                toml_path = agents_dir / f"{agent_file.stem}.toml"
                assert toml_path.is_file() and not toml_path.is_symlink()
                parsed = tomllib.loads(toml_path.read_text(encoding="utf-8"))
                assert parsed["name"] == agent_file.stem
                assert parsed["sandbox_mode"] == "read-only"
                assert isinstance(parsed["description"], str) and len(parsed["description"]) >= 20
                assert isinstance(parsed["developer_instructions"], str)
                assert len(parsed["developer_instructions"]) > 100
            elif ide_name == "claude":
                md_path = agents_dir / f"{agent_file.stem}.md"
                assert md_path.is_file() and not md_path.is_symlink()
                raw = md_path.read_text(encoding="utf-8")
                assert MANAGED_HTML_COMMENT_PREFIX in raw
                fm = _parse_frontmatter(md_path)
                assert fm["name"] == agent_file.stem
                assert fm["disallowedTools"] == CLAUDE_READONLY_DISALLOWED_TOOLS
            elif ide_name == "copilot":
                copilot_path = agents_dir / f"{agent_file.stem}.agent.md"
                assert copilot_path.is_file() and not copilot_path.is_symlink()
                raw = copilot_path.read_text(encoding="utf-8")
                assert MANAGED_HTML_COMMENT_PREFIX in raw
                fm = _parse_frontmatter(copilot_path)
                assert fm["name"] == agent_file.stem
                assert fm["tools"] == ["read", "search"]
            elif ide_name == "kiro":
                kiro_path = agents_dir / f"{agent_file.stem}.json"
                assert kiro_path.is_file() and not kiro_path.is_symlink()
                parsed_json = json.loads(kiro_path.read_text(encoding="utf-8"))
                assert parsed_json["name"] == agent_file.stem
                assert parsed_json["tools"] == ["read"]
                assert parsed_json["managed_by"] == "codesteer-reforge"
                assert len(parsed_json["prompt"]) > 100
            else:
                link_path = agents_dir / agent_file.name
                if symlinks_ok:
                    assert link_path.is_symlink()
                    assert link_path.resolve() == agent_file.resolve()
                assert link_path.is_file()

                if ide_name == "antigravity":
                    judge_skill = skills_dir / agent_file.stem / "SKILL.md"
                    assert judge_skill.is_file() and not judge_skill.is_symlink()
                    raw = judge_skill.read_text(encoding="utf-8")
                    assert MANAGED_HTML_COMMENT_PREFIX in raw
                    fm = _parse_frontmatter(judge_skill)
                    assert fm["name"] == agent_file.stem


def test_install_codex_global_scope_and_idempotency(tmp_path: Path) -> None:
    """Valida instalação global do Codex (~/.agents/skills e ~/.codex/agents/*.toml) e idempotência."""
    symlinks_ok = _can_create_symlinks(tmp_path)
    fake_home = tmp_path / "home"
    fake_home.mkdir()

    first = install_reforge_assets(
        ide="codex",
        scope="global",
        canonical_dir=CANONICAL_REFORGE_DIR,
        home_dir=fake_home,
    )
    assert first.has_conflicts is False
    assert len(first.created) == EXPECTED_SKILL_COUNT + EXPECTED_AGENT_COUNT
    assert len(first.skipped) == 0

    skills_dir = fake_home / GLOBAL_IDE_SKILL_DIRS["codex"]
    agents_dir = fake_home / GLOBAL_IDE_AGENT_DIRS["codex"]
    assert skills_dir == fake_home / ".agents" / "skills"
    assert agents_dir == fake_home / ".codex" / "agents"

    if symlinks_ok:
        assert (skills_dir / "reforge-orchestrator").is_symlink()
    assert (skills_dir / "reforge-orchestrator" / "SKILL.md").is_file()

    sentinel_toml = agents_dir / "chesterton-sentinel.toml"
    ux_toml = agents_dir / "ux-quality-judge.toml"
    assert sentinel_toml.is_file() and not sentinel_toml.is_symlink()
    assert ux_toml.is_file() and not ux_toml.is_symlink()

    sentinel_data = tomllib.loads(sentinel_toml.read_text(encoding="utf-8"))
    assert sentinel_data["name"] == "chesterton-sentinel"
    assert sentinel_data["sandbox_mode"] == "read-only"
    assert "Chesterton Sentinel" in sentinel_data["developer_instructions"]

    # Reexecução deve ser 100% idempotente.
    second = install_reforge_assets(
        ide="codex",
        scope="global",
        canonical_dir=CANONICAL_REFORGE_DIR,
        home_dir=fake_home,
    )
    assert len(second.created) == 0
    assert len(second.updated) == 0
    assert len(second.conflicts) == 0
    assert len(second.skipped) == EXPECTED_SKILL_COUNT + EXPECTED_AGENT_COUNT


def test_install_copilot_and_antigravity_global_scope(tmp_path: Path) -> None:
    """Valida caminhos globais do Copilot (~/.copilot/agents/*.agent.md) e Antigravity (~/.gemini/antigravity/)."""
    fake_home = tmp_path / "home"
    fake_home.mkdir()

    report = install_reforge_assets(
        ide=["copilot", "antigravity"],
        scope="global",
        canonical_dir=CANONICAL_REFORGE_DIR,
        home_dir=fake_home,
    )
    assert report.has_conflicts is False
    assert (fake_home / ".copilot" / "agents" / "chesterton-sentinel.agent.md").is_file()
    assert (fake_home / ".copilot" / "agents" / "ux-quality-judge.agent.md").is_file()
    assert (
        fake_home / ".gemini" / "antigravity" / "skills" / "chesterton-sentinel" / "SKILL.md"
    ).is_file()
    assert (
        fake_home / ".gemini" / "antigravity" / "skills" / "ux-quality-judge" / "SKILL.md"
    ).is_file()


def test_install_codex_updates_managed_toml_protects_user_files_and_uninstalls_safely(
    tmp_path: Path,
) -> None:
    """Valida atualização de TOML gerenciado, proteção contra conflitos de usuário e uninstall seguro no Codex."""
    target_project = tmp_path / "codex-project"
    target_project.mkdir()

    # Pré-cria um arquivo real do usuário em .codex/agents/chesterton-sentinel.toml.
    user_toml = target_project / ".codex" / "agents" / "chesterton-sentinel.toml"
    user_toml.parent.mkdir(parents=True, exist_ok=True)
    user_toml.write_text(
        'name = "chesterton-sentinel"\ndescription = "custom"\ndeveloper_instructions = "custom"\n',
        encoding="utf-8",
    )

    first = install_reforge_assets(
        ide="codex",
        scope="project",
        target_root=target_project,
        canonical_dir=CANONICAL_REFORGE_DIR,
        force=False,
    )
    assert first.has_conflicts is True
    assert len(first.conflicts) == 1
    assert first.conflicts[0].name == "chesterton-sentinel.toml"
    assert len(first.created) == EXPECTED_SKILL_COUNT + EXPECTED_AGENT_COUNT - 1
    assert 'description = "custom"' in user_toml.read_text(encoding="utf-8")

    # Modifica o arquivo gerenciado ux-quality-judge.toml (mantendo cabeçalho managed) para simular versão antiga.
    managed_ux = target_project / ".codex" / "agents" / "ux-quality-judge.toml"
    managed_ux.write_text(
        "# Managed by codesteer-reforge (source: ux-quality-judge.md)\n"
        'name = "ux-quality-judge"\n'
        'description = "outdated"\n'
        'developer_instructions = "outdated"\n',
        encoding="utf-8",
    )

    # Sem --force: atualiza o arquivo gerenciado desatualizado, mas continua protegendo o arquivo real do usuário.
    second = install_reforge_assets(
        ide="codex",
        scope="project",
        target_root=target_project,
        canonical_dir=CANONICAL_REFORGE_DIR,
        force=False,
    )
    assert len(second.updated) == 1
    assert second.updated[0].name == "ux-quality-judge.toml"
    assert len(second.conflicts) == 1
    assert second.conflicts[0].name == "chesterton-sentinel.toml"

    # Desinstalação remove somente symlinks de skills + TOML gerenciado, preservando o arquivo real do usuário.
    uninstalled = install_reforge_assets(
        ide="codex",
        scope="project",
        target_root=target_project,
        canonical_dir=CANONICAL_REFORGE_DIR,
        uninstall=True,
    )
    assert len(uninstalled.removed) == EXPECTED_SKILL_COUNT + EXPECTED_AGENT_COUNT - 1
    assert len(uninstalled.skipped) == 1
    assert uninstalled.skipped[0].name == "chesterton-sentinel.toml"
    assert user_toml.is_file()
    assert not managed_ux.exists()
    assert not (target_project / ".agents" / "skills" / "legacy-excavator").exists()

    # Com --force, substitui o arquivo real do usuário pelo TOML gerenciado com sandbox_mode read-only.
    forced = install_reforge_assets(
        ide="codex",
        scope="project",
        target_root=target_project,
        canonical_dir=CANONICAL_REFORGE_DIR,
        force=True,
    )
    assert forced.has_conflicts is False
    assert len(forced.updated) == 1
    assert forced.updated[0].name == "chesterton-sentinel.toml"
    assert "--force" in forced.updated[0].reason
    parsed = tomllib.loads(user_toml.read_text(encoding="utf-8"))
    assert parsed["name"] == "chesterton-sentinel"
    assert parsed["sandbox_mode"] == "read-only"


def test_render_codex_agent_toml_escapes_backslashes_and_triple_quotes(tmp_path: Path) -> None:
    """Garante escape válido em TOML e emissão de sandbox_mode='read-only' quando readonly=true."""
    sample_md = tmp_path / "edge-judge.md"
    sample_md.write_text(
        '---\nname: edge-judge\ndescription: Juiz com "aspas" e \\barra\\.\nreadonly: true\n---\n\n'
        '# Instruções\n\nUse `"""bloco"""` e caminho `C:\\legado\\app.frm`.\n',
        encoding="utf-8",
    )

    filename, rendered = render_codex_agent_toml(sample_md)
    assert filename == "edge-judge.toml"
    parsed = tomllib.loads(rendered)
    assert parsed["name"] == "edge-judge"
    assert parsed["sandbox_mode"] == "read-only"
    assert parsed["description"] == 'Juiz com "aspas" e \\barra\\.'
    assert '"""bloco"""' in parsed["developer_instructions"]
    assert r"C:\legado\app.frm" in parsed["developer_instructions"]


def test_install_is_idempotent_on_rerun_all_ides(tmp_path: Path) -> None:
    """Reexecutar install_reforge_assets para todas as 6 IDEs deve marcar todos os itens como skipped."""
    target_project = tmp_path / "idempotent-project"
    target_project.mkdir()

    first = install_reforge_assets(
        ide="all",
        scope="project",
        target_root=target_project,
        canonical_dir=CANONICAL_REFORGE_DIR,
    )
    assert len(first.created) == EXPECTED_ALL_IDE_ACTIONS
    assert len(first.skipped) == 0

    second = install_reforge_assets(
        ide="all",
        scope="project",
        target_root=target_project,
        canonical_dir=CANONICAL_REFORGE_DIR,
    )
    assert len(second.created) == 0
    assert len(second.updated) == 0
    assert len(second.conflicts) == 0
    assert len(second.skipped) == EXPECTED_ALL_IDE_ACTIONS


def test_install_protects_user_real_files_and_supports_force(tmp_path: Path) -> None:
    """Não sobrescreve arquivo real do usuário sem force=True e registra conflito explícito."""
    symlinks_ok = _can_create_symlinks(tmp_path)
    target_project = tmp_path / "conflict-project"
    user_agent = target_project / ".cursor" / "agents" / "chesterton-sentinel.md"
    user_agent.parent.mkdir(parents=True, exist_ok=True)
    user_agent.write_text("# Arquivo personalizado do usuario\n", encoding="utf-8")

    report = install_reforge_assets(
        ide="cursor",
        scope="project",
        target_root=target_project,
        canonical_dir=CANONICAL_REFORGE_DIR,
        force=False,
    )

    assert report.has_conflicts is True
    assert len(report.conflicts) == 1
    assert report.conflicts[0].name == "chesterton-sentinel.md"
    assert not user_agent.is_symlink()
    assert user_agent.read_text(encoding="utf-8") == "# Arquivo personalizado do usuario\n"

    # Com force=True, substitui pelo symlink canônico (ou cópia gerenciada em Windows sem symlink).
    forced = install_reforge_assets(
        ide="cursor",
        scope="project",
        target_root=target_project,
        canonical_dir=CANONICAL_REFORGE_DIR,
        force=True,
    )
    assert forced.has_conflicts is False
    assert len(forced.updated) == 1
    canonical_agent = (CANONICAL_REFORGE_DIR / "agents" / "chesterton-sentinel.md").resolve()
    if symlinks_ok:
        assert user_agent.is_symlink()
        assert user_agent.resolve() == canonical_agent
    else:
        assert user_agent.read_text(encoding="utf-8") == canonical_agent.read_text(encoding="utf-8")


def test_install_dry_run_creates_nothing(tmp_path: Path) -> None:
    """Modo dry_run relata ações planejadas sem criar diretórios, arquivos ou symlinks no disco."""
    target_project = tmp_path / "dry-run-project"
    target_project.mkdir()

    report = install_reforge_assets(
        ide="all",
        scope="project",
        target_root=target_project,
        canonical_dir=CANONICAL_REFORGE_DIR,
        dry_run=True,
    )

    assert report.dry_run is True
    assert len(report.created) == EXPECTED_ALL_IDE_ACTIONS
    assert list(target_project.iterdir()) == []


def test_uninstall_removes_only_managed_assets_across_all_native_formats_and_preserves_user_files(
    tmp_path: Path,
) -> None:
    """Desinstalação remove apenas ativos gerenciados (Claude, Copilot, Kiro, Antigravity) e preserva arquivos reais."""
    symlinks_ok = _can_create_symlinks(tmp_path)
    target_project = tmp_path / "uninstall-project"
    target_project.mkdir()

    selected = ["claude", "copilot", "kiro", "antigravity"]
    install_reforge_assets(
        ide=selected,
        scope="project",
        target_root=target_project,
        canonical_dir=CANONICAL_REFORGE_DIR,
    )

    # 1. Arquivo real do usuário no Claude Code (.claude/agents/ux-quality-judge.md).
    user_claude = target_project / ".claude" / "agents" / "ux-quality-judge.md"
    user_claude.write_text("---\nname: ux-quality-judge\n---\n# Custom user Claude agent\n", encoding="utf-8")

    # 2. Arquivo real do usuário no Copilot (.github/agents/ux-quality-judge.agent.md).
    user_copilot = target_project / ".github" / "agents" / "ux-quality-judge.agent.md"
    user_copilot.write_text("---\nname: ux-quality-judge\n---\n# Custom user Copilot agent\n", encoding="utf-8")

    # 3. Arquivo JSON real do usuário no Kiro (.kiro/agents/ux-quality-judge.json, sem managed_by).
    user_kiro = target_project / ".kiro" / "agents" / "ux-quality-judge.json"
    user_kiro.write_text(json.dumps({"name": "ux-quality-judge", "prompt": "custom"}), encoding="utf-8")

    # 4. Arquivo real do usuário no Antigravity (.agent/agents/ux-quality-judge.md).
    user_ag_agent = target_project / ".agent" / "agents" / "ux-quality-judge.md"
    if user_ag_agent.is_symlink() or user_ag_agent.is_file():
        user_ag_agent.unlink()
    user_ag_agent.write_text("# Custom user Antigravity agent\n", encoding="utf-8")

    # 5. Skill externa do usuário no Kiro (.kiro/skills/legacy-excavator).
    external_skill_src = tmp_path / "external-skill"
    external_skill_src.mkdir()
    (external_skill_src / "SKILL.md").write_text("# External skill\n", encoding="utf-8")
    external_skill_dest = target_project / ".kiro" / "skills" / "legacy-excavator"
    if external_skill_dest.is_symlink():
        external_skill_dest.unlink()
    elif external_skill_dest.is_dir():
        shutil.rmtree(external_skill_dest)
    if symlinks_ok:
        os.symlink(external_skill_src, external_skill_dest, target_is_directory=True)
    else:
        external_skill_dest.mkdir(parents=True)
        (external_skill_dest / "SKILL.md").write_text("# Custom user skill\n", encoding="utf-8")

    uninstall_report = install_reforge_assets(
        ide=selected,
        scope="project",
        target_root=target_project,
        canonical_dir=CANONICAL_REFORGE_DIR,
        uninstall=True,
    )

    # Total = 4*8 + 2 (antigravity judge skills) = 34; 5 preservados -> 29 removidos.
    assert len(uninstall_report.removed) == 29
    assert len(uninstall_report.skipped) == 5

    # Todos os 5 arquivos reais do usuário preservados intactos.
    assert "Custom user Claude agent" in user_claude.read_text(encoding="utf-8")
    assert "Custom user Copilot agent" in user_copilot.read_text(encoding="utf-8")
    assert json.loads(user_kiro.read_text(encoding="utf-8"))["prompt"] == "custom"
    assert "Custom user Antigravity agent" in user_ag_agent.read_text(encoding="utf-8")
    assert external_skill_dest.exists()

    # Todos os ativos gerenciados pelo Reforge foram removidos (inclusive pastas vazias de judge skills no Antigravity).
    assert not (target_project / ".claude" / "agents" / "chesterton-sentinel.md").exists()
    assert not (target_project / ".github" / "agents" / "chesterton-sentinel.agent.md").exists()
    assert not (target_project / ".kiro" / "agents" / "chesterton-sentinel.json").exists()
    assert not (target_project / ".agent" / "skills" / "chesterton-sentinel").exists()
    assert not (target_project / ".agent" / "skills" / "ux-quality-judge").exists()


def test_install_explicit_copy_mode_and_windows_symlink_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Valida modo --copy e fallback automático de symlink no Windows gravando manifesto em skill_base."""
    target_project = tmp_path / "copy-mode-project"
    target_project.mkdir()

    # Simula erro de permissão típico do Windows sem privilégio de symlink (PermissionError).
    def _deny_symlink(*_args: object, **_kwargs: object) -> None:
        raise PermissionError("A required privilege is not held by the client")

    monkeypatch.setattr(os, "symlink", _deny_symlink)

    first = install_reforge_assets(
        ide="cursor",
        scope="project",
        target_root=target_project,
        canonical_dir=CANONICAL_REFORGE_DIR,
        copy_mode=False,
    )
    assert first.has_conflicts is False
    assert len(first.created) == EXPECTED_SKILL_COUNT + EXPECTED_AGENT_COUNT

    skills_dir = target_project / ".cursor" / "skills"
    skill_path = skills_dir / "reforge-orchestrator"
    assert skill_path.is_dir() and not skill_path.is_symlink()
    assert (skill_path / "SKILL.md").is_file()
    assert (skills_dir / MANAGED_COPY_MANIFEST_FILENAME).is_file()
    assert (target_project / ".cursor" / "agents" / MANAGED_COPY_MANIFEST_FILENAME).is_file()

    # Reexecução deve ser idempotente via SHA-256.
    second = install_reforge_assets(
        ide="cursor",
        scope="project",
        target_root=target_project,
        canonical_dir=CANONICAL_REFORGE_DIR,
        copy_mode=True,
    )
    assert len(second.created) == 0
    assert len(second.updated) == 0
    assert len(second.skipped) == EXPECTED_SKILL_COUNT + EXPECTED_AGENT_COUNT

    # Remoção limpa incluindo o manifesto vazio.
    removed = install_reforge_assets(
        ide="cursor",
        scope="project",
        target_root=target_project,
        canonical_dir=CANONICAL_REFORGE_DIR,
        uninstall=True,
    )
    assert len(removed.removed) == EXPECTED_SKILL_COUNT + EXPECTED_AGENT_COUNT
    assert not skill_path.exists()
    assert not (skills_dir / MANAGED_COPY_MANIFEST_FILENAME).exists()
