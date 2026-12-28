"""Testes determinísticos do comando doctor (prontidão, IDEs v2, manifesto Windows e ferramentas opcionais)."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from codesteer_reforge.cli import app
from codesteer_reforge.doctor import run_doctor
from codesteer_reforge.installer import (
    MANAGED_COPY_MANIFEST_FILENAME,
    SUPPORTED_IDES,
    install_reforge_assets,
)
from scripts.evidence import import_evidence_to_bundle
from tests.conftest import EXAMPLE_ORDER_RELEASE_DIR, read_yaml_file, write_yaml_file

runner = CliRunner()


def test_doctor_is_healthy_without_atlas_installed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Prova que o CodeSteer Atlas é opcional/sugerido e jamais reprova healthy."""
    monkeypatch.setattr(shutil, "which", lambda _name: None)

    report = run_doctor(scope="project", target=tmp_path)
    assert report.healthy is True
    assert report.scope_mode == "default"
    assert report.failing_checks == []

    optional_by_id = {c.check_id: c for c in report.optional_checks}
    assert optional_by_id["optional_codesteer_atlas"].required is False
    assert optional_by_id["optional_codesteer_atlas"].status == "not_configured"
    assert "não é mandatório" in optional_by_id["optional_codesteer_atlas"].detail.lower()
    assert optional_by_id["optional_impeccable"].required is False
    assert optional_by_id["optional_impeccable"].status in {"not_configured", "ok"}


