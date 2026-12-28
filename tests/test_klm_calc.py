"""Testes determinísticos da calculadora ergonômica KLM-GOMS em scripts/klm_calc.py."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts import klm_calc
from tests.conftest import EXAMPLE_ORDER_RELEASE_DIR, write_yaml_file


def test_exact_klm_calculation_from_reference_example() -> None:
    """Confirma números exatos e métricas de fluidez moderna no exemplo oficial."""
    klm_path = EXAMPLE_ORDER_RELEASE_DIR / "reimagine" / "klm-budget.yaml"
    report = klm_calc.evaluate_klm_budget(klm_path, min_reduction_pct=30.0)

    assert report.workspace_id == "WS-001"
    assert len(report.tasks) == 1

    task = report.tasks[0]
    assert task.task_id == "TASK-001"
    assert task.legacy_time_sec == pytest.approx(29.78, abs=1e-4)
    assert task.target_time_sec == pytest.approx(11.07, abs=1e-4)
    assert task.time_saved_sec == pytest.approx(18.71, abs=1e-4)
    assert task.time_reduction_pct == pytest.approx(62.83, abs=1e-2)
    assert task.legacy_screen_switches == 6
    assert task.target_screen_switches == 0
    assert task.screen_switches_saved == 6
    assert task.screen_switches_reduction_pct == pytest.approx(100.0, abs=1e-2)
    assert task.legacy_interaction_steps > task.target_interaction_steps
    assert task.legacy_homing == 5
    assert task.target_homing == 2
    assert task.homing_saved == 3
    assert task.is_regression is False
    assert task.meets_recommended_target is True

    assert report.total_legacy_time_sec == pytest.approx(29.78, abs=1e-4)
    assert report.total_target_time_sec == pytest.approx(11.07, abs=1e-4)
    assert report.total_time_saved_sec == pytest.approx(18.71, abs=1e-4)
    assert report.total_time_reduction_pct == pytest.approx(62.83, abs=1e-2)
    assert report.total_screen_switches_reduction_pct == pytest.approx(100.0, abs=1e-2)
    assert report.total_legacy_interaction_steps == task.legacy_interaction_steps
    assert report.total_target_interaction_steps == task.target_interaction_steps
    assert report.has_regression is False
    assert report.meets_recommended_target is True
    assert report.meets_min_reduction is True


def test_modern_mouse_friendly_workflow_has_no_regression(tmp_path: Path) -> None:
    """Uso natural de mouse (P e H maiores que zero) nunca é penalizado quando tempo total e trocas caem."""
    modern_path = tmp_path / "klm-budget.yaml"
    write_yaml_file(
        modern_path,
        {
            "version": 1,
            "workspace_id": "WS-002",
            "operator_profile": {
                "keystroke_sec": 0.22,
                "point_sec": 1.10,
                "homing_sec": 0.40,
                "mental_prep_sec": 1.35,
            },
            "tasks": [
                {
                    "id": "TASK-001",
                    "name": "Revisar e aprovar pedido via slide-over drawer moderno",
                    "legacy_flow": {
                        "screen_switches": 5,
                        "operators": {"M": 6, "P": 4, "H": 1, "K": 18, "W_sec": 4.0},
                    },
                    "target_flow": {
                        "screen_switches": 1,
                        "operators": {"M": 2, "P": 3, "H": 2, "K": 4, "W_sec": 0.5},
                    },
                }
            ],
        },
    )

    report = klm_calc.evaluate_klm_budget(modern_path, min_reduction_pct=30.0)
    task = report.tasks[0]

    # Mesmo com target_homing (2) > legacy_homing (1), o fluxo moderno elimina 80% das trocas de tela e ganha tempo.
    assert task.target_homing > task.legacy_homing
    assert task.is_regression is False
    assert report.has_regression is False
    assert task.screen_switches_reduction_pct == pytest.approx(80.0, abs=1e-2)
    assert report.total_screen_switches_reduction_pct == pytest.approx(80.0, abs=1e-2)
    assert task.legacy_interaction_steps == 29
    assert task.target_interaction_steps == 11
    assert report.meets_recommended_target is True
    assert report.meets_min_reduction is True


def test_klm_regression_detection_and_fail_on_regression_flag(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Detecta regressão (target > legacy) e retorna exit code 1 com --fail-on-regression."""
    regressed_path = tmp_path / "klm-budget.yaml"
    write_yaml_file(
        regressed_path,
        {
            "version": 1,
            "workspace_id": "WS-001",
            "operator_profile": {
                "keystroke_sec": 0.22,
                "point_sec": 1.10,
                "homing_sec": 0.40,
                "mental_prep_sec": 1.35,
            },
            "tasks": [
                {
                    "id": "TASK-001",
                    "name": "Fluxo regredido com telas fragmentadas",
                    "legacy_flow": {
                        "screen_switches": 2,
                        "operators": {"M": 2, "P": 2, "H": 1, "K": 4, "W_sec": 0.5},
                    },
                    "target_flow": {
                        "screen_switches": 5,
                        "operators": {"M": 6, "P": 10, "H": 6, "K": 12, "W_sec": 2.0},
                    },
                }
            ],
        },
    )

    report = klm_calc.evaluate_klm_budget(regressed_path)
    assert report.has_regression is True
    assert report.tasks[0].is_regression is True
    assert report.meets_recommended_target is False
    assert report.total_target_time_sec > report.total_legacy_time_sec

    rc_fail = klm_calc.main([str(regressed_path), "--fail-on-regression", "--json"])
    assert rc_fail == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["has_regression"] is True


