"""Testes do instalador multi-IDE via symlinks em codesteer_reforge/installer.py."""

from __future__ import annotations

import os
from pathlib import Path

from codesteer_reforge.installer import (
    PROJECT_IDE_DIRS,
    SUPPORTED_IDES,
    discover_canonical_assets,
    install_reforge_assets,
)
from tests.conftest import CANONICAL_REFORGE_DIR


def test_install_reforge_assets_all_five_ides_project_scope(tmp_path: Path) -> None:
    """Valida criação e resolução dos symlinks de 12 skills e 2 juízes nas 5 IDEs suportadas."""
    skills, agents = discover_canonical_assets(CANONICAL_REFORGE_DIR)
    assert len(skills) == 12
    assert len(agents) == 2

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
        ide_base = target_project / PROJECT_IDE_DIRS[ide_name]
        for skill_dir in skills:
            link_path = ide_base / "skills" / skill_dir.name
            assert link_path.is_symlink()
            assert link_path.resolve() == skill_dir.resolve()
            assert (link_path / "SKILL.md").is_file()

        for agent_file in agents:
            link_path = ide_base / "agents" / agent_file.name
            assert link_path.is_symlink()
            assert link_path.resolve() == agent_file.resolve()
            assert link_path.is_file()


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

    # Com force=True, substitui pelo symlink canônico.
    forced = install_reforge_assets(
        ide="cursor",
        scope="project",
        target_root=target_project,
        canonical_dir=CANONICAL_REFORGE_DIR,
        force=True,
    )
    assert forced.has_conflicts is False
    assert len(forced.updated) == 1
    assert user_agent.is_symlink()
    assert user_agent.resolve() == (CANONICAL_REFORGE_DIR / "agents" / "chesterton-sentinel.md").resolve()


def test_install_dry_run_creates_nothing(tmp_path: Path) -> None:
    """Modo dry_run relata ações planejadas sem criar diretórios ou symlinks no disco."""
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
    assert len(report.created) == 5 * 14
    assert list(target_project.iterdir()) == []


def test_uninstall_removes_only_reforge_symlinks_and_preserves_user_files(tmp_path: Path) -> None:
    """Desinstalação remove somente symlinks do Reforge e preserva arquivos reais e symlinks externos."""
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
    real_user_agent.unlink()
    real_user_agent.write_text("# Custom user agent\n", encoding="utf-8")

    # Substitui uma skill em .kiro/skills/ por symlink externo (fora de .reforge/).
    external_skill_src = tmp_path / "external-skill"
    external_skill_src.mkdir()
    (external_skill_src / "SKILL.md").write_text("# External skill\n", encoding="utf-8")
    external_skill_dest = target_project / ".kiro" / "skills" / "cartographer"
    external_skill_dest.unlink()
    os.symlink(external_skill_src, external_skill_dest, target_is_directory=True)

    # Desinstala.
    uninstall_report = install_reforge_assets(
        ide=["antigravity", "kiro"],
        scope="project",
        target_root=target_project,
        canonical_dir=CANONICAL_REFORGE_DIR,
        uninstall=True,
    )

    # 28 itens totais menos 2 preservados (arquivo real + symlink externo) = 26 removidos.
    assert len(uninstall_report.removed) == 26
    assert len(uninstall_report.skipped) == 2
    assert real_user_agent.is_file() and not real_user_agent.is_symlink()
    assert real_user_agent.read_text(encoding="utf-8") == "# Custom user agent\n"
    assert external_skill_dest.is_symlink()
    assert external_skill_dest.resolve() == external_skill_src.resolve()

    # Garante que symlinks gerenciados pelo Reforge foram removidos.
    assert not (target_project / ".agent" / "skills" / "cartographer").exists()
    assert not (target_project / ".kiro" / "agents" / "chesterton-sentinel.md").exists()
