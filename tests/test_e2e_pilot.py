"""Teste ponta-a-ponta (E2E) completo do pipeline CodeSteer Reforge via CLI Typer."""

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
    """Executa todo o ciclo init -> discovery -> reimagine -> verification -> handoff -> completed.

    Prova por hash SHA-256 antes e depois que 0 arquivos do repositório legado original foram
    criados, removidos ou modificados fora do diretório isolado `.reforge/`.
    """
    legacy_repo = populate_synthetic_legacy_repo(tmp_path / "legacy-b2b-erp")
    modern_target = tmp_path / "modern-b2b-erp"
    modern_target.mkdir()

    # 0. Snapshot SHA-256 de TODOS os arquivos do projeto legado antes de qualquer operação.
    legacy_snapshot_before = snapshot_directory_hashes(legacy_repo, exclude={".reforge"})
    assert len(legacy_snapshot_before) == 9  # 6 telas + 1 teste + approval.ts + sp_check_overdue.sql

    # 1. init --repo ... --write-inventory
    res = runner.invoke(
        app,
        ["init", "--repo", str(legacy_repo), "--write-inventory", "--json"],
    )
    assert res.exit_code == 0, res.output
    init_payload = json.loads(res.stdout)
    assert init_payload["state"]["current_phase"] == "init"
    assert init_payload["screen_count"] == 6
    reforge_dir = Path(init_payload["reforge_dir"])
    assert reforge_dir == (legacy_repo / ".reforge").resolve()
    assert (reforge_dir / "discovery" / "legacy-screens.yaml").is_file()

    # 2. status inicial
    res = runner.invoke(app, ["status", "--repo", str(legacy_repo), "--json"])
    assert res.exit_code == 0, res.output
    status_init = json.loads(res.stdout)
    assert status_init["initialized"] is True
    assert status_init["state"]["current_phase"] == "init"

    # 3. adapt (leitura somente-leitura)
    res = runner.invoke(app, ["adapt", "--repo", str(legacy_repo), "--json"])
    assert res.exit_code == 0, res.output
    adapt_payload = json.loads(res.stdout)
    assert adapt_payload["adapter"] == "default_atlas"
    assert adapt_payload["inventory"]["screen_count"] == 6

    # 4. Avança para discovery e popula artefatos da Fase 1 (preservando legacy-screens.yaml gerado).
    res = runner.invoke(app, ["advance", "discovery", "--repo", str(legacy_repo), "--json"])
    assert res.exit_code == 0, res.output
    shutil.copy2(
        EXAMPLE_ORDER_RELEASE_DIR / "discovery" / "rule-ledger.yaml",
        reforge_dir / "discovery" / "rule-ledger.yaml",
    )
    shutil.copy2(
        EXAMPLE_ORDER_RELEASE_DIR / "discovery" / "invariants.yaml",
        reforge_dir / "discovery" / "invariants.yaml",
    )

    # 5. check --phase discovery
    res = runner.invoke(
        app,
        ["check", "--repo", str(legacy_repo), "--phase", "discovery", "--json"],
    )
    assert res.exit_code == 0, res.output
    assert json.loads(res.stdout)["passed"] is True

    # 6. gate gate_1 -> advance reimagine
    res = runner.invoke(
        app,
        [
            "gate",
            "gate_1",
            "--repo",
            str(legacy_repo),
            "--approved-by",
            "tech-lead-e2e",
            "--notes",
            "Discovery aprovado no piloto E2E",
            "--json",
        ],
    )
    assert res.exit_code == 0, res.output
    assert json.loads(res.stdout)["gates"]["gate_1"]["approved"] is True

    res = runner.invoke(app, ["advance", "reimagine", "--repo", str(legacy_repo), "--json"])
    assert res.exit_code == 0, res.output
    assert json.loads(res.stdout)["current_phase"] == "reimagine"

    # 7. Popula Reimagine + Protótipo clicável.
    _copy_dir_contents(EXAMPLE_ORDER_RELEASE_DIR / "reimagine", reforge_dir / "reimagine")
    _copy_dir_contents(EXAMPLE_ORDER_RELEASE_DIR / "prototype", reforge_dir / "prototype")

    # 8. klm --fail-on-regression --min-reduction 30
    res = runner.invoke(
        app,
        [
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
    assert klm_payload["totals"]["time_reduction_pct"] == 81.8

    # 9. check --phase reimagine -> advance verification
    res = runner.invoke(
        app,
        ["check", "--repo", str(legacy_repo), "--phase", "reimagine", "--json"],
    )
    assert res.exit_code == 0, res.output
    assert json.loads(res.stdout)["passed"] is True

    res = runner.invoke(app, ["advance", "verification", "--repo", str(legacy_repo), "--json"])
    assert res.exit_code == 0, res.output
    assert json.loads(res.stdout)["current_phase"] == "verification"

    # 10. Popula Verification -> check --phase all -> gate gate_2 -> advance handoff
    _copy_dir_contents(EXAMPLE_ORDER_RELEASE_DIR / "verification", reforge_dir / "verification")

    res = runner.invoke(
        app,
        ["check", "--repo", str(legacy_repo), "--phase", "all", "--json"],
    )
    assert res.exit_code == 0, res.output
    assert json.loads(res.stdout)["passed"] is True

    res = runner.invoke(
        app,
        [
            "gate",
            "gate_2",
            "--repo",
            str(legacy_repo),
            "--approved-by",
            "product-owner-e2e",
            "--notes",
            "Prototipo, KLM e juizes aprovados",
            "--json",
        ],
    )
    assert res.exit_code == 0, res.output
    assert json.loads(res.stdout)["gates"]["gate_2"]["approved"] is True

    res = runner.invoke(app, ["advance", "handoff", "--repo", str(legacy_repo), "--json"])
    assert res.exit_code == 0, res.output
    assert json.loads(res.stdout)["current_phase"] == "handoff"

    # 11. Popula artefatos de handoff da fatia 001-order-release e exporta para modern-b2b-erp.
    _copy_dir_contents(EXAMPLE_ORDER_RELEASE_DIR / "handoff", reforge_dir / "handoff")

    res = runner.invoke(
        app,
        [
            "export",
            "--repo",
            str(legacy_repo),
            "--slice",
            "001-order-release",
            "--target",
            str(modern_target),
            "--json",
        ],
    )
    assert res.exit_code == 0, res.output
    export_payload = json.loads(res.stdout)
    assert export_payload["slice_slug"] == "001-order-release"
    assert export_payload["export_format"] == "generic"
    assert export_payload["written_count"] >= 13

    # 12. gate gate_3 --slice 001-order-release -> advance completed -> status --json
    res = runner.invoke(
        app,
        [
            "gate",
            "gate_3",
            "--repo",
            str(legacy_repo),
            "--slice",
            "001-order-release",
            "--approved-by",
            "qa-engineer-e2e",
            "--notes",
            "Outcome parity validada na fatia 001",
            "--json",
        ],
    )
    assert res.exit_code == 0, res.output
    assert json.loads(res.stdout)["gates"]["gate_3"]["slices"]["001-order-release"]["approved"] is True

    res = runner.invoke(app, ["advance", "completed", "--repo", str(legacy_repo), "--json"])
    assert res.exit_code == 0, res.output
    assert json.loads(res.stdout)["current_phase"] == "completed"

    res = runner.invoke(app, ["status", "--repo", str(legacy_repo), "--json"])
    assert res.exit_code == 0, res.output
    final_status = json.loads(res.stdout)
    assert final_status["state"]["current_phase"] == "completed"
    assert all(final_status["artifacts"].values())

    # 13. Verifica integridade completa da trilha trace.jsonl.
    trace_lines = [
        json.loads(line)
        for line in (reforge_dir / "trace.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    event_types = [ev["event_type"] for ev in trace_lines]
    assert "session_initialized" in event_types
    assert "gate_decision" in event_types
    assert "phase_advanced" in event_types
    assert "slice_exported" in event_types
    assert all(ev.get("timestamp") for ev in trace_lines)
    assert any(
        art.get("sha256") and len(art["sha256"]) == 64
        for ev in trace_lines
        for art in ev.get("artifacts", [])
    )

    # 14. Verifica artefatos exportados em modern-b2b-erp/reforge-handoff/.
    handoff_dir = modern_target / "reforge-handoff"
    for rel_file in (
        "constitution.md",
        "adrs/ADR-reforge-intended-divergence-log.md",
        "adrs/ADR-reforge-DIV-001.md",
        "adrs/ADR-reforge-DIV-002.md",
        "slices/001-order-release/HANDOFF.md",
        "slices/001-order-release/manifest.yaml",
        "slices/001-order-release/prd.md",
        "slices/001-order-release/spec.md",
        "slices/001-order-release/architecture.md",
        "slices/001-order-release/workspace-spec.md",
        "slices/001-order-release/rule-subset.yaml",
        "slices/001-order-release/acceptance.feature",
        "slices/001-order-release/prototype/index.html",
    ):
        assert (handoff_dir / rel_file).is_file(), f"Artefato ausente em modern-b2b-erp/reforge-handoff/{rel_file}"

    # 15. PROVA FINAL DE IMUTABILIDADE ABSOLUTA (P3):
    # Nenhum arquivo do repositório legado original foi criado, removido ou alterado fora de .reforge/.
    legacy_snapshot_after = snapshot_directory_hashes(legacy_repo, exclude={".reforge"})
    assert legacy_snapshot_after == legacy_snapshot_before
