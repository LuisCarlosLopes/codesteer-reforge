"""Testes do instalador multi-IDE (symlinks e subagentes TOML do Codex) em codesteer_reforge/installer.py."""

from __future__ import annotations

import os
import tomllib
from pathlib import Path

from codesteer_reforge.installer import (
    GLOBAL_IDE_AGENT_DIRS,
    GLOBAL_IDE_SKILL_DIRS,
    PROJECT_IDE_AGENT_DIRS,
    PROJECT_IDE_SKILL_DIRS,
    SUPPORTED_IDES,
    discover_canonical_assets,
    install_reforge_assets,
    render_codex_agent_toml,
)
from tests.conftest import CANONICAL_REFORGE_DIR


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


def test_install_reforge_assets_all_six_ides_project_scope(tmp_path: Path) -> None:
    """Valida criação e resolução de 12 skills e 2 juízes nas 6 IDEs/harnesses suportados."""
    symlinks_ok = _can_create_symlinks(tmp_path)
    skills, agents = discover_canonical_assets(CANONICAL_REFORGE_DIR)
    assert len(skills) == 12
    assert len(agents) == 2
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
    assert len(report.created) == len(SUPPORTED_IDES) * (len(skills) + len(agents))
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
                assert toml_path.is_file()
                assert not toml_path.is_symlink()
                parsed = tomllib.loads(toml_path.read_text(encoding="utf-8"))
                assert parsed["name"] == agent_file.stem
                assert isinstance(parsed["description"], str) and len(parsed["description"]) >= 20
                assert isinstance(parsed["developer_instructions"], str)
                assert len(parsed["developer_instructions"]) > 100
            else:
                link_path = agents_dir / agent_file.name
                if symlinks_ok:
                    assert link_path.is_symlink()
                    assert link_path.resolve() == agent_file.resolve()
                assert link_path.is_file()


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
    assert len(first.created) == 14
    assert len(first.skipped) == 0

    skills_dir = fake_home / GLOBAL_IDE_SKILL_DIRS["codex"]
    agents_dir = fake_home / GLOBAL_IDE_AGENT_DIRS["codex"]
    assert skills_dir == fake_home / ".agents" / "skills"
    assert agents_dir == fake_home / ".codex" / "agents"

    if symlinks_ok:
        assert (skills_dir / "reforge-orchestrator").is_symlink()
    assert (skills_dir / "reforge-orchestrator" / "SKILL.md").is_file()

    sentinel_toml = agents_dir / "chesterton-sentinel.toml"
    ux_toml = agents_dir / "ux-ergonomics-judge.toml"
    assert sentinel_toml.is_file() and not sentinel_toml.is_symlink()
    assert ux_toml.is_file() and not ux_toml.is_symlink()

    sentinel_data = tomllib.loads(sentinel_toml.read_text(encoding="utf-8"))
    assert sentinel_data["name"] == "chesterton-sentinel"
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
    assert len(second.skipped) == 14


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
    assert len(first.created) == 13
    assert 'description = "custom"' in user_toml.read_text(encoding="utf-8")

    # Modifica o arquivo gerenciado ux-ergonomics-judge.toml (mantendo cabeçalho managed) para simular versão antiga.
    managed_ux = target_project / ".codex" / "agents" / "ux-ergonomics-judge.toml"
    managed_ux.write_text(
        "# Managed by codesteer-reforge (source: ux-ergonomics-judge.md)\n"
        'name = "ux-ergonomics-judge"\n'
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
    assert second.updated[0].name == "ux-ergonomics-judge.toml"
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
    assert len(uninstalled.removed) == 13
    assert len(uninstalled.skipped) == 1
    assert uninstalled.skipped[0].name == "chesterton-sentinel.toml"
    assert user_toml.is_file()
    assert not managed_ux.exists()
    assert not (target_project / ".agents" / "skills" / "cartographer").exists()

    # Com --force, substitui o arquivo real do usuário pelo TOML gerenciado.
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


def test_render_codex_agent_toml_escapes_backslashes_and_triple_quotes(tmp_path: Path) -> None:
    """Garante escape válido em TOML mesmo quando instruções contêm barras invertidas e aspas triplas."""
    sample_md = tmp_path / "edge-judge.md"
    sample_md.write_text(
        '---\nname: edge-judge\ndescription: Juiz com "aspas" e \\barra\\.\n---\n\n'
        '# Instruções\n\nUse `"""bloco"""` e caminho `C:\\legado\\app.frm`.\n',
        encoding="utf-8",
    )

    filename, rendered = render_codex_agent_toml(sample_md)
    assert filename == "edge-judge.toml"
    parsed = tomllib.loads(rendered)
    assert parsed["name"] == "edge-judge"
    assert parsed["description"] == 'Juiz com "aspas" e \\barra\\.'
    assert '"""bloco"""' in parsed["developer_instructions"]
    assert r"C:\legado\app.frm" in parsed["developer_instructions"]


def test_install_is_idempotent_on_rerun(tmp_path: Path) -> None:
    """Reexecutar install_reforge_assets deve marcar todos os itens como skipped sem recriar."""
    target_project = tmp_path / "idempotent-project"
    target_project.mkdir()

    first = install_reforge_assets(
        ide="cursor,claude",
        scope="project",
        target_root=target_project,
        canonical_dir=CANONICAL_REFORGE_DIR,
    )
    assert len(first.created) == 2 * 14
    assert len(first.skipped) == 0

    second = install_reforge_assets(
        ide="cursor,claude",
        scope="project",
        target_root=target_project,
        canonical_dir=CANONICAL_REFORGE_DIR,
    )
    assert len(second.created) == 0
    assert len(second.updated) == 0
    assert len(second.conflicts) == 0
    assert len(second.skipped) == 2 * 14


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
    assert len(report.created) == len(SUPPORTED_IDES) * 14
    assert list(target_project.iterdir()) == []


def test_uninstall_removes_only_reforge_symlinks_and_preserves_user_files(tmp_path: Path) -> None:
    """Desinstalação remove somente ativos gerenciados do Reforge e preserva arquivos reais e symlinks externos."""
    symlinks_ok = _can_create_symlinks(tmp_path)
    target_project = tmp_path / "uninstall-project"
    target_project.mkdir()

    # Instala para antigravity e kiro.
    install_reforge_assets(
        ide=["antigravity", "kiro"],
        scope="project",
        target_root=target_project,
        canonical_dir=CANONICAL_REFORGE_DIR,
    )

    # Substitui um agente em .agent/agents/ por um arquivo real do usuário.
    real_user_agent = target_project / ".agent" / "agents" / "ux-ergonomics-judge.md"
    if real_user_agent.is_symlink() or real_user_agent.is_file():
        real_user_agent.unlink()
    real_user_agent.write_text("# Custom user agent\n", encoding="utf-8")

    # Substitui uma skill em .kiro/skills/ por symlink externo (ou diretório real do usuário se SO negar symlinks).
    external_skill_src = tmp_path / "external-skill"
    external_skill_src.mkdir()
    (external_skill_src / "SKILL.md").write_text("# External skill\n", encoding="utf-8")
    external_skill_dest = target_project / ".kiro" / "skills" / "cartographer"
    if external_skill_dest.is_symlink():
        external_skill_dest.unlink()
    elif external_skill_dest.is_dir():
        import shutil
        shutil.rmtree(external_skill_dest)

    if symlinks_ok:
        os.symlink(external_skill_src, external_skill_dest, target_is_directory=True)
    else:
        external_skill_dest.mkdir(parents=True)
        (external_skill_dest / "SKILL.md").write_text("# Custom user skill\n", encoding="utf-8")

    # Desinstala.
    uninstall_report = install_reforge_assets(
        ide=["antigravity", "kiro"],
        scope="project",
        target_root=target_project,
        canonical_dir=CANONICAL_REFORGE_DIR,
        uninstall=True,
    )

    # 28 itens totais menos 2 preservados (arquivo real + skill externa/customizada) = 26 removidos.
    assert len(uninstall_report.removed) == 26
    assert len(uninstall_report.skipped) == 2
    assert real_user_agent.is_file() and not real_user_agent.is_symlink()
    assert real_user_agent.read_text(encoding="utf-8") == "# Custom user agent\n"
    if symlinks_ok:
        assert external_skill_dest.is_symlink()
        assert external_skill_dest.resolve() == external_skill_src.resolve()
    else:
        assert (external_skill_dest / "SKILL.md").read_text(encoding="utf-8") == "# Custom user skill\n"

    # Garante que ativos gerenciados pelo Reforge foram removidos.
    assert not (target_project / ".agent" / "skills" / "cartographer").exists()
    assert not (target_project / ".kiro" / "agents" / "chesterton-sentinel.md").exists()


def test_install_explicit_copy_mode_idempotent_and_clean_uninstall(tmp_path: Path) -> None:
    """Valida modo explícito copy_mode=True (--copy) com idempotência e remoção limpa."""
    target_project = tmp_path / "copy-mode-project"
    target_project.mkdir()

    first = install_reforge_assets(
        ide="cursor",
        scope="project",
        target_root=target_project,
        canonical_dir=CANONICAL_REFORGE_DIR,
        copy_mode=True,
    )
    assert first.has_conflicts is False
    assert len(first.created) == 14
    skill_path = target_project / ".cursor" / "skills" / "reforge-init"
    assert skill_path.is_dir() and not skill_path.is_symlink()
    assert (skill_path / "SKILL.md").is_file()

    second = install_reforge_assets(
        ide="cursor",
        scope="project",
        target_root=target_project,
        canonical_dir=CANONICAL_REFORGE_DIR,
        copy_mode=True,
    )
    assert len(second.created) == 0
    assert len(second.updated) == 0
    assert len(second.skipped) == 14

    removed = install_reforge_assets(
        ide="cursor",
        scope="project",
        target_root=target_project,
        canonical_dir=CANONICAL_REFORGE_DIR,
        uninstall=True,
    )
    assert len(removed.removed) == 14
    assert not skill_path.exists()