def test_klm_min_reduction_threshold(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Valida aprovação quando redução >= threshold e falha (exit code 1) quando abaixo."""
    klm_path = EXAMPLE_ORDER_RELEASE_DIR / "reimagine" / "klm-budget.yaml"

    rc_pass = klm_calc.main([str(klm_path), "--min-reduction", "60.0"])
    assert rc_pass == 0
    capsys.readouterr()

    rc_fail = klm_calc.main([str(klm_path), "--min-reduction", "70.0"])
    assert rc_fail == 1
    capsys.readouterr()

    # Garante falha limpa com exit code 1 em arquivo inexistente.
    rc_missing = klm_calc.main([str(tmp_path / "does-not-exist.yaml")])
    assert rc_missing == 1
    assert "Erro:" in capsys.readouterr().err


def test_format_klm_markdown_and_cli_json_output(capsys: pytest.CaptureFixture[str]) -> None:
    """Valida saída formatada em Markdown e JSON estruturado da CLI scripts/klm_calc.py."""
    klm_path = EXAMPLE_ORDER_RELEASE_DIR / "reimagine" / "klm-budget.yaml"
    report = klm_calc.evaluate_klm_budget(klm_path)

    markdown = klm_calc.format_klm_markdown(report)
    assert "# Orçamento KLM-GOMS — WS-001" in markdown
    assert "TASK-001" in markdown
    assert "29.78" in markdown
    assert "11.07" in markdown
    assert "62.83%" in markdown
    assert "6 → 0" in markdown
    assert "100.00%" in markdown
    assert "5 → 2" in markdown
    assert "META RECOMENDADA ATINGIDA (>=30%)" in markdown

    rc = klm_calc.main([str(klm_path), "--json"])
    assert rc == 0
    data = json.loads(capsys.readouterr().out)
    assert data["workspace_id"] == "WS-001"
    assert data["totals"]["legacy_time_sec"] == pytest.approx(29.78, abs=1e-4)
    assert data["totals"]["target_time_sec"] == pytest.approx(11.07, abs=1e-4)
    assert data["totals"]["time_saved_sec"] == pytest.approx(18.71, abs=1e-4)
    assert data["totals"]["time_reduction_pct"] == pytest.approx(62.83, abs=1e-2)
    assert data["totals"]["screen_switches_reduction_pct"] == pytest.approx(100.0, abs=1e-2)
    assert "legacy_interaction_steps" in data["totals"]
    assert "target_interaction_steps" in data["totals"]

    rc_md = klm_calc.main([str(klm_path), "--markdown"])
    assert rc_md == 0
    assert "# Orçamento KLM-GOMS — WS-001" in capsys.readouterr().out
