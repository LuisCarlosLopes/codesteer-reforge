"""Testes do validador determinístico de schemas e 5 invariantes em scripts/ledger_check.py."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts import ledger_check
from tests.conftest import EXAMPLE_ORDER_RELEASE_DIR, read_yaml_file, write_yaml_file


def _error_codes(report: ledger_check.LedgerCheckReport) -> set[str]:
    """Extrai o conjunto de códigos de erro de um LedgerCheckReport."""
    return {issue.code for issue in report.errors}


def _warning_codes(report: ledger_check.LedgerCheckReport) -> set[str]:
    """Extrai o conjunto de códigos de aviso de um LedgerCheckReport."""
    return {issue.code for issue in report.warnings}


def test_example_order_release_passes_100_percent_phase_all(capsys: pytest.CaptureFixture[str]) -> None:
    """Valida que examples/order-release-reforge/ passa 100% em --phase all via API e CLI."""
    report = ledger_check.check_reforge_dir(EXAMPLE_ORDER_RELEASE_DIR, phase="all")
    assert report.passed is True
    assert report.errors == []
    assert report.warnings == []
    assert report.summary["rules_total"] == 4
    assert report.summary["decisions_total"] == 4
    assert report.summary["workspaces_total"] == 1
    assert report.summary["parity_entries_total"] == 3
    assert report.summary["divergences_referenced"] == ["DIV-001", "DIV-002"]

    rc = ledger_check.main([str(EXAMPLE_ORDER_RELEASE_DIR), "--phase", "all", "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["passed"] is True


# ---------------------------------------------------------------------------
# Invariante 1: Cobertura de decisão 100% (sem órfãs, sem duplicatas)
# ---------------------------------------------------------------------------


def test_invariant_1_undecided_rule_blocks(isolated_order_release: Path) -> None:
    """Bloqueia com UNDECIDED_RULE quando regra do ledger não tem decisão em rule-decisions.yaml."""
    decisions_path = isolated_order_release / "reimagine" / "rule-decisions.yaml"
    data = read_yaml_file(decisions_path)
    data["decisions"] = [d for d in data["decisions"] if d["rule_id"] != "BR-003"]
    write_yaml_file(decisions_path, data)

    report = ledger_check.check_reforge_dir(isolated_order_release, phase="reimagine")
    assert report.passed is False
    assert "UNDECIDED_RULE" in _error_codes(report)


def test_invariant_1_duplicate_rule_and_decision_ids_block(isolated_order_release: Path) -> None:
    """Bloqueia com DUPLICATE_RULE_ID e DUPLICATE_DECISION_ID quando há IDs repetidos."""
    ledger_path = isolated_order_release / "discovery" / "rule-ledger.yaml"
    ledger = read_yaml_file(ledger_path)
    ledger["rules"].append(dict(ledger["rules"][0]))
    write_yaml_file(ledger_path, ledger)

    decisions_path = isolated_order_release / "reimagine" / "rule-decisions.yaml"
    decisions = read_yaml_file(decisions_path)
    decisions["decisions"].append(dict(decisions["decisions"][0]))
    write_yaml_file(decisions_path, decisions)

    report = ledger_check.check_reforge_dir(isolated_order_release, phase="reimagine")
    assert report.passed is False
    codes = _error_codes(report)
    assert "DUPLICATE_RULE_ID" in codes
    assert "DUPLICATE_DECISION_ID" in codes


def test_invariant_1_orphan_decision_blocks(isolated_order_release: Path) -> None:
    """Bloqueia com ORPHAN_DECISION quando existe decisão para regra inexistente no ledger."""
    decisions_path = isolated_order_release / "reimagine" / "rule-decisions.yaml"
    data = read_yaml_file(decisions_path)
    data["decisions"].append(
        {
            "rule_id": "BR-999",
            "verdict": "RETIRE",
            "rationale": "Regra fantasma nao extraida no discovery.",
            "approved_by": "human_gate_1",
        }
    )
    write_yaml_file(decisions_path, data)

    report = ledger_check.check_reforge_dir(isolated_order_release, phase="reimagine")
    assert report.passed is False
    assert "ORPHAN_DECISION" in _error_codes(report)


# ---------------------------------------------------------------------------
# Invariante 2: Zero lacuna GAP não resolvida em regras ativas
# ---------------------------------------------------------------------------


def test_invariant_2_unresolved_gap_behavior_across_phases(isolated_order_release: Path) -> None:
    """Valida bloqueio de GAP em reimagine/verification/all e comportamento strict_gaps em discovery."""
    ledger_path = isolated_order_release / "discovery" / "rule-ledger.yaml"
    ledger = read_yaml_file(ledger_path)
    ledger["rules"][0]["confidence"] = "GAP"  # BR-001 (veredito PRESERVE)
    write_yaml_file(ledger_path, ledger)

    # Em discovery sem strict_gaps -> warning, mas passa.
    disc_warn = ledger_check.check_reforge_dir(
        isolated_order_release, phase="discovery", strict_gaps=False
    )
    assert disc_warn.passed is True
    assert "UNRESOLVED_GAP" in _warning_codes(disc_warn)

    # Em discovery com strict_gaps=True -> erro bloqueante.
    disc_strict = ledger_check.check_reforge_dir(
        isolated_order_release, phase="discovery", strict_gaps=True
    )
    assert disc_strict.passed is False
    assert "UNRESOLVED_GAP" in _error_codes(disc_strict)

    # Em reimagine, verification e all -> sempre bloqueante para regra ativa.
    for phase in ("reimagine", "verification", "all"):
        rep = ledger_check.check_reforge_dir(isolated_order_release, phase=phase)
        assert rep.passed is False
        assert "UNRESOLVED_GAP" in _error_codes(rep)


def test_invariant_2_gap_on_retired_rule_is_allowed(isolated_order_release: Path) -> None:
    """Permite que uma regra aposentada (RETIRE) mantenha confidence=GAP após validação humana."""
    ledger_path = isolated_order_release / "discovery" / "rule-ledger.yaml"
    ledger = read_yaml_file(ledger_path)
    for rule in ledger["rules"]:
        if rule["id"] == "BR-003":  # veredito RETIRE
            rule["confidence"] = "GAP"
    write_yaml_file(ledger_path, ledger)

    report = ledger_check.check_reforge_dir(isolated_order_release, phase="all")
    assert report.passed is True


# ---------------------------------------------------------------------------
# Invariante 3: Alocação fechada na UX consolidada e vínculo com KLM
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("rule_id", ["BR-001", "BR-002", "SH-001"])
def test_invariant_3_missing_ux_allocation_blocks(
    isolated_order_release: Path,
    rule_id: str,
) -> None:
    """Bloqueia com MISSING_UX_ALLOCATION quando PRESERVE/EVOLVE/ABSORB_SHADOW (ui_impact) falta na UX."""
    ux_path = isolated_order_release / "reimagine" / "ux-consolidation-map.yaml"
    ux = read_yaml_file(ux_path)
    ux["workspaces"][0]["rule_allocation"] = [
        alloc for alloc in ux["workspaces"][0]["rule_allocation"] if alloc["rule_id"] != rule_id
    ]
    write_yaml_file(ux_path, ux)

    report = ledger_check.check_reforge_dir(isolated_order_release, phase="reimagine")
    assert report.passed is False
    assert "MISSING_UX_ALLOCATION" in _error_codes(report)


def test_invariant_3_missing_shadow_absorption_blocks(isolated_order_release: Path) -> None:
    """Bloqueia com MISSING_SHADOW_ABSORPTION quando SH-* ABSORB_SHADOW falta em absorbs_shadow_it."""
    ux_path = isolated_order_release / "reimagine" / "ux-consolidation-map.yaml"
    ux = read_yaml_file(ux_path)
    ux["workspaces"][0]["absorbs_shadow_it"] = []
    write_yaml_file(ux_path, ux)

    report = ledger_check.check_reforge_dir(isolated_order_release, phase="reimagine")
    assert report.passed is False
    assert "MISSING_SHADOW_ABSORPTION" in _error_codes(report)


def test_invariant_3_unknown_klm_workspace_blocks(isolated_order_release: Path) -> None:
    """Bloqueia com UNKNOWN_KLM_WORKSPACE quando klm-budget.yaml aponta para workspace inexistente."""
    klm_path = isolated_order_release / "reimagine" / "klm-budget.yaml"
    klm = read_yaml_file(klm_path)
    klm["workspace_id"] = "WS-999"
    write_yaml_file(klm_path, klm)

    report = ledger_check.check_reforge_dir(isolated_order_release, phase="reimagine")
    assert report.passed is False
    assert "UNKNOWN_KLM_WORKSPACE" in _error_codes(report)


# ---------------------------------------------------------------------------
# Invariante 4: Cobertura completa e consistente no Oráculo de Paridade
# ---------------------------------------------------------------------------


def test_invariant_4_missing_parity_coverage_blocks(isolated_order_release: Path) -> None:
    """Bloqueia com MISSING_PARITY_COVERAGE quando regra ativa não possui entrada em parity-matrix.yaml."""
    parity_path = isolated_order_release / "verification" / "parity-matrix.yaml"
    parity = read_yaml_file(parity_path)
    parity["coverage"] = [c for c in parity["coverage"] if c["rule_id"] != "BR-001"]
    write_yaml_file(parity_path, parity)

    report = ledger_check.check_reforge_dir(isolated_order_release, phase="all")
    assert report.passed is False
    assert "MISSING_PARITY_COVERAGE" in _error_codes(report)


def test_invariant_4_verdict_mismatch_blocks(isolated_order_release: Path) -> None:
    """Bloqueia com PARITY_VERDICT_MISMATCH quando o veredito diverge entre decisions e parity-matrix."""
    parity_path = isolated_order_release / "verification" / "parity-matrix.yaml"
    parity = read_yaml_file(parity_path)
    for entry in parity["coverage"]:
        if entry["rule_id"] == "BR-001":
            entry["verdict"] = "EVOLVE"
            entry["intended_divergence_id"] = "DIV-001"
    write_yaml_file(parity_path, parity)

    report = ledger_check.check_reforge_dir(isolated_order_release, phase="all")
    assert report.passed is False
    codes = _error_codes(report)
    assert "PARITY_VERDICT_MISMATCH" in codes
    assert "PARITY_DIVERGENCE_MISMATCH" in codes


def test_invariant_4_retired_rule_in_parity_blocks(isolated_order_release: Path) -> None:
    """Bloqueia com RETIRED_IN_PARITY quando regra RETIRE consta indevidamente em parity-matrix.yaml."""
    parity_path = isolated_order_release / "verification" / "parity-matrix.yaml"
    parity = read_yaml_file(parity_path)
    parity["coverage"].append(
        {
            "rule_id": "BR-003",
            "verdict": "PRESERVE",
            "oracle_type": "domain_characterization_and_invariant",
            "feature_file": "verification/parity-tests/01-credit-control.feature",
            "scenarios": ["Cenario indevido para regra aposentada"],
        }
    )
    write_yaml_file(parity_path, parity)

    report = ledger_check.check_reforge_dir(isolated_order_release, phase="all")
    assert report.passed is False
    assert "RETIRED_IN_PARITY" in _error_codes(report)


# ---------------------------------------------------------------------------
# Invariante 5: Governança de Divergências Intencionais (DIV-*)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("verdict", ["EVOLVE", "AUTOMATE", "ABSORB_SHADOW"])
def test_invariant_5_missing_divergence_id_fails_schema_and_invariant(
    isolated_order_release: Path,
    verdict: str,
) -> None:
    """Exige intended_divergence_id (DIV-NNN) para EVOLVE, AUTOMATE e ABSORB_SHADOW."""
    decisions_path = isolated_order_release / "reimagine" / "rule-decisions.yaml"
    decisions = read_yaml_file(decisions_path)
    for dec in decisions["decisions"]:
        if dec["rule_id"] == "BR-002":
            dec["verdict"] = verdict
            dec.pop("intended_divergence_id", None)
    write_yaml_file(decisions_path, decisions)

    report = ledger_check.check_reforge_dir(isolated_order_release, phase="reimagine")
    assert report.passed is False
    codes = _error_codes(report)
    assert "SCHEMA_ERROR" in codes
    assert "MISSING_DIVERGENCE_ID" in codes


def test_invariant_5_undocumented_divergence_in_log_blocks(isolated_order_release: Path) -> None:
    """Bloqueia com UNDOCUMENTED_DIVERGENCE quando DIV-NNN está ausente em intended-divergence-log.md."""
    div_log_path = isolated_order_release / "reimagine" / "intended-divergence-log.md"
    div_log_path.write_text("# Intended Divergence Log\n\n## DIV-002\nSomente DIV-002.\n", encoding="utf-8")

    report = ledger_check.check_reforge_dir(isolated_order_release, phase="all")
    assert report.passed is False
    assert "UNDOCUMENTED_DIVERGENCE" in _error_codes(report)


def test_invariant_5_ignores_div_id_inside_html_comment(isolated_order_release: Path) -> None:
    """Garante que menção a DIV-NNN apenas dentro de comentário HTML não satisfaz a Invariante 5.

    Reproduz o defeito plantado DEF-002C de evals/cases/02-planted-illegal-transition-and-gap.
    """
    div_log_path = isolated_order_release / "reimagine" / "intended-divergence-log.md"
    div_log_path.write_text(
        "# Intended Divergence Log\n\n"
        "<!-- DEFEITO PLANTADO: DIV-001 esta ausente deste log! -->\n\n"
        "## DIV-002 — Margem Liquida\nAprovado.\n",
        encoding="utf-8",
    )

    report = ledger_check.check_reforge_dir(isolated_order_release, phase="all")
    assert report.passed is False
    assert "UNDOCUMENTED_DIVERGENCE" in _error_codes(report)


# ---------------------------------------------------------------------------
# Validação rigorosa de JSON Schema Draft 2020-12 nos 5 contratos
# ---------------------------------------------------------------------------


def test_schema_violations_across_all_five_schemas(isolated_order_release: Path) -> None:
    """Valida rejeição de additionalProperties e padrões de ID em todos os 5 JSON Schemas."""
    # 1. rule-ledger.schema.json: additionalProperties + padrão BR-001 / SH-001
    ledger_path = isolated_order_release / "discovery" / "rule-ledger.yaml"
    ledger = read_yaml_file(ledger_path)
    ledger["unexpected_root_key"] = True
    ledger["rules"][0]["id"] = "RULE-1"
    write_yaml_file(ledger_path, ledger)
    _, ledger_issues = ledger_check.validate_yaml_against_schema(
        ledger_path, ledger_check.SCHEMA_FILES["rule_ledger"]
    )
    assert len(ledger_issues) >= 2
    assert all(i.code == "SCHEMA_ERROR" for i in ledger_issues)

    # 2. rule-decisions.schema.json: additionalProperties + padrão DIV-001
    decisions_path = isolated_order_release / "reimagine" / "rule-decisions.yaml"
    decisions = read_yaml_file(decisions_path)
    decisions["decisions"][1]["intended_divergence_id"] = "DIVERGENCE-1"
    decisions["decisions"][1]["extra_field"] = "proibido"
    write_yaml_file(decisions_path, decisions)
    _, dec_issues = ledger_check.validate_yaml_against_schema(
        decisions_path, ledger_check.SCHEMA_FILES["rule_decisions"]
    )
    assert len(dec_issues) >= 2
    assert all(i.code == "SCHEMA_ERROR" for i in dec_issues)

    # 3. ux-consolidation-map.schema.json: additionalProperties + padrão WS-001
    ux_path = isolated_order_release / "reimagine" / "ux-consolidation-map.yaml"
    ux = read_yaml_file(ux_path)
    ux["workspaces"][0]["id"] = "WORKSPACE-1"
    ux["workspaces"][0]["extra_prop"] = 123
    write_yaml_file(ux_path, ux)
    _, ux_issues = ledger_check.validate_yaml_against_schema(
        ux_path, ledger_check.SCHEMA_FILES["ux_consolidation_map"]
    )
    assert len(ux_issues) >= 2
    assert all(i.code == "SCHEMA_ERROR" for i in ux_issues)

    # 4. klm-budget.schema.json: additionalProperties + padrão TASK-001
    klm_path = isolated_order_release / "reimagine" / "klm-budget.yaml"
    klm = read_yaml_file(klm_path)
    klm["tasks"][0]["id"] = "T-1"
    klm["extra_key"] = "invalido"
    write_yaml_file(klm_path, klm)
    _, klm_issues = ledger_check.validate_yaml_against_schema(
        klm_path, ledger_check.SCHEMA_FILES["klm_budget"]
    )
    assert len(klm_issues) >= 2
    assert all(i.code == "SCHEMA_ERROR" for i in klm_issues)

    # 5. parity-matrix.schema.json: additionalProperties + padrão BR-001
    parity_path = isolated_order_release / "verification" / "parity-matrix.yaml"
    parity = read_yaml_file(parity_path)
    parity["coverage"][0]["rule_id"] = "INVALID"
    parity["coverage"][0]["unknown_attr"] = "nao-permitido"
    write_yaml_file(parity_path, parity)
    _, parity_issues = ledger_check.validate_yaml_against_schema(
        parity_path, ledger_check.SCHEMA_FILES["parity_matrix"]
    )
    assert len(parity_issues) >= 2
    assert all(i.code == "SCHEMA_ERROR" for i in parity_issues)


# ---------------------------------------------------------------------------
# Invariantes 6, 7 e 8 (Dados As-Is -> To-Be, Modelo Alvo, Thin Slices e .feature)
# ---------------------------------------------------------------------------


def _populate_v2_data_and_slices(reforge_dir: Path) -> None:
    """Adiciona artefatos v2 válidos (data-catalog, target-data-model, thin-slices e state_machines)."""
    ledger_path = reforge_dir / "discovery" / "rule-ledger.yaml"
    ledger = read_yaml_file(ledger_path)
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
    write_yaml_file(ledger_path, ledger)

    data_catalog = {
        "version": 1,
        "project": "legacy-b2b-erp",
        "source_adapter": "default_atlas",
        "sql_dialect": "postgresql",
        "tables": [
            {
                "name": "tb_clientes",
                "origin": {"source": "sql_ddl", "location": "db/schema.sql:1"},
                "confidence": "CONFIRMED",
                "primary_key": ["id_cliente"],
                "columns": [
                    {
                        "name": "id_cliente",
                        "raw_type": "BIGINT",
                        "canonical_type": "bigint",
                        "nullable": False,
                        "is_pk": True,
                    },
                    {
                        "name": "nm_cliente",
                        "raw_type": "VARCHAR(120)",
                        "canonical_type": "string",
                        "length": 120,
                        "nullable": False,
                    },
                    {
                        "name": "vl_limite",
                        "raw_type": "NUMERIC(14,2)",
                        "canonical_type": "decimal",
                        "precision": 14,
                        "scale": 2,
                        "nullable": False,
                    },
                ],
            },
            {
                "name": "tb_pedidos",
                "origin": {"source": "sql_ddl", "location": "db/schema.sql:15"},
                "confidence": "CONFIRMED",
                "primary_key": ["id_pedido"],
                "columns": [
                    {
                        "name": "id_pedido",
                        "raw_type": "BIGINT",
                        "canonical_type": "bigint",
                        "nullable": False,
                        "is_pk": True,
                    },
                    {
                        "name": "id_cliente",
                        "raw_type": "BIGINT",
                        "canonical_type": "bigint",
                        "nullable": False,
                    },
                    {
                        "name": "vl_liquido",
                        "raw_type": "NUMERIC(14,2)",
                        "canonical_type": "decimal",
                        "precision": 14,
                        "scale": 2,
                        "nullable": False,
                    },
                    {
                        "name": "cd_legado_obsoleto",
                        "raw_type": "VARCHAR(10)",
                        "canonical_type": "string",
                        "length": 10,
                        "nullable": True,
                    },
                ],
            },
        ],
    }
    write_yaml_file(reforge_dir / "discovery" / "data-catalog.yaml", data_catalog)

    target_data_model = {
        "version": 1,
        "project": "legacy-b2b-erp",
        "sql_dialect": "postgresql",
        "tables": [
            {
                "name": "customers",
                "bounded_context": "credit",
                "description": "Clientes B2B com limite de crédito.",
                "columns": [
                    {
                        "name": "id",
                        "logical_type": "bigint",
                        "sql_type": "BIGINT",
                        "nullable": False,
                    },
                    {
                        "name": "legal_name",
                        "logical_type": "string",
                        "sql_type": "VARCHAR(160)",
                        "length": 160,
                        "nullable": False,
                    },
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
                "unique_constraints": [{"name": "uq_customers_name", "columns": ["legal_name"]}],
                "indexes": [{"name": "idx_customers_name", "columns": ["legal_name"]}],
            },
            {
                "name": "orders",
                "bounded_context": "order_release",
                "description": "Pedidos sujeitos à fila de liberação.",
                "columns": [
                    {
                        "name": "id",
                        "logical_type": "bigint",
                        "sql_type": "BIGINT",
                        "nullable": False,
                    },
                    {
                        "name": "customer_id",
                        "logical_type": "bigint",
                        "sql_type": "BIGINT",
                        "nullable": False,
                    },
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
                "indexes": [{"name": "idx_orders_customer_id", "columns": ["customer_id"]}],
            },
        ],
        "views_and_projections": [
            {
                "name": "v_order_release_queue",
                "kind": "view",
                "source_tables": ["orders", "customers"],
                "sql_definition": "SELECT o.id, c.legal_name, o.net_total FROM orders o JOIN customers c ON c.id = o.customer_id",
                "columns": [
                    {"name": "id", "logical_type": "bigint", "sql_type": "BIGINT"},
                    {"name": "legal_name", "logical_type": "string", "sql_type": "VARCHAR(160)"},
                    {"name": "net_total", "logical_type": "decimal", "sql_type": "NUMERIC(14,2)"},
                ],
            }
        ],
        "column_lineage": [
            {
                "legacy_table": "tb_clientes",
                "legacy_column": "id_cliente",
                "verdict": "MAP_DIRECT",
                "target_table": "customers",
                "target_column": "id",
                "rationale": "Chave primária preservada.",
            },
            {
                "legacy_table": "tb_clientes",
                "legacy_column": "nm_cliente",
                "verdict": "MAP_DIRECT",
                "target_table": "customers",
                "target_column": "legal_name",
                "rationale": "Razão social expandida para 160 caracteres.",
            },
            {
                "legacy_table": "tb_clientes",
                "legacy_column": "vl_limite",
                "verdict": "MAP_DIRECT",
                "target_table": "customers",
                "target_column": "available_credit",
                "rationale": "Limite de crédito preservado com mesma precisão.",
            },
            {
                "legacy_table": "tb_pedidos",
                "legacy_column": "id_pedido",
                "verdict": "MAP_DIRECT",
                "target_table": "orders",
                "target_column": "id",
                "rationale": "Identificador do pedido preservado.",
            },
            {
                "legacy_table": "tb_pedidos",
                "legacy_column": "id_cliente",
                "verdict": "MAP_DIRECT",
                "target_table": "orders",
                "target_column": "customer_id",
                "rationale": "FK para cliente preservada.",
            },
            {
                "legacy_table": "tb_pedidos",
                "legacy_column": "vl_liquido",
                "verdict": "MAP_DIRECT",
                "target_table": "orders",
                "target_column": "net_total",
                "rationale": "Valor líquido preservado com mesma precisão.",
            },
            {
                "legacy_table": "tb_pedidos",
                "legacy_column": "cd_legado_obsoleto",
                "verdict": "RETIRE_DATA",
                "target_table": None,
                "target_column": None,
                "approved_by": "human_gate_1",
                "rationale": "Coluna técnica obsoleta sem uso desde 2019.",
            },
            {
                "legacy_table": None,
                "legacy_column": None,
                "verdict": "NEW_FIELD",
                "target_table": "orders",
                "target_column": "net_margin_pct",
                "intended_divergence_id": "DIV-002",
                "rationale": "Absorve cálculo de margem líquida da planilha comercial.",
            },
        ],
    }
    write_yaml_file(reforge_dir / "reimagine" / "target-data-model.yaml", target_data_model)

    thin_slices_v2 = {
        "version": 1,
        "project": "legacy-b2b-erp",
        "target_stack": {
            "profile": "fastapi-react-postgres",
            "backend": "FastAPI",
            "frontend": "React",
            "database": "PostgreSQL 16",
        },
        "slices": [
            {
                "id": "000-foundation",
                "order": 0,
                "kind": "foundation",
                "title": "Fundação da Aplicação e Schema Base",
                "bounded_context": "foundation",
                "delivery_scope": "foundation",
                "dependencies": [],
                "rule_ids": [],
                "owned_tables": ["customers"],
                "definition_of_done": [
                    "Migrations iniciais e App Shell configurados.",
                ],
            },
            {
                "id": "001-order-release",
                "order": 1,
                "kind": "feature",
                "title": "Workspace de Liberação de Pedidos",
                "bounded_context": "order_release",
                "delivery_scope": "full_stack",
                "dependencies": ["000-foundation"],
                "workspace_ids": ["WS-001"],
                "rule_ids": ["BR-001", "BR-002", "SH-001"],
                "retired_rule_ids": ["BR-003"],
                "intended_divergence_ids": ["DIV-001", "DIV-002"],
                "owned_tables": ["orders"],
                "read_projections": ["v_order_release_queue"],
                "state_transitions": ["Order: PENDING_RELEASE -> APPROVED"],
                "definition_of_done": [
                    "100% dos cenários Gherkin verdes.",
                ],
            },
        ],
    }
    write_yaml_file(reforge_dir / "reimagine" / "thin-slices.yaml", thin_slices_v2)


def test_v2_full_dossier_passes_all_8_invariants_and_handoff_phase(
    isolated_order_release: Path,
) -> None:
    """Valida que um dossiê v2 completo passa nas fases all e handoff com 0 erros."""
    _populate_v2_data_and_slices(isolated_order_release)

    for phase in ("all", "handoff"):
        report = ledger_check.check_reforge_dir(isolated_order_release, phase=phase)
        assert report.passed is True, report.errors
        assert report.errors == []
        assert report.summary["legacy_tables_total"] == 2
        assert report.summary["target_tables_total"] == 2
        assert report.summary["slices_total"] == 2
        assert report.summary["state_machines_total"] == 1


def test_handoff_phase_requires_thin_slices_file(isolated_order_release: Path) -> None:
    """Exige reimagine/thin-slices.yaml quando a fase explícita é handoff."""
    (isolated_order_release / "reimagine" / "thin-slices.yaml").unlink()

    report = ledger_check.check_reforge_dir(isolated_order_release, phase="handoff")
    assert report.passed is False
    assert "MISSING_FILE" in _error_codes(report)


def test_invariant_6_unmapped_legacy_column_and_precision_loss_block(
    isolated_order_release: Path,
) -> None:
    """Bloqueia UNMAPPED_LEGACY_COLUMN, DATA_PRECISION_LOSS e INVALID_LINEAGE_TARGET."""
    _populate_v2_data_and_slices(isolated_order_release)
    tm_path = isolated_order_release / "reimagine" / "target-data-model.yaml"
    tm = read_yaml_file(tm_path)

    # 1. Remove linhagem de tb_clientes.vl_limite -> UNMAPPED_LEGACY_COLUMN.
    tm["column_lineage"] = [
        c
        for c in tm["column_lineage"]
        if not (c.get("legacy_table") == "tb_clientes" and c.get("legacy_column") == "vl_limite")
    ]
    # 2. Estreita tamanho de customers.legal_name (120 -> 60) sem DIV -> DATA_PRECISION_LOSS.
    tm["tables"][0]["columns"][1]["length"] = 60
    # 3. Aponta linhagem para coluna destino inexistente -> INVALID_LINEAGE_TARGET.
    tm["column_lineage"].append(
        {
            "legacy_table": None,
            "legacy_column": None,
            "verdict": "NEW_FIELD",
            "target_table": "orders",
            "target_column": "ghost_column",
            "rationale": "Teste de destino inexistente.",
        }
    )
    write_yaml_file(tm_path, tm)

    report = ledger_check.check_reforge_dir(isolated_order_release, phase="all")
    assert report.passed is False
    codes = _error_codes(report)
    assert "UNMAPPED_LEGACY_COLUMN" in codes
    assert "DATA_PRECISION_LOSS" in codes
    assert "INVALID_LINEAGE_TARGET" in codes


def test_invariant_6_precision_narrowing_allowed_with_documented_divergence(
    isolated_order_release: Path,
) -> None:
    """Permite estreitamento de tamanho/precisão quando acompanhado de DIV-NNN documentado."""
    _populate_v2_data_and_slices(isolated_order_release)
    tm_path = isolated_order_release / "reimagine" / "target-data-model.yaml"
    tm = read_yaml_file(tm_path)
    tm["tables"][0]["columns"][1]["length"] = 80
    for entry in tm["column_lineage"]:
        if entry.get("legacy_column") == "nm_cliente":
            entry["intended_divergence_id"] = "DIV-001"
    write_yaml_file(tm_path, tm)

    report = ledger_check.check_reforge_dir(isolated_order_release, phase="all")
    assert report.passed is True, report.errors


def test_invariant_6_unapproved_data_retirement_blocks(isolated_order_release: Path) -> None:
    """Bloqueia UNAPPROVED_DATA_RETIREMENT quando RETIRE_DATA não possui approved_by."""
    _populate_v2_data_and_slices(isolated_order_release)
    tm_path = isolated_order_release / "reimagine" / "target-data-model.yaml"
    tm = read_yaml_file(tm_path)
    for entry in tm["column_lineage"]:
        if entry.get("verdict") == "RETIRE_DATA":
            entry.pop("approved_by", None)
    write_yaml_file(tm_path, tm)

    report = ledger_check.check_reforge_dir(isolated_order_release, phase="all")
    assert report.passed is False
    assert "UNAPPROVED_DATA_RETIREMENT" in _error_codes(report)


def test_invariant_7_invalid_column_ref_and_orphan_foreign_key_block(
    isolated_order_release: Path,
) -> None:
    """Bloqueia INVALID_MODEL_COLUMN_REF, ORPHAN_FOREIGN_KEY e ORPHAN_VIEW_SOURCE."""
    _populate_v2_data_and_slices(isolated_order_release)
    tm_path = isolated_order_release / "reimagine" / "target-data-model.yaml"
    tm = read_yaml_file(tm_path)
    tm["tables"][0]["indexes"][0]["columns"] = ["missing_col"]
    tm["tables"][1]["foreign_keys"][0]["ref_table"] = "ghost_customers"
    tm["views_and_projections"][0]["source_tables"].append("nonexistent_table")
    write_yaml_file(tm_path, tm)

    report = ledger_check.check_reforge_dir(isolated_order_release, phase="all")
    assert report.passed is False
    codes = _error_codes(report)
    assert "INVALID_MODEL_COLUMN_REF" in codes
    assert "ORPHAN_FOREIGN_KEY" in codes
    assert "ORPHAN_VIEW_SOURCE" in codes


def test_invariant_7_external_boundary_fk_is_allowed(isolated_order_release: Path) -> None:
    """Permite FK apontando para tabela externa quando external_boundary=true."""
    _populate_v2_data_and_slices(isolated_order_release)
    tm_path = isolated_order_release / "reimagine" / "target-data-model.yaml"
    tm = read_yaml_file(tm_path)
    tm["tables"][1]["foreign_keys"].append(
        {
            "name": "fk_orders_external_erp",
            "columns": ["customer_id"],
            "ref_table": "erp_external_accounts",
            "ref_columns": ["id"],
            "external_boundary": True,
        }
    )
    write_yaml_file(tm_path, tm)

    report = ledger_check.check_reforge_dir(isolated_order_release, phase="all")
    assert report.passed is True, report.errors


def test_invariant_8_thin_slices_foundation_cycle_and_coverage_checks(
    isolated_order_release: Path,
) -> None:
    """Bloqueia MISSING_FOUNDATION_SLICE, SLICE_DEPENDENCY_CYCLE, RULE/WORKSPACE/TABLE_UNASSIGNED e RETIRED_RULE_IN_SLICE."""
    _populate_v2_data_and_slices(isolated_order_release)
    ts_path = isolated_order_release / "reimagine" / "thin-slices.yaml"
    ts = read_yaml_file(ts_path)

    # Remove kind=foundation, cria ciclo 001 <-> 002, omite SH-001, WS-001 e tabela customers, inclui BR-003 (RETIRE).
    ts["slices"] = [
        {
            "id": "001-order-release",
            "order": 1,
            "kind": "feature",
            "title": "Fatia 1 com ciclo",
            "bounded_context": "order_release",
            "delivery_scope": "full_stack",
            "dependencies": ["002-billing"],
            "workspace_ids": [],
            "rule_ids": ["BR-001", "BR-003"],
            "owned_tables": ["orders"],
            "definition_of_done": ["Testes verdes."],
        },
        {
            "id": "002-billing",
            "order": 2,
            "kind": "feature",
            "title": "Fatia 2 com ciclo",
            "bounded_context": "billing",
            "delivery_scope": "backend_only",
            "dependencies": ["001-order-release"],
            "workspace_ids": [],
            "rule_ids": ["BR-002"],
            "owned_tables": [],
            "definition_of_done": ["Testes verdes."],
        },
    ]
    write_yaml_file(ts_path, ts)

    report = ledger_check.check_reforge_dir(isolated_order_release, phase="all")
    assert report.passed is False
    codes = _error_codes(report)
    assert "MISSING_FOUNDATION_SLICE" in codes
    assert "SLICE_DEPENDENCY_CYCLE" in codes
    assert "RULE_UNASSIGNED_TO_SLICE" in codes
    assert "RETIRED_RULE_IN_SLICE" in codes
    assert "WORKSPACE_UNASSIGNED_TO_SLICE" in codes
    assert "TABLE_UNASSIGNED_TO_SLICE" in codes


def test_invariant_8_orphan_state_in_machine_and_missing_feature_scenario_block(
    isolated_order_release: Path,
) -> None:
    """Bloqueia ORPHAN_STATE_IN_MACHINE e MISSING_FEATURE_SCENARIO/MISSING_FEATURE_FILE."""
    _populate_v2_data_and_slices(isolated_order_release)

    # Adiciona estado inalcançável na máquina de estado.
    ledger_path = isolated_order_release / "discovery" / "rule-ledger.yaml"
    ledger = read_yaml_file(ledger_path)
    ledger["state_machines"][0]["states"].append("ZOMBIE_STATE")
    write_yaml_file(ledger_path, ledger)

    # Altera cenário listado em parity-matrix.yaml para nome inexistente no .feature real.
    parity_path = isolated_order_release / "verification" / "parity-matrix.yaml"
    parity = read_yaml_file(parity_path)
    parity["coverage"][0]["scenarios"].append("Cenario fantasma inexistente no Gherkin")
    parity["coverage"][2]["feature_file"] = "verification/parity-tests/99-nonexistent.feature"
    write_yaml_file(parity_path, parity)

    report = ledger_check.check_reforge_dir(isolated_order_release, phase="all")
    assert report.passed is False
    codes = _error_codes(report)
    assert "ORPHAN_STATE_IN_MACHINE" in codes
    assert "MISSING_FEATURE_SCENARIO" in codes
    assert "MISSING_FEATURE_FILE" in codes

