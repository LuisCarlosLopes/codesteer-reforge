"""Testes do exportador de Thin Slices para .memory-bank/ em codesteer_reforge/squad_exporter.py."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from codesteer_reforge.squad_exporter import (
    CONSTITUTION_END_MARKER,
    CONSTITUTION_START_MARKER,
    ExportPreconditionError,
    export_slice_to_squad,
)
from scripts import trace
from tests.conftest import read_yaml_file, write_yaml_file


def test_export_slice_generates_complete_squad_memory_bank_and_idempotent_constitution(
    isolated_order_release: Path,
    tmp_path: Path,
) -> None:
    """Exporta 001-order-release e valida todos os artefatos e merge idempotente de constitution.md."""
    target_app = tmp_path / "target-app"
    memory_bank = target_app / ".memory-bank"
    memory_bank.mkdir(parents=True, exist_ok=True)

    # Pré-popula constitution.md existente no projeto alvo para validar merge idempotente.
    existing_constitution = (
        "# Constituição Pré-Existente do Projeto Alvo\n\n"
        "- Manter cobertura de testes >= 85%.\n"
    )
    (memory_bank / "constitution.md").write_text(existing_constitution, encoding="utf-8")

    first_report = export_slice_to_squad(
        reforge_dir=isolated_order_release,
        slice_slug="001-order-release",
        target_project=target_app,
    )

    assert first_report.slice_slug == "001-order-release"
    assert first_report.target_memory_bank == memory_bank.resolve()

    # Verifica presença de todos os artefatos exigidos por docs/integracao-squad-ai.md.
    expected_rel_files = [
        "constitution.md",
        "adrs/ADR-reforge-intended-divergence-log.md",
        "adrs/ADR-reforge-DIV-001.md",
        "adrs/ADR-reforge-DIV-002.md",
        "specs/001-order-release/prd.md",
        "specs/001-order-release/spec.md",
        "specs/001-order-release/architecture.md",
        "specs/001-order-release/workspace-spec.md",
        "specs/001-order-release/state.yaml",
        "specs/001-order-release/acceptance.feature",
        "specs/001-order-release/characterization-cases.yaml",
        "specs/001-order-release/contracts/openapi.yaml",
        "specs/001-order-release/prototype/index.html",
    ]
    for rel_path in expected_rel_files:
        full_path = memory_bank / rel_path
        assert full_path.is_file(), f"Artefato obrigatório ausente no handoff: {rel_path}"

    # Verifica conteúdo estrutural dos documentos principais.
    constitution_text = (memory_bank / "constitution.md").read_text(encoding="utf-8")
    assert "# Constituição Pré-Existente do Projeto Alvo" in constitution_text
    assert "Manter cobertura de testes >= 85%." in constitution_text
    assert constitution_text.count(CONSTITUTION_START_MARKER) == 1
    assert constitution_text.count(CONSTITUTION_END_MARKER) == 1
    assert "INV-001" in constitution_text

    prd_text = (memory_bank / "specs/001-order-release/prd.md").read_text(encoding="utf-8")
    assert "001-order-release" in prd_text
    assert "BR-001" in prd_text
    assert "SH-001" in prd_text

    spec_text = (memory_bank / "specs/001-order-release/spec.md").read_text(encoding="utf-8")
    assert "openapi.yaml" in spec_text
    assert "acceptance.feature" in spec_text
    assert "characterization-cases.yaml" in spec_text

    arch_text = (memory_bank / "specs/001-order-release/architecture.md").read_text(encoding="utf-8")
    assert "Order" in arch_text

    state_yaml = yaml.safe_load(
        (memory_bank / "specs/001-order-release/state.yaml").read_text(encoding="utf-8")
    )
    assert state_yaml["slug"] == "001-order-release"
    assert state_yaml["next_squad_stage"] == "planner"

    # Reexecução deve ser 100% idempotente em constitution.md (sem duplicar marcadores/blocos).
    export_slice_to_squad(
        reforge_dir=isolated_order_release,
        slice_slug="001-order-release",
        target_project=target_app,
    )
    constitution_after_second = (memory_bank / "constitution.md").read_text(encoding="utf-8")
    assert constitution_after_second == constitution_text
    assert constitution_after_second.count(CONSTITUTION_START_MARKER) == 1
    assert constitution_after_second.count(CONSTITUTION_END_MARKER) == 1


def test_export_blocks_when_state_json_has_unapproved_gate_2(
    isolated_order_release: Path,
    tmp_path: Path,
) -> None:
    """Bloqueia exportação quando state.json existe com gate_2 ainda não aprovado."""
    trace.initialize_state(
        reforge_dir=isolated_order_release,
        project="legacy-b2b-erp",
        repo_path=tmp_path,
        adapter_name="default_atlas",
        atlas_indexed=False,
    )

    target_app = tmp_path / "target-blocked-gate2"
    with pytest.raises(ExportPreconditionError, match="Gate 2"):
        export_slice_to_squad(
            reforge_dir=isolated_order_release,
            slice_slug="001-order-release",
            target_project=target_app,
        )

    assert not (target_app / ".memory-bank").exists()


def test_export_blocks_when_ledger_check_fails(
    isolated_order_release: Path,
    tmp_path: Path,
) -> None:
    """Bloqueia exportação quando ledger_check acusa erro de invariante."""
    parity_path = isolated_order_release / "verification" / "parity-matrix.yaml"
    parity = read_yaml_file(parity_path)
    parity["coverage"] = [c for c in parity["coverage"] if c["rule_id"] != "BR-001"]
    write_yaml_file(parity_path, parity)

    target_app = tmp_path / "target-blocked-ledger"
    with pytest.raises(ExportPreconditionError, match="MISSING_PARITY_COVERAGE"):
        export_slice_to_squad(
            reforge_dir=isolated_order_release,
            slice_slug="001-order-release",
            target_project=target_app,
        )


def test_export_blocks_when_chesterton_judgement_has_block_verdict(
    isolated_order_release: Path,
    tmp_path: Path,
) -> None:
    """Bloqueia exportação quando chesterton-judgement.md emite veredito BLOCK."""
    judge_path = isolated_order_release / "verification" / "chesterton-judgement.md"
    judge_path.write_text("# Chesterton Sentinel\n\n- **Veredito:** `BLOCK`\n", encoding="utf-8")

    target_app = tmp_path / "target-blocked-judge"
    with pytest.raises(ExportPreconditionError, match="chesterton-judgement.md"):
        export_slice_to_squad(
            reforge_dir=isolated_order_release,
            slice_slug="001-order-release",
            target_project=target_app,
        )


def test_export_blocks_when_chesterton_uses_canonical_veredito_final_block(
    isolated_order_release: Path,
    tmp_path: Path,
) -> None:
    """Bloqueia exportação quando chesterton-judgement.md usa o template `- **Veredito Final:** `BLOCK``."""
    judge_path = isolated_order_release / "verification" / "chesterton-judgement.md"
    original = judge_path.read_text(encoding="utf-8")
    blocked = original.replace("- **Veredito Final:** `PASS`", "- **Veredito Final:** `BLOCK`")
    assert "- **Veredito Final:** `BLOCK`" in blocked
    judge_path.write_text(blocked, encoding="utf-8")

    target_app = tmp_path / "target-blocked-canonical-judge"
    with pytest.raises(ExportPreconditionError, match="chesterton-judgement.md"):
        export_slice_to_squad(
            reforge_dir=isolated_order_release,
            slice_slug="001-order-release",
            target_project=target_app,
        )
