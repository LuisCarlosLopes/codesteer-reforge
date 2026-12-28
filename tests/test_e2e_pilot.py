"""Teste ponta-a-ponta (E2E) completo do pipeline CodeSteer Reforge v2 via CLI Typer."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from typer.testing import CliRunner

from codesteer_reforge.cli import app
from tests.conftest import (
    EXAMPLE_ORDER_RELEASE_DIR,
    populate_synthetic_legacy_repo,
    snapshot_directory_hashes,
)

runner = CliRunner()


def _copy_dir_contents(src: Path, dst: Path) -> None:
    """Copia arquivos de um subdiretório de artefatos para dentro de .reforge/."""
    dst.mkdir(parents=True, exist_ok=True)
    for item in src.iterdir():
        target = dst / item.name
        if item.is_dir():
            if target.exists():
                shutil.rmtree(target)
            shutil.copytree(item, target)
        else:
            shutil.copy2(item, target)


def test_e2e_pilot_modern_legacy_to_agnostic_handoff_with_strict_immutability(
    tmp_path: Path,
) -> None:
    """Executa todo o ciclo v2 init -> discovery -> reimagine -> verification -> handoff -> completed.

    Prova por hash SHA-256 antes e depois que 0 arquivos do repositório legado original foram
    criados, removidos ou modificados fora do diretório isolado `.reforge/`.
    """
    legacy_repo = populate_synthetic_legacy_repo(tmp_path / "legacy-b2b-erp")
    modern_target = tmp_path / "modern-b2b-erp"
    modern_target.mkdir()

    # 0. Snapshot SHA-256 de TODOS os arquivos do projeto legado antes de qualquer operação.
    legacy_snapshot_before = snapshot_directory_hashes(legacy_repo, exclude={".reforge"})
    assert len(legacy_snapshot_before) == 9  # 6 telas + 1 teste + approval.ts + sp_check_overdue.sql

    # 1. init --repo ... --write-inventory (gera legacy-screens.yaml, data-catalog.yaml e surface.json).
    res = runner.invoke(
        app,
        ["--no-update-check", "init", "--repo", str(legacy_repo), "--write-inventory", "--json"],
    )
    assert res.exit_code == 0, res.output
    init_payload = json.loads(res.stdout)
    assert init_payload["state"]["current_phase"] == "init"
    assert init_payload["screen_count"] == 6
    reforge_dir = Path(init_payload["reforge_dir"])
    assert reforge_dir == (legacy_repo / ".reforge").resolve()
    assert (reforge_dir / "discovery" / "legacy-screens.yaml").is_file()
    assert (reforge_dir / "discovery" / "data-catalog.yaml").is_file()
    assert (reforge_dir / "discovery" / "surface.json").is_file()

    # 2. status inicial
    res = runner.invoke(app, ["--no-update-check", "status", "--repo", str(legacy_repo), "--json"])
    assert res.exit_code == 0, res.output
    status_init = json.loads(res.stdout)
    assert status_init["initialized"] is True
    assert status_init["state"]["current_phase"] == "init"

    # 3. adapt (leitura somente-leitura)
    res = runner.invoke(app, ["--no-update-check", "adapt", "--repo", str(legacy_repo), "--json"])
    assert res.exit_code == 0, res.output
    adapt_payload = json.loads(res.stdout)
    assert adapt_payload["adapter"] == "default_atlas"
    assert adapt_payload["inventory"]["screen_count"] == 6

    # 4. Avança para discovery e popula artefatos refinados da Fase 1.
    res = runner.invoke(
        app,
        ["--no-update-check", "advance", "discovery", "--repo", str(legacy_repo), "--json"],
    )
    assert res.exit_code == 0, res.output
    shutil.copy2(
        EXAMPLE_ORDER_RELEASE_DIR / "discovery" / "rule-ledger.yaml",
        reforge_dir / "discovery" / "rule-ledger.yaml",
    )
    shutil.copy2(
        EXAMPLE_ORDER_RELEASE_DIR / "discovery" / "data-catalog.yaml",
        reforge_dir / "discovery" / "data-catalog.yaml",
    )

    # 5. check --phase discovery
    res = runner.invoke(
        app,
        ["--no-update-check", "check", "--repo", str(legacy_repo), "--phase", "discovery", "--json"],
    )
    assert res.exit_code == 0, res.output
    assert json.loads(res.stdout)["passed"] is True

    # 6. gate gate_1 -> verifica auto-avanço automático para `reimagine`.
    res = runner.invoke(
        app,
        [
            "--no-update-check",
            "gate",
            "gate_1",
            "--repo",
            str(legacy_repo),
            "--approved-by",
            "tech-lead-e2e",
            "--notes",
            "Discovery e catalogo de dados aprovados no piloto E2E",
            "--json",
        ],
    )
    assert res.exit_code == 0, res.output
    gate1_state = json.loads(res.stdout)
    assert gate1_state["gates"]["gate_1"]["approved"] is True
    assert gate1_state["current_phase"] == "reimagine"

    # 7. Popula Reimagine, gera scaffold do protótipo via CLI e valida prototype-check --strict.
    _copy_dir_contents(EXAMPLE_ORDER_RELEASE_DIR / "reimagine", reforge_dir / "reimagine")

    res = runner.invoke(
        app,
        [
            "--no-update-check",
            "scaffold-prototype",
            "--repo",
            str(legacy_repo),
            "--overwrite",
            "--json",
        ],
    )
    assert res.exit_code == 0, res.output
    scaffold_payload = json.loads(res.stdout)
    assert len(scaffold_payload["written_files"]) == 5

    res = runner.invoke(
        app,
        ["--no-update-check", "prototype-check", str(legacy_repo), "--strict", "--json"],
    )
    assert res.exit_code == 0, res.output
    assert json.loads(res.stdout)["passed"] is True

    # Enriquecimento com o protótipo interativo completo do exemplo de referência + revalidação --strict.
    _copy_dir_contents(EXAMPLE_ORDER_RELEASE_DIR / "prototype", reforge_dir / "prototype")
    res = runner.invoke(
        app,
        ["--no-update-check", "prototype-check", str(legacy_repo), "--strict", "--json"],
    )
    assert res.exit_code == 0, res.output
    proto_payload = json.loads(res.stdout)
    assert proto_payload["passed"] is True
    assert proto_payload["errors"] == []
    assert proto_payload["warnings"] == []

    # 8. klm --fail-on-regression --min-reduction 30
    res = runner.invoke(
        app,
        [
            "--no-update-check",
            "klm",
            str(legacy_repo),
            "--fail-on-regression",
            "--min-reduction",
            "30",
            "--json",
        ],
    )
    assert res.exit_code == 0, res.output
    klm_payload = json.loads(res.stdout)
    assert klm_payload["has_regression"] is False
    assert klm_payload["meets_min_reduction"] is True
    assert klm_payload["totals"]["time_reduction_pct"] >= 30.0

    # 9. check --phase reimagine -> advance verification
    res = runner.invoke(
        app,
        ["--no-update-check", "check", "--repo", str(legacy_repo), "--phase", "reimagine", "--json"],
    )
    assert res.exit_code == 0, res.output
    assert json.loads(res.stdout)["passed"] is True

    res = runner.invoke(
        app,
        ["--no-update-check", "advance", "verification", "--repo", str(legacy_repo), "--json"],
    )
    assert res.exit_code == 0, res.output
    assert json.loads(res.stdout)["current_phase"] == "verification"

    # 10. Popula oráculos de paridade e registra pareceres dos 2 juízes via `record-judgement`.
    shutil.copy2(
        EXAMPLE_ORDER_RELEASE_DIR / "verification" / "parity-matrix.yaml",
        reforge_dir / "verification" / "parity-matrix.yaml",
    )
    shutil.copy2(
        EXAMPLE_ORDER_RELEASE_DIR / "verification" / "characterization-cases.yaml",
        reforge_dir / "verification" / "characterization-cases.yaml",
    )
    _copy_dir_contents(
        EXAMPLE_ORDER_RELEASE_DIR / "verification" / "parity-tests",
        reforge_dir / "verification" / "parity-tests",
    )

    res_chesterton = runner.invoke(
        app,
        [
            "--no-update-check",
            "record-judgement",
            "--repo",
            str(legacy_repo),
            "--judge",
            "chesterton-sentinel",
            "--file",
            str(EXAMPLE_ORDER_RELEASE_DIR / "verification" / "chesterton-judgement.md"),
            "--json",
        ],
    )
    assert res_chesterton.exit_code == 0, res_chesterton.output
    assert json.loads(res_chesterton.stdout)["verdict"] == "PASS"

    res_ux = runner.invoke(
        app,
        [
            "--no-update-check",
            "record-judgement",
            "--repo",
            str(legacy_repo),
            "--judge",
            "ux-quality-judge",
            "--file",
            str(EXAMPLE_ORDER_RELEASE_DIR / "verification" / "ux-judgement.md"),
            "--json",
        ],
    )
    assert res_ux.exit_code == 0, res_ux.output
    assert json.loads(res_ux.stdout)["verdict"] == "PASS"

    # check --phase all e --phase handoff
    for phase_name in ("all", "handoff"):
        res = runner.invoke(
            app,
            ["--no-update-check", "check", "--repo", str(legacy_repo), "--phase", phase_name, "--json"],
        )
        assert res.exit_code == 0, res.output
        assert json.loads(res.stdout)["passed"] is True

    # 11. gate gate_2 -> verifica auto-avanço automático para `handoff`.
    res = runner.invoke(
        app,
        [
            "--no-update-check",
            "gate",
            "gate_2",
            "--repo",
            str(legacy_repo),
            "--approved-by",
            "product-owner-e2e",
            "--notes",
            "Prototipo multi-view, banco alvo, KLM e juizes aprovados",
            "--json",
        ],
    )
    assert res.exit_code == 0, res.output
    gate2_state = json.loads(res.stdout)
    assert gate2_state["gates"]["gate_2"]["approved"] is True
    assert gate2_state["current_phase"] == "handoff"

    # 12. export SEM --slice (Full-Application Zero-Pause!) -> conclui automaticamente state.json.
    res = runner.invoke(
        app,
        [
            "--no-update-check",
            "export",
            "--repo",
            str(legacy_repo),
            "--target",
            str(modern_target),
            "--json",
        ],
    )
    assert res.exit_code == 0, res.output
    export_payload = json.loads(res.stdout)
    assert export_payload["export_format"] == "generic"
    assert export_payload["slices_exported"] == ["000-foundation", "001-order-release"]
    assert export_payload["state_completed"] is True
    assert export_payload["written_count"] >= 20

    # 13. Verifica status == completed SEM exigir gate_3.
    res = runner.invoke(app, ["--no-update-check", "status", "--repo", str(legacy_repo), "--json"])
    assert res.exit_code == 0, res.output
    final_status = json.loads(res.stdout)
    assert final_status["state"]["current_phase"] == "completed"
    assert final_status["state"]["gates"]["gate_3"]["approved"] is False
    assert all(final_status["artifacts"].values())

    # 14. Verifica integridade completa da trilha trace.jsonl.
    trace_lines = [
        json.loads(line)
        for line in (reforge_dir / "trace.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    event_types = [ev["event_type"] for ev in trace_lines]
    assert "session_initialized" in event_types
    assert "gate_decision" in event_types
    assert "judgement_recorded" in event_types
    assert "bundle_exported" in event_types
    assert "phase_advanced" in event_types
    assert all(ev.get("timestamp") for ev in trace_lines)
    assert any(
        art.get("sha256") and len(art["sha256"]) == 64
        for ev in trace_lines
        for art in ev.get("artifacts", [])
    )

    # 15. Verifica todos os artefatos do Full-Application Handoff Zero-Pause em modern-b2b-erp/reforge-handoff/.
    handoff_dir = modern_target / "reforge-handoff"
    for rel_file in (
        "HANDOFF.md",
        "app-manifest.yaml",
        "constitution.md",
        "blueprint/database/schema.sql",
        "blueprint/database/data-dictionary.md",
        "blueprint/database/data-lineage.md",
        "blueprint/ux/prototype/index.html",
        "blueprint/shared-contracts/auth-rbac.yaml",
        "adrs/ADR-reforge-DIV-001.md",
        "adrs/ADR-reforge-DIV-002.md",
        "slices/execution-plan.yaml",
        "slices/000-foundation/SLICE.md",
        "slices/001-order-release/SLICE.md",
        "slices/001-order-release/rule-subset.yaml",
        "slices/001-order-release/db-delta.sql",
        "slices/001-order-release/acceptance.feature",
        "slices/001-order-release/characterization-cases.yaml",
    ):
        assert (handoff_dir / rel_file).is_file(), f"Artefato ausente em modern-b2b-erp/reforge-handoff/{rel_file}"

    # Split limpo de ADRs por DIV-NNN sem duplicar o log inteiro.
    assert not (handoff_dir / "adrs" / "ADR-reforge-intended-divergence-log.md").exists()

    # 16. PROVA FINAL DE IMUTABILIDADE ABSOLUTA (P3):
    # Nenhum arquivo do repositório legado original foi criado, removido ou alterado fora de .reforge/.
    legacy_snapshot_after = snapshot_directory_hashes(legacy_repo, exclude={".reforge"})
    assert legacy_snapshot_after == legacy_snapshot_before
