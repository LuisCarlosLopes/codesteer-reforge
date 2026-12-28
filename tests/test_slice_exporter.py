"""Testes do exportador agnóstico de Thin Slices em codesteer_reforge/slice_exporter.py."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
import yaml

from codesteer_reforge.slice_exporter import (
    CONSTITUTION_END_MARKER,
    CONSTITUTION_START_MARKER,
    BundleExportReport,
    ExportPreconditionError,
    export_handoff_bundle,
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

    # Verifica presença de todos os artefatos v2 gerados deterministicamente no modo filtrado.
    expected_rel_files = [
        "constitution.md",
        "HANDOFF.md",
        "app-manifest.yaml",
        "blueprint/system-architecture.md",
        "blueprint/database/schema.sql",
        "blueprint/database/data-dictionary.md",
        "blueprint/database/data-lineage.md",
        "blueprint/ux/DESIGN.md",
        "blueprint/ux/navigation-and-shell.md",
        "blueprint/ux/prototype/index.html",
        "adrs/ADR-reforge-DIV-001.md",
        "adrs/ADR-reforge-DIV-002.md",
        "slices/execution-plan.yaml",
        "slices/001-order-release/SLICE.md",
        "slices/001-order-release/manifest.yaml",
        "slices/001-order-release/rule-subset.yaml",
        "slices/001-order-release/db-delta.sql",
        "slices/001-order-release/acceptance.feature",
        "slices/001-order-release/characterization-cases.yaml",
        "slices/001-order-release/contracts/001-order-release.openapi.yaml",
    ]
    for rel_path in expected_rel_files:
        full_path = handoff_root / rel_path
        assert full_path.is_file(), f"Artefato obrigatório ausente no handoff: {rel_path}"

    # Verifica ausência de duplicação do log completo de divergências em adrs/.
    assert not (handoff_root / "adrs/ADR-reforge-intended-divergence-log.md").exists()

    # Verifica conteúdo estrutural dos documentos principais e neutralidade de harness.
    constitution_text = (handoff_root / "constitution.md").read_text(encoding="utf-8")
    assert "# Constituição Pré-Existente do Projeto Alvo" in constitution_text
    assert "Manter cobertura de testes >= 85%." in constitution_text
    assert constitution_text.count(CONSTITUTION_START_MARKER) == 1
    assert constitution_text.count(CONSTITUTION_END_MARKER) == 1
    assert "Modern Task-First UX" in constitution_text

    handoff_text = (handoff_root / "HANDOFF.md").read_text(encoding="utf-8")
    assert "001-order-release" in handoff_text
    assert "squad" not in handoff_text.lower()

    slice_md_text = (handoff_root / "slices/001-order-release/SLICE.md").read_text(encoding="utf-8")
    assert "001-order-release" in slice_md_text
    assert "BR-001" in slice_md_text
    assert "SH-001" in slice_md_text
    assert "rule-subset.yaml" in slice_md_text
    assert "acceptance.feature" in slice_md_text
    assert "squad" not in slice_md_text.lower()

    manifest_yaml = yaml.safe_load(
        (handoff_root / "slices/001-order-release/manifest.yaml").read_text(encoding="utf-8")
    )
    assert manifest_yaml["id"] == "001-order-release"
    assert manifest_yaml["export_format"] == "generic"
    assert manifest_yaml["kind"] == "feature"
    assert manifest_yaml["status"] == "ready_for_implementation"
    assert "next_squad_stage" not in manifest_yaml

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
    assert (custom_target / "docs/modernization/HANDOFF.md").is_file()
    assert (custom_target / "docs/modernization/slices/001-order-release/SLICE.md").is_file()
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
    assert (mb_target / ".memory-bank/specs/001-order-release/SLICE.md").is_file()
    assert (mb_target / ".memory-bank/specs/001-order-release/HANDOFF.md").is_file()
    assert (mb_target / ".memory-bank/specs/001-order-release/manifest.yaml").is_file()

    mb_manifest = yaml.safe_load(
        (mb_target / ".memory-bank/specs/001-order-release/manifest.yaml").read_text(encoding="utf-8")
    )
    assert mb_manifest["export_format"] == "memory-bank"
    assert mb_manifest["artifacts"]["slice_guide"] == "SLICE.md"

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


# ---------------------------------------------------------------------------
# Testes v2: Compilador Determinístico Full-Application Zero-Pause (export_handoff_bundle)
# ---------------------------------------------------------------------------


def _prepare_v2_reforge_dossier(reforge_dir: Path, repo_root: Path) -> None:
    """Prepara um dossiê v2 completo SEM pasta .reforge/handoff/ para provar compilação 100% Python."""
    # Remove handoff/ para garantir que o compilador não depende de arquivos pré-gerados por LLM.
    handoff_dir = reforge_dir / "handoff"
    if handoff_dir.exists():
        shutil.rmtree(handoff_dir)

    # Enriquece rule-ledger.yaml com calculations, state_machines, actors_and_roles e integrations.
    ledger_path = reforge_dir / "discovery" / "rule-ledger.yaml"
    ledger = read_yaml_file(ledger_path)
    ledger["rules"][0]["statement"] = (
        "Pedidos cujo valor líquido total exceda o crédito disponível do cliente exigem aprovação "
        "explícita de papel MANAGER com auditoria completa e código ERR_MANAGER_APPROVAL_REQUIRED."
    )
    ledger["calculations"] = [
        {
            "id": "CALC-001",
            "rule_id": "SH-001",
            "name": "Margem Líquida do Pedido",
            "formula": "round(((net_total - cost_total - freight - commission) / net_total) * 100, 2)",
            "inputs": ["net_total", "cost_total", "freight", "commission"],
            "output_field": "net_margin_pct",
            "rounding_mode": "HALF_UP",
            "decimal_places": 2,
        }
    ]
    ledger["state_machines"] = [
        {
            "entity": "Order",
            "state_field": "status",
            "initial_state": "PENDING_RELEASE",
            "states": ["PENDING_RELEASE", "APPROVED", "REJECTED"],
            "transitions": [
                {
                    "from": "PENDING_RELEASE",
                    "to": "APPROVED",
                    "command": "ApproveOrder",
                    "allowed_roles": ["ANALYST", "MANAGER"],
                    "guard": "total <= available_credit OR role == MANAGER",
                    "rule_ids": ["BR-001", "BR-002"],
                },
                {
                    "from": "PENDING_RELEASE",
                    "to": "REJECTED",
                    "command": "RejectOrder",
                    "allowed_roles": ["ANALYST", "MANAGER"],
                },
            ],
        }
    ]
    ledger["actors_and_roles"] = [
        {
            "role": "ANALYST",
            "display_name": "Analista Comercial",
            "permissions": ["orders:read", "orders:approve_within_credit"],
        },
        {
            "role": "MANAGER",
            "display_name": "Gerente Comercial",
            "permissions": ["orders:read", "orders:approve_any", "orders:override_financial"],
        },
    ]
    ledger["integrations"] = [
        {
            "id": "INT-001",
            "name": "OrderApprovedOutbox",
            "direction": "outbound",
            "protocol": "event_outbox",
            "contract_summary": "Publica evento OrderApproved com snapshot de margem líquida.",
            "payload_fields": ["order_id", "approved_by_role", "net_margin_pct"],
        }
    ]
    write_yaml_file(ledger_path, ledger)

    # Cria discovery/data-catalog.yaml e reimagine/target-data-model.yaml.
    write_yaml_file(
        reforge_dir / "discovery" / "data-catalog.yaml",
        {
            "version": 1,
            "project": "legacy-b2b-erp",
            "sql_dialect": "postgresql",
            "tables": [
                {
                    "name": "tb_clientes",
                    "origin": {"source": "sql_ddl", "location": "db/schema.sql:1"},
                    "confidence": "CONFIRMED",
                    "columns": [
                        {"name": "id_cliente", "raw_type": "BIGINT", "nullable": False, "is_pk": True},
                        {"name": "vl_limite", "raw_type": "NUMERIC(14,2)", "precision": 14, "scale": 2, "nullable": False},
                    ],
                },
                {
                    "name": "tb_pedidos",
                    "origin": {"source": "sql_ddl", "location": "db/schema.sql:10"},
                    "confidence": "CONFIRMED",
                    "columns": [
                        {"name": "id_pedido", "raw_type": "BIGINT", "nullable": False, "is_pk": True},
                        {"name": "id_cliente", "raw_type": "BIGINT", "nullable": False},
                        {"name": "vl_liquido", "raw_type": "NUMERIC(14,2)", "precision": 14, "scale": 2, "nullable": False},
                    ],
                },
            ],
        },
    )

    write_yaml_file(
        reforge_dir / "reimagine" / "target-data-model.yaml",
        {
            "version": 1,
            "project": "legacy-b2b-erp",
            "sql_dialect": "postgresql",
            "tables": [
                {
                    "name": "customers",
                    "bounded_context": "credit",
                    "description": "Clientes B2B e limite disponível.",
                    "columns": [
                        {"name": "id", "logical_type": "bigint", "sql_type": "BIGINT", "nullable": False},
                        {
                            "name": "available_credit",
                            "logical_type": "decimal",
                            "sql_type": "NUMERIC(14,2)",
                            "precision": 14,
                            "scale": 2,
                            "nullable": False,
                        },
                    ],
                    "primary_key": ["id"],
                },
                {
                    "name": "orders",
                    "bounded_context": "order_release",
                    "description": "Pedidos na fila de liberação.",
                    "columns": [
                        {"name": "id", "logical_type": "bigint", "sql_type": "BIGINT", "nullable": False},
                        {"name": "customer_id", "logical_type": "bigint", "sql_type": "BIGINT", "nullable": False},
                        {
                            "name": "net_total",
                            "logical_type": "decimal",
                            "sql_type": "NUMERIC(14,2)",
                            "precision": 14,
                            "scale": 2,
                            "nullable": False,
                        },
                        {
                            "name": "net_margin_pct",
                            "logical_type": "decimal",
                            "sql_type": "NUMERIC(6,2)",
                            "precision": 6,
                            "scale": 2,
                            "nullable": False,
                            "default": 0,
                        },
                    ],
                    "primary_key": ["id"],
                    "foreign_keys": [
                        {
                            "name": "fk_orders_customer",
                            "columns": ["customer_id"],
                            "ref_table": "customers",
                            "ref_columns": ["id"],
                            "on_delete": "RESTRICT",
                        }
                    ],
                },
            ],
            "column_lineage": [
                {
                    "legacy_table": "tb_clientes",
                    "legacy_column": "id_cliente",
                    "verdict": "MAP_DIRECT",
                    "target_table": "customers",
                    "target_column": "id",
                    "rationale": "Preservada.",
                },
                {
                    "legacy_table": "tb_clientes",
                    "legacy_column": "vl_limite",
                    "verdict": "MAP_DIRECT",
                    "target_table": "customers",
                    "target_column": "available_credit",
                    "rationale": "Preservada.",
                },
                {
                    "legacy_table": "tb_pedidos",
                    "legacy_column": "id_pedido",
                    "verdict": "MAP_DIRECT",
                    "target_table": "orders",
                    "target_column": "id",
                    "rationale": "Preservada.",
                },
                {
                    "legacy_table": "tb_pedidos",
                    "legacy_column": "id_cliente",
                    "verdict": "MAP_DIRECT",
                    "target_table": "orders",
                    "target_column": "customer_id",
                    "rationale": "Preservada.",
                },
                {
                    "legacy_table": "tb_pedidos",
                    "legacy_column": "vl_liquido",
                    "verdict": "MAP_DIRECT",
                    "target_table": "orders",
                    "target_column": "net_total",
                    "rationale": "Preservada.",
                },
                {
                    "legacy_table": None,
                    "legacy_column": None,
                    "verdict": "NEW_FIELD",
                    "target_table": "orders",
                    "target_column": "net_margin_pct",
                    "intended_divergence_id": "DIV-002",
                    "rationale": "Margem líquida nativa.",
                },
            ],
            "seed_datasets": [
                {
                    "table": "customers",
                    "description": "Clientes de validação.",
                    "rows": [{"id": 1, "available_credit": 20000.0}],
                }
            ],
        },
    )

    # Adiciona contrato OpenAPI em reimagine/contracts/ e protótipo multi-arquivo.
    contracts_dir = reforge_dir / "reimagine" / "contracts"
    contracts_dir.mkdir(parents=True, exist_ok=True)
    (contracts_dir / "001-order-release.openapi.yaml").write_text(
        "openapi: 3.1.0\ninfo:\n  title: Order Release API\n  version: 1.0.0\npaths: {}\n",
        encoding="utf-8",
    )
    (reforge_dir / "reimagine" / "target-architecture.md").write_text(
        "# Arquitetura Alvo\n\nModular monolith com FastAPI + React + PostgreSQL.\n",
        encoding="utf-8",
    )

    # Atualiza ux-consolidation-map.yaml sem keyboard_shortcuts obrigatórios (opt-in vazio).
    ux_path = reforge_dir / "reimagine" / "ux-consolidation-map.yaml"
    ux = read_yaml_file(ux_path)
    ux["navigation_shell"] = "sidebar"
    ux["ux_profile"] = "modern-saas"
    ux["workspaces"][0]["route"] = "/orders/release"
    ux["workspaces"][0]["keyboard_shortcuts"] = []
    ux["workspaces"][0]["views"] = [
        {
            "id": "queue",
            "route": "/orders/release",
            "title": "Fila de Liberação",
            "purpose": "Analisar pedidos pendentes e aprovar com segurança.",
            "primary_actions": ["ApproveOrder", "OpenOverdueDrawer"],
        }
    ]
    write_yaml_file(ux_path, ux)

    # Protótipo multi-arquivo (index.html + tokens.css + components.css + app.js).
    proto_dir = reforge_dir / "prototype"
    (proto_dir / "tokens.css").write_text(":root { --color-bg: #ffffff; }\n", encoding="utf-8")
    (proto_dir / "components.css").write_text(".card { padding: 16px; }\n", encoding="utf-8")
    (proto_dir / "app.js").write_text("console.log('ready');\n", encoding="utf-8")

    # Cria verification/characterization-cases.yaml global.
    write_yaml_file(
        reforge_dir / "verification" / "characterization-cases.yaml",
        {
            "version": 1,
            "cases": [
                {
                    "id": "CHAR-001",
                    "rule_id": "SH-001",
                    "input": {"net_total": 19000.0, "cost_total": 12200.0, "freight": 850.0, "commission": 950.0},
                    "expected": {"net_margin_pct": 26.32},
                }
            ],
        },
    )

    # Cria reimagine/thin-slices.yaml v2 (000-foundation + 001-order-release).
    write_yaml_file(
        reforge_dir / "reimagine" / "thin-slices.yaml",
        {
            "version": 1,
            "project": "legacy-b2b-erp",
            "target_stack": {
                "profile": "fastapi-react-postgres",
                "backend": "FastAPI",
                "frontend": "React + TypeScript",
                "database": "PostgreSQL 16",
            },
            "slices": [
                {
                    "id": "000-foundation",
                    "order": 0,
                    "kind": "foundation",
                    "title": "Fundação, Schema Base e App Shell",
                    "bounded_context": "foundation",
                    "delivery_scope": "foundation",
                    "summary": "Inicializa schema SQL base, autenticação RBAC e App Shell.",
                    "dependencies": [],
                    "rule_ids": [],
                    "owned_tables": ["customers"],
                    "definition_of_done": [
                        "Schema SQL aplicado sem erros.",
                        "App Shell navegável e acessível (WCAG AA).",
                    ],
                },
                {
                    "id": "001-order-release",
                    "order": 1,
                    "kind": "feature",
                    "title": "Workspace de Liberação de Pedidos",
                    "bounded_context": "order_release",
                    "delivery_scope": "full_stack",
                    "summary": "Entrega fila consolidada de liberação com guardas de crédito e margem nativa.",
                    "dependencies": ["000-foundation"],
                    "workspace_ids": ["WS-001"],
                    "replaces_legacy_screens": ["SCR-001", "SCR-002", "SCR-003", "SCR-004", "SCR-005", "SCR-006"],
                    "rule_ids": ["BR-001", "BR-002", "SH-001"],
                    "retired_rule_ids": ["BR-003"],
                    "intended_divergence_ids": ["DIV-001", "DIV-002"],
                    "owned_tables": ["orders"],
                    "state_transitions": ["Order: PENDING_RELEASE -> APPROVED"],
                    "contracts": ["reimagine/contracts/001-order-release.openapi.yaml"],
                    "definition_of_done": [
                        "100% dos cenários de acceptance.feature verdes.",
                        "Casos de caracterização CHAR-001 passando.",
                    ],
                },
            ],
        },
    )

    # Inicializa state.json e aprova Gate 1 e Gate 2 (sem precisar de Gate 3!).
    trace.initialize_state(reforge_dir, "legacy-b2b-erp", repo_root, "default_atlas", False)
    trace.record_gate_approval(reforge_dir, gate="gate_1", approved_by="tech-lead")
    trace.record_gate_approval(reforge_dir, gate="gate_2", approved_by="product-owner")


def test_export_handoff_bundle_compiles_full_application_zero_pause_without_llm_handoff(
    isolated_order_release: Path,
    tmp_path: Path,
) -> None:
    """Compila 100% do bundle Full-Application em Python sem depender de .reforge/handoff/."""
    _prepare_v2_reforge_dossier(isolated_order_release, tmp_path)
    target_app = tmp_path / "modern-b2b-app"

    report = export_handoff_bundle(
        reforge_dir=isolated_order_release,
        target_project=target_app,
    )
    assert isinstance(report, BundleExportReport)
    assert report.slices_exported == ["000-foundation", "001-order-release"]
    assert report.state_completed is True

    # Estado avançou automaticamente de handoff -> completed sem exigir Gate 3.
    final_state = trace.load_state(isolated_order_release)
    assert final_state["current_phase"] == "completed"
    assert final_state["gates"]["gate_3"]["status"] == "pending"

    root = target_app / "reforge-handoff"
    expected_files = [
        "HANDOFF.md",
        "app-manifest.yaml",
        "constitution.md",
        "blueprint/system-architecture.md",
        "blueprint/database/schema.sql",
        "blueprint/database/data-dictionary.md",
        "blueprint/database/data-lineage.md",
        "blueprint/database/seed-data.yaml",
        "blueprint/ux/DESIGN.md",
        "blueprint/ux/navigation-and-shell.md",
        "blueprint/ux/prototype/index.html",
        "blueprint/ux/prototype/tokens.css",
        "blueprint/ux/prototype/components.css",
        "blueprint/ux/prototype/app.js",
        "blueprint/shared-contracts/auth-rbac.yaml",
        "blueprint/shared-contracts/domain-errors.yaml",
        "blueprint/shared-contracts/events.schema.json",
        "adrs/ADR-reforge-DIV-001.md",
        "adrs/ADR-reforge-DIV-002.md",
        "slices/execution-plan.yaml",
        "slices/000-foundation/SLICE.md",
        "slices/000-foundation/manifest.yaml",
        "slices/000-foundation/rule-subset.yaml",
        "slices/000-foundation/db-delta.sql",
        "slices/001-order-release/SLICE.md",
        "slices/001-order-release/manifest.yaml",
        "slices/001-order-release/rule-subset.yaml",
        "slices/001-order-release/db-delta.sql",
        "slices/001-order-release/contracts/001-order-release.openapi.yaml",
        "slices/001-order-release/acceptance.feature",
        "slices/001-order-release/characterization-cases.yaml",
    ]
    for rel in expected_files:
        assert (root / rel).is_file(), f"Artefato ausente no bundle v2: {rel}"

    # 1. ADRs splitados sem duplicar o log inteiro.
    assert not (root / "adrs/ADR-reforge-intended-divergence-log.md").exists()

    # 2. Protótipo não é duplicado dentro de cada slice.
    assert not (root / "slices/000-foundation/prototype").exists()
    assert not (root / "slices/001-order-release/prototype").exists()

    # 3. Constitution e HANDOFF.md não impõem j/k, F2, Ctrl+F ou @keyboard-ergonomics.
    constitution_text = (root / "constitution.md").read_text(encoding="utf-8")
    handoff_text = (root / "HANDOFF.md").read_text(encoding="utf-8")
    for forbidden in ("@keyboard-ergonomics", "j/k", "Ctrl+F"):
        assert forbidden not in constitution_text
        assert forbidden not in handoff_text
    assert "000-foundation" in handoff_text
    assert "001-order-release" in handoff_text

    # 4. app-manifest.yaml e execution-plan.yaml possuem contagens e DAG corretos.
    app_manifest = yaml.safe_load((root / "app-manifest.yaml").read_text(encoding="utf-8"))
    assert app_manifest["counts"]["target_tables_total"] == 2
    assert app_manifest["counts"]["slices_total"] == 2
    assert [s["id"] for s in app_manifest["execution_graph"]] == ["000-foundation", "001-order-release"]

    # 5. schema.sql e db-delta.sql contêm DDL correto e filtrado por tabela da fatia.
    schema_sql = (root / "blueprint/database/schema.sql").read_text(encoding="utf-8")
    assert "CREATE TABLE customers" in schema_sql
    assert "CREATE TABLE orders" in schema_sql
    foundation_delta = (root / "slices/000-foundation/db-delta.sql").read_text(encoding="utf-8")
    assert "CREATE TABLE customers" in foundation_delta
    assert "CREATE TABLE orders" not in foundation_delta
    order_delta = (root / "slices/001-order-release/db-delta.sql").read_text(encoding="utf-8")
    assert "CREATE TABLE orders" in order_delta
    assert "CREATE TABLE customers" not in order_delta

    # 6. rule-subset.yaml preserva statement e invariants completos (ZERO truncamento).
    rule_subset = yaml.safe_load(
        (root / "slices/001-order-release/rule-subset.yaml").read_text(encoding="utf-8")
    )
    br001 = next(r for r in rule_subset["active_rules"] if r["rule_id"] == "BR-001")
    assert "ERR_MANAGER_APPROVAL_REQUIRED" in br001["statement"]
    assert br001["invariants"]
    assert br001["target_surface"]
    assert br001["state_guard"]
    sh001 = next(r for r in rule_subset["active_rules"] if r["rule_id"] == "SH-001")
    assert sh001["calculations"][0]["id"] == "CALC-001"

    # 7. SLICE.md é limpo e enxuto (não embute OpenAPI nem Gherkin nem YAML inline duplicado).
    slice_md = (root / "slices/001-order-release/SLICE.md").read_text(encoding="utf-8")
    assert "openapi: 3.1.0" not in slice_md
    assert "Scenario:" not in slice_md
    assert "```gherkin" not in slice_md
    assert "rule-subset.yaml" in slice_md
    assert "db-delta.sql" in slice_md

    # 8. acceptance.feature contém os cenários das regras da fatia e shared contracts válidos.
    feature_text = (root / "slices/001-order-release/acceptance.feature").read_text(encoding="utf-8")
    assert "Bloquear operador comum acima do limite" in feature_text
    assert "Calcular margem liquida identica a planilha de referencia" in feature_text
    events_schema = json.loads(
        (root / "blueprint/shared-contracts/events.schema.json").read_text(encoding="utf-8")
    )
    defs = events_schema.get("$defs", {})
    assert "OrderApprovedPayload" in defs or "INT-001" in defs


def test_export_handoff_bundle_slice_filter_memory_bank_and_v2_export_slice_wrapper(
    isolated_order_release: Path,
    tmp_path: Path,
) -> None:
    """Valida slice_filter (sem concluir state), formato memory-bank e wrapper export_slice em v2."""
    _prepare_v2_reforge_dossier(isolated_order_release, tmp_path)

    # 1. slice_filter exporta apenas 1 fatia e NÃO marca state.json como completed.
    filtered_target = tmp_path / "filtered-app"
    filtered_report = export_handoff_bundle(
        reforge_dir=isolated_order_release,
        target_project=filtered_target,
        export_format="memory-bank",
        slice_filter="001-order-release",
    )
    assert filtered_report.slices_exported == ["001-order-release"]
    assert filtered_report.state_completed is False
    assert trace.load_state(isolated_order_release)["current_phase"] == "handoff"
    assert (filtered_target / ".memory-bank/specs/001-order-release/SLICE.md").is_file()
    assert (filtered_target / ".memory-bank/specs/001-order-release/HANDOFF.md").is_file()
    assert not (filtered_target / ".memory-bank/specs/000-foundation").exists()

    # 2. export_slice em dossiê v2 delega para o compilador v2 corretamente.
    wrapper_target = tmp_path / "wrapper-app"
    wrapper_report = export_slice(
        reforge_dir=isolated_order_release,
        slice_slug="001-order-release",
        target_project=wrapper_target,
    )
    assert wrapper_report.slice_slug == "001-order-release"
    assert (wrapper_report.slice_output_dir / "SLICE.md").is_file()
    assert (wrapper_target / "reforge-handoff/blueprint/database/schema.sql").is_file()


def test_export_handoff_bundle_blocks_path_traversal_slice_id_even_with_force_and_skip_checks(
    isolated_order_release: Path,
    tmp_path: Path,
) -> None:
    """Bloqueia id '../../evil' em thin-slices.yaml mesmo com force=True e skip_checks=True sem gravar fora."""
    _prepare_v2_reforge_dossier(isolated_order_release, tmp_path)

    thin_slices_path = isolated_order_release / "reimagine" / "thin-slices.yaml"
    thin_data = read_yaml_file(thin_slices_path)
    thin_data["slices"][1]["id"] = "../../evil"
    write_yaml_file(thin_slices_path, thin_data)

    target_app = tmp_path / "safe-workspace" / "target-app"
    target_app.mkdir(parents=True)

    with pytest.raises(ValueError, match="Identificador de fatia inválido"):
        export_handoff_bundle(
            reforge_dir=isolated_order_release,
            target_project=target_app,
            force=True,
            skip_checks=True,
        )

    assert not (tmp_path / "safe-workspace" / "evil").exists()
    assert not (target_app / "evil").exists()
    assert not (target_app / "reforge-handoff").exists()


def test_export_handoff_bundle_and_export_slice_block_invalid_module_and_slice_filter(
    isolated_order_release: Path,
    tmp_path: Path,
) -> None:
    """Bloqueia module='../escape' e slice_slug/slice_filter com travessia via API Python direta."""
    _prepare_v2_reforge_dossier(isolated_order_release, tmp_path)
    target_app = tmp_path / "module-escape-app"

    with pytest.raises(ValueError, match="Slug de módulo inválido"):
        export_handoff_bundle(
            reforge_dir=isolated_order_release,
            target_project=target_app,
            module="../escape",
            force=True,
            skip_checks=True,
        )

    with pytest.raises(ValueError, match="Slug de módulo inválido"):
        export_slice(
            reforge_dir=isolated_order_release,
            slice_slug="001-order-release",
            target_project=target_app,
            module="../escape",
            force=True,
            skip_checks=True,
        )

    with pytest.raises(ValueError, match="Identificador de fatia inválido"):
        export_handoff_bundle(
            reforge_dir=isolated_order_release,
            target_project=target_app,
            slice_filter="../../evil",
            force=True,
            skip_checks=True,
        )

    with pytest.raises(ValueError, match="Identificador de fatia inválido"):
        export_slice(
            reforge_dir=isolated_order_release,
            slice_slug="../../evil",
            target_project=target_app,
            force=True,
            skip_checks=True,
        )

    assert not (target_app / "reforge-handoff").exists()


def test_export_handoff_bundle_preserves_colliding_contract_basenames_and_sanitizes_fallback_ddl(
    isolated_order_release: Path,
    tmp_path: Path,
) -> None:
    """Evita colisão silenciosa de basename em contratos da mesma fatia e valida fallback DDL seguro."""
    from codesteer_reforge.slice_exporter import (
        _fallback_generate_target_schema_sql,
        _format_sql_default,
    )

    _prepare_v2_reforge_dossier(isolated_order_release, tmp_path)

    v1_dir = isolated_order_release / "reimagine" / "contracts" / "v1"
    v2_dir = isolated_order_release / "reimagine" / "contracts" / "v2"
    v1_dir.mkdir(parents=True, exist_ok=True)
    v2_dir.mkdir(parents=True, exist_ok=True)
    (v1_dir / "orders.openapi.yaml").write_text("openapi: 3.1.0\ninfo:\n  title: V1\n", encoding="utf-8")
    (v2_dir / "orders.openapi.yaml").write_text("openapi: 3.1.0\ninfo:\n  title: V2\n", encoding="utf-8")

    thin_slices_path = isolated_order_release / "reimagine" / "thin-slices.yaml"
    thin_data = read_yaml_file(thin_slices_path)
    thin_data["slices"][1]["contracts"] = [
        "reimagine/contracts/v1/orders.openapi.yaml",
        "reimagine/contracts/v2/orders.openapi.yaml",
    ]
    write_yaml_file(thin_slices_path, thin_data)

    target_app = tmp_path / "colliding-contracts-app"
    export_handoff_bundle(
        reforge_dir=isolated_order_release,
        target_project=target_app,
    )

    contracts_out = target_app / "reforge-handoff" / "slices" / "001-order-release" / "contracts"
    v1_out = contracts_out / "v1" / "orders.openapi.yaml"
    v2_out = contracts_out / "v2" / "orders.openapi.yaml"
    assert v1_out.is_file()
    assert v2_out.is_file()
    assert "title: V1" in v1_out.read_text(encoding="utf-8")
    assert "title: V2" in v2_out.read_text(encoding="utf-8")

    # Valida também o fallback interno de DDL contra injeção.
    assert _format_sql_default("'x'; DROP TABLE users; --'") == "'''x''; DROP TABLE users; --'''"
    assert _format_sql_default("now(); DROP TABLE users; --()") == "'now(); DROP TABLE users; --()'"
    fallback_ddl = _fallback_generate_target_schema_sql(
        {
            "project": "demo\nDROP TABLE users;",
            "sql_dialect": "postgresql",
            "tables": [
                {
                    "name": "items",
                    "description": "Itens\nDROP TABLE users;",
                    "columns": [
                        {
                            "name": "status",
                            "sql_type": "TEXT",
                            "nullable": False,
                            "default": "now(); DROP TABLE users; --()",
                        }
                    ],
                }
            ],
        }
    )
    for line in fallback_ddl.splitlines():
        assert not line.strip().upper().startswith("DROP TABLE")


