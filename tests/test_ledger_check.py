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
