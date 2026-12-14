"""Testes do exportador agnóstico de Thin Slices em codesteer_reforge/slice_exporter.py."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from codesteer_reforge.slice_exporter import (
    CONSTITUTION_END_MARKER,
    CONSTITUTION_START_MARKER,
    ExportPreconditionError,
    export_slice,
)
from scripts import trace
from tests.conftest import read_yaml_file, write_yaml_file


def test_export_slice_generic_generates_complete_harness_agnostic_package_and_idempotent_constitution(
    isolated_order_release: Path,
    tmp_path: Path,
) -> None:
    """Exporta 001-order-release no formato padrão generic (reforge-handoff/) com merge idempotente."""
    target_app = tmp_path / "target-app"
    handoff_root = target_app / "reforge-handoff"
    handoff_root.mkdir(parents=True, exist_ok=True)

    # Pré-popula constitution.md existente no projeto alvo para validar merge idempotente.
    existing_constitution = (
        "# Constituição Pré-Existente do Projeto Alvo\n\n"
        "- Manter cobertura de testes >= 85%.\n"
    )
    (handoff_root / "constitution.md").write_text(existing_constitution, encoding="utf-8")

    first_report = export_slice(
        reforge_dir=isolated_order_release,
        slice_slug="001-order-release",
        target_project=target_app,
    )

    assert first_report.slice_slug == "001-order-release"
    assert first_report.export_format == "generic"
    assert first_report.output_dir == handoff_root.resolve()
    assert first_report.slice_output_dir == (handoff_root / "slices" / "001-order-release").resolve()

    # Verifica presença de todos os artefatos exigidos por docs/handoff-thin-slices.md.
    expected_rel_files = [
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
        "slices/001-order-release/DESIGN.md",
        "slices/001-order-release/rule-subset.yaml",
        "slices/001-order-release/acceptance.feature",
        "slices/001-order-release/characterization-cases.yaml",
        "slices/001-order-release/contracts/openapi.yaml",
        "slices/001-order-release/prototype/index.html",
    ]
    for rel_path in expected_rel_files:
        full_path = handoff_root / rel_path
        assert full_path.is_file(), f"Artefato obrigatório ausente no handoff: {rel_path}"

    # Verifica conteúdo estrutural dos documentos principais e neutralidade de harness.
    constitution_text = (handoff_root / "constitution.md").read_text(encoding="utf-8")
    assert "# Constituição Pré-Existente do Projeto Alvo" in constitution_text
    assert "Manter cobertura de testes >= 85%." in constitution_text
    assert constitution_text.count(CONSTITUTION_START_MARKER) == 1
    assert constitution_text.count(CONSTITUTION_END_MARKER) == 1
    assert "INV-001" in constitution_text

    handoff_text = (handoff_root / "slices/001-order-release/HANDOFF.md").read_text(encoding="utf-8")
    assert "001-order-release" in handoff_text
    assert "agnóstico de harness" in handoff_text
    assert "DESIGN.md" in handoff_text
    assert "squad" not in handoff_text.lower()

    prd_text = (handoff_root / "slices/001-order-release/prd.md").read_text(encoding="utf-8")
    assert "001-order-release" in prd_text
    assert "BR-001" in prd_text
    assert "SH-001" in prd_text

    spec_text = (handoff_root / "slices/001-order-release/spec.md").read_text(encoding="utf-8")
    assert "openapi.yaml" in spec_text
    assert "acceptance.feature" in spec_text
    assert "characterization-cases.yaml" in spec_text
    assert "squad" not in spec_text.lower()

    arch_text = (handoff_root / "slices/001-order-release/architecture.md").read_text(encoding="utf-8")
    assert "Order" in arch_text

    manifest_yaml = yaml.safe_load(
        (handoff_root / "slices/001-order-release/manifest.yaml").read_text(encoding="utf-8")
    )
    assert manifest_yaml["slug"] == "001-order-release"
    assert manifest_yaml["export_format"] == "generic"
    assert manifest_yaml["delivery_scope"] == "FEATURE"
    assert manifest_yaml["status"] == "ready_for_implementation"
    assert manifest_yaml["reforge_gates"]["gate_3"] == "pending_delivery"
    assert "next_squad_stage" not in manifest_yaml
    assert manifest_yaml["artifacts"]["handoff_guide"] == "slices/001-order-release/HANDOFF.md"
    assert manifest_yaml["artifacts"]["prd"] == "slices/001-order-release/prd.md"
    assert manifest_yaml["artifacts"]["design_system"] == "slices/001-order-release/DESIGN.md"

    # Reexecução deve ser 100% idempotente em constitution.md (sem duplicar marcadores/blocos).
    export_slice(
        reforge_dir=isolated_order_release,
        slice_slug="001-order-release",
        target_project=target_app,
    )
    constitution_after_second = (handoff_root / "constitution.md").read_text(encoding="utf-8")
    assert constitution_after_second == constitution_text
    assert constitution_after_second.count(CONSTITUTION_START_MARKER) == 1
    assert constitution_after_second.count(CONSTITUTION_END_MARKER) == 1


def test_export_slice_supports_custom_output_dir_and_optional_memory_bank_format(
    isolated_order_release: Path,
    tmp_path: Path,
) -> None:
    """Valida customização via output_dir e layout opcional --format memory-bank."""
    # 1. Diretório customizado para qualquer convenção do repositório/harness alvo.
    custom_target = tmp_path / "custom-harness-app"
    custom_report = export_slice(
        reforge_dir=isolated_order_release,
        slice_slug="001-order-release",
        target_project=custom_target,
        output_dir="docs/modernization",
    )
    assert custom_report.output_dir == (custom_target / "docs" / "modernization").resolve()
    assert (custom_target / "docs/modernization/constitution.md").is_file()
    assert (custom_target / "docs/modernization/slices/001-order-release/HANDOFF.md").is_file()
    assert (custom_target / "docs/modernization/slices/001-order-release/manifest.yaml").is_file()

    # 2. Layout opcional memory-bank (.memory-bank/specs/<slug>/).
    mb_target = tmp_path / "memory-bank-app"
    mb_report = export_slice(
        reforge_dir=isolated_order_release,
        slice_slug="001-order-release",
        target_project=mb_target,
        export_format="memory-bank",
    )
    assert mb_report.export_format == "memory-bank"
    assert mb_report.output_dir == (mb_target / ".memory-bank").resolve()
    assert mb_report.slice_output_dir == (mb_target / ".memory-bank/specs/001-order-release").resolve()
    assert (mb_target / ".memory-bank/specs/001-order-release/HANDOFF.md").is_file()
    assert (mb_target / ".memory-bank/specs/001-order-release/manifest.yaml").is_file()

    mb_manifest = yaml.safe_load(
        (mb_target / ".memory-bank/specs/001-order-release/manifest.yaml").read_text(encoding="utf-8")
    )
    assert mb_manifest["export_format"] == "memory-bank"
    assert mb_manifest["artifacts"]["spec"] == "specs/001-order-release/spec.md"

    # 3. Formato inválido deve falhar claramente.
    with pytest.raises(ValueError, match="Formato de exportação inválido"):
        export_slice(
            reforge_dir=isolated_order_release,
            slice_slug="001-order-release",
            target_project=tmp_path / "invalid-format-app",
            export_format="unknown-format",
        )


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
        export_slice(
            reforge_dir=isolated_order_release,
            slice_slug="001-order-release",
            target_project=target_app,
        )

    assert not (target_app / "reforge-handoff").exists()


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
        export_slice(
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
        export_slice(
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
        export_slice(
            reforge_dir=isolated_order_release,
            slice_slug="001-order-release",
            target_project=target_app,
        )


def test_export_slice_remains_backward_compatible_without_design_md(
    isolated_order_release: Path,
    tmp_path: Path,
) -> None:
    """Exporta normalmente dossiês v1 sem reimagine/DESIGN.md sem incluir design_system no manifesto."""
    design_doc = isolated_order_release / "reimagine" / "DESIGN.md"
    if design_doc.is_file():
        design_doc.unlink()

    target_app = tmp_path / "target-v1-compat"
    report = export_slice(
        reforge_dir=isolated_order_release,
        slice_slug="001-order-release",
        target_project=target_app,
    )
    assert not (report.slice_output_dir / "DESIGN.md").exists()
    manifest = yaml.safe_load((report.slice_output_dir / "manifest.yaml").read_text(encoding="utf-8"))
    assert "design_system" not in manifest["artifacts"]