def test_doctor_reports_optional_impeccable_status_without_blocking_healthy(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verifica detecção opcional do Impeccable (ausente e ativo) sem nunca reprovar healthy."""
    from scripts.impeccable_bridge import ImpeccableInstallation

    monkeypatch.setattr(
        "codesteer_reforge.doctor.detect_impeccable_installation",
        lambda **_kwargs: ImpeccableInstallation(
            available=False, mode="unavailable", detail="não instalado"
        ),
    )
    absent_report = run_doctor(scope="project", target=tmp_path)
    assert absent_report.healthy is True
    absent_opt = {c.check_id: c for c in absent_report.optional_checks}
    assert absent_opt["optional_impeccable"].status == "not_configured"
    assert absent_opt["optional_impeccable"].required is False

    monkeypatch.setattr(
        "codesteer_reforge.doctor.detect_impeccable_installation",
        lambda **_kwargs: ImpeccableInstallation(
            available=True,
            mode="binary",
            executable="/usr/local/bin/impeccable",
            command=("/usr/local/bin/impeccable",),
            detail="Binário encontrado no PATH: /usr/local/bin/impeccable",
        ),
    )
    active_report = run_doctor(scope="project", target=tmp_path)
    assert active_report.healthy is True
    active_opt = {c.check_id: c for c in active_report.optional_checks}
    assert active_opt["optional_impeccable"].status == "ok"
    assert "prototype-check --with-impeccable" in active_opt["optional_impeccable"].detail


def test_doctor_explicit_ide_scope_validates_all_six_ides_native_formats_after_install(
    tmp_path: Path,
) -> None:
    """No escopo explícito (--ide all), IDEs ausentes falham e passam após install com formatos nativos."""
    before = run_doctor(ide="all", scope="project", target=tmp_path)
    assert before.healthy is False
    assert before.scope_mode == "explicit"
    assert len(before.failing_checks) == len(SUPPORTED_IDES)
    assert any("codesteer-reforge install --ide cursor" in cmd for cmd in before.remediation_commands)

    install_reforge_assets(ide="all", scope="project", target_root=tmp_path)

    after = run_doctor(ide="all", scope="project", target=tmp_path)
    assert after.healthy is True
    assert len(after.ide_checks) == len(SUPPORTED_IDES)
    assert all(check.status == "ok" for check in after.ide_checks)

    by_id = {check.check_id: check for check in after.ide_checks}
    assert "6/6 skills, 2/2 juízes, 2/2 judge skills" in by_id["ide_antigravity_project"].summary
    assert "6/6 skills, 2/2 juízes" in by_id["ide_copilot_project"].summary
    assert "6/6 skills, 2/2 juízes" in by_id["ide_kiro_project"].summary
    assert "6/6 skills, 2/2 juízes" in by_id["ide_codex_project"].summary
    assert "6/6 skills, 2/2 juízes" in by_id["ide_claude_project"].summary


def test_doctor_detects_corrupted_managed_manifest_in_skill_base_and_agent_base(
    tmp_path: Path,
) -> None:
    """Valida fix Windows: detecta manifesto corrompido gravado em skill_base e agent_base."""
    install_reforge_assets(
        ide="cursor",
        scope="project",
        target_root=tmp_path,
        copy_mode=True,
    )

    ok_report = run_doctor(ide="cursor", scope="project", target=tmp_path)
    assert ok_report.healthy is True

    # Corrompe o manifesto real em skill_base (.cursor/skills/.codesteer-reforge-manifest.json).
    skill_manifest = tmp_path / ".cursor" / "skills" / MANAGED_COPY_MANIFEST_FILENAME
    assert skill_manifest.is_file()
    valid_backup = skill_manifest.read_text(encoding="utf-8")
    skill_manifest.write_text("{corrupted json", encoding="utf-8")

    bad_skill_report = run_doctor(ide="cursor", scope="project", target=tmp_path)
    assert bad_skill_report.healthy is False
    cursor_check = bad_skill_report.ide_checks[0]
    assert cursor_check.status == "fail"
    assert "manifesto corrompido" in cursor_check.detail
    assert str(skill_manifest) in cursor_check.detail

    # Restaura skill_base e corrompe o manifesto em agent_base (.cursor/agents/.codesteer-reforge-manifest.json).
    skill_manifest.write_text(valid_backup, encoding="utf-8")
    agent_manifest = tmp_path / ".cursor" / "agents" / MANAGED_COPY_MANIFEST_FILENAME
    assert agent_manifest.is_file()
    agent_manifest.write_text('["not-a-dict"]', encoding="utf-8")

    bad_agent_report = run_doctor(ide="cursor", scope="project", target=tmp_path)
    assert bad_agent_report.healthy is False
    assert bad_agent_report.ide_checks[0].status == "fail"
    assert "manifesto inválido" in bad_agent_report.ide_checks[0].detail


def test_doctor_detects_native_agent_defects_across_ides(tmp_path: Path) -> None:
    """Detecta falhas específicas por formato nativo (Codex sandbox, Kiro JSON, Claude disallowedTools, Antigravity judge skill)."""
    install_reforge_assets(
        ide=["codex", "kiro", "claude", "antigravity"],
        scope="project",
        target_root=tmp_path,
    )

    # 1. Remove sandbox_mode do TOML gerenciado do Codex.
    codex_toml = tmp_path / ".codex" / "agents" / "chesterton-sentinel.toml"
    codex_toml.write_text(
        codex_toml.read_text(encoding="utf-8").replace('sandbox_mode = "read-only"\n', ""),
        encoding="utf-8",
    )

    # 2. Corrompe JSON do agente do Kiro.
    kiro_json = tmp_path / ".kiro" / "agents" / "chesterton-sentinel.json"
    kiro_json.write_text("{invalid-json", encoding="utf-8")

    # 3. Remove disallowedTools do agente gerenciado do Claude Code.
    claude_md = tmp_path / ".claude" / "agents" / "chesterton-sentinel.md"
    claude_md.write_text(
        claude_md.read_text(encoding="utf-8").replace("disallowedTools: Write, Edit, MultiEdit\n", ""),
        encoding="utf-8",
    )

    # 4. Remove a skill de juiz do Antigravity (instalação parcial).
    ag_judge_skill = tmp_path / ".agent" / "skills" / "chesterton-sentinel" / "SKILL.md"
    ag_judge_skill.unlink()

    report = run_doctor(
        ide=["codex", "kiro", "claude", "antigravity"],
        scope="project",
        target=tmp_path,
    )
    assert report.healthy is False
    by_id = {c.check_id: c for c in report.ide_checks}
    assert by_id["ide_codex_project"].status == "fail"
    assert "sandbox_mode" in by_id["ide_codex_project"].detail
    assert by_id["ide_kiro_project"].status == "fail"
    assert "JSON inválido" in by_id["ide_kiro_project"].detail
    assert by_id["ide_claude_project"].status == "fail"
    assert "disallowedTools" in by_id["ide_claude_project"].detail
    assert by_id["ide_antigravity_project"].status == "fail"
    assert "1/2 judge skills" in by_id["ide_antigravity_project"].summary


def test_doctor_detects_broken_symlink_in_configured_ide(tmp_path: Path) -> None:
    """Symlink quebrado em uma IDE configurada falha healthy com mensagem de remediação."""
    skill_dir = tmp_path / ".cursor" / "skills"
    skill_dir.mkdir(parents=True)
    broken_link = skill_dir / "reforge-orchestrator"
    missing_target = tmp_path / "does-not-exist-canonical"
    try:
        os.symlink(missing_target, broken_link)
    except OSError:
        pytest.skip("Sistema operacional sem permissão de criação de symlink.")

    report = run_doctor(scope="project", target=tmp_path)
    assert report.healthy is False
    assert any(c.check_id == "ide_cursor_project" and c.status == "fail" for c in report.ide_checks)


def test_doctor_checks_repo_evidence_bundle_and_binary_gaps(tmp_path: Path) -> None:
    """Doctor valida integridade do evidence-bundle.yaml e emite dica opcional sobre GAPs binários."""
    repo_dir = tmp_path / "legacy-app"
    shutil.copytree(EXAMPLE_ORDER_RELEASE_DIR, repo_dir / ".reforge")

    # Simula arquivo de GAPs binários.
    gaps_path = repo_dir / ".reforge" / "discovery" / "unreadable-binaries-gaps.yaml"
    gaps_path.write_text("version: 1\nproject: legacy-app\nrules: []\n", encoding="utf-8")

    # Importa evidência válida e verifica healthy=True.
    src_file = tmp_path / "sample.sql"
    src_file.write_text("SELECT 1;\n", encoding="utf-8")
    import_evidence_to_bundle(repo_dir / ".reforge", src_file, source_kind="sql_static")

    ok_report = run_doctor(scope="project", target=repo_dir, repo=repo_dir)
    assert ok_report.healthy is True
    session_by_id = {c.check_id: c for c in ok_report.session_checks}
    assert session_by_id["session_evidence_bundle"].status == "ok"
    assert session_by_id["session_binary_gaps"].status == "warn"
    assert session_by_id["session_binary_gaps"].required is False

    # Adultera evidence-bundle.yaml -> doctor reprova healthy=False.
    bundle_path = repo_dir / ".reforge" / "discovery" / "evidence-bundle.yaml"
    bundle = read_yaml_file(bundle_path)
    bundle["records"][0]["summary"] = "Alterado sem recalcular evidence_id"
    write_yaml_file(bundle_path, bundle)

    bad_report = run_doctor(scope="project", target=repo_dir, repo=repo_dir)
    assert bad_report.healthy is False
    assert any(c.check_id == "session_evidence_bundle" and c.status == "fail" for c in bad_report.session_checks)


def test_cli_doctor_json_and_exit_codes(tmp_path: Path) -> None:
    """Valida a interface CLI `codesteer-reforge doctor --json` nos caminhos saudável e com falha."""
    ok_res = runner.invoke(app, ["doctor", "--target", str(tmp_path), "--json"])
    assert ok_res.exit_code == 0, ok_res.stdout
    ok_data = json.loads(ok_res.stdout)
    assert ok_data["healthy"] is True
    assert "optional_checks" in ok_data
    assert "required_checks" in ok_data

    fail_res = runner.invoke(
        app,
        ["doctor", "--ide", "claude", "--scope", "project", "--target", str(tmp_path), "--json"],
    )
    assert fail_res.exit_code == 1
    fail_data = json.loads(fail_res.stdout)
    assert fail_data["healthy"] is False
    assert len(fail_data["failing_checks"]) == 1
