"""Testes determinísticos do comando doctor (prontidão, IDEs e ferramentas opcionais)."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from codesteer_reforge.cli import app
from codesteer_reforge.doctor import run_doctor
from codesteer_reforge.installer import install_reforge_assets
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


def test_doctor_explicit_ide_scope_detects_missing_and_validates_after_install(
    tmp_path: Path,
) -> None:
    """No escopo explícito (--ide), IDE ausente falha com remediação e passa após install."""
    before = run_doctor(ide="cursor,codex", scope="project", target=tmp_path)
    assert before.healthy is False
    assert before.scope_mode == "explicit"
    assert len(before.failing_checks) == 2
    assert any("codesteer-reforge install --ide cursor" in cmd for cmd in before.remediation_commands)

    install_reforge_assets(ide="cursor,codex", scope="project", target_root=tmp_path)

    after = run_doctor(ide="cursor,codex", scope="project", target=tmp_path)
    assert after.healthy is True
    assert all(check.status == "ok" for check in after.ide_checks)


def test_doctor_detects_broken_symlink_in_configured_ide(tmp_path: Path) -> None:
    """Symlink quebrado em uma IDE configurada falha healthy com mensagem de remediação."""
    skill_dir = tmp_path / ".cursor" / "skills"
    skill_dir.mkdir(parents=True)
    broken_link = skill_dir / "reforge-init"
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
