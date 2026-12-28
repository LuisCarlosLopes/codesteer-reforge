"""Calculadora determinística de orçamento ergonômico KLM-GOMS."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# Permite execução direta via `python scripts/klm_calc.py` sem alterar PYTHONPATH.
if __package__ in {None, ""}:
    _ROOT_DIR = Path(__file__).resolve().parent.parent
    if str(_ROOT_DIR) not in sys.path:
        sys.path.insert(0, str(_ROOT_DIR))

from scripts._platform import configure_utf8_stdio, resolve_user_path
from scripts.ledger_check import SCHEMA_FILES, validate_yaml_against_schema

RECOMMENDED_REDUCTION_PCT: float = 30.0


@dataclass(frozen=True)
class TaskKlmResult:
    """Resultado comparativo de KLM-GOMS para uma tarefa operacional específica."""

    task_id: str
    name: str
    legacy_time_sec: float
    target_time_sec: float
    time_saved_sec: float
    time_reduction_pct: float
    legacy_screen_switches: int
    target_screen_switches: int
    screen_switches_saved: int
    screen_switches_reduction_pct: float
    legacy_interaction_steps: int
    target_interaction_steps: int
    legacy_homing: int
    target_homing: int
    homing_saved: int
    is_regression: bool
    meets_recommended_target: bool

    def to_dict(self) -> dict[str, Any]:
        """Serializa o resultado da tarefa para dicionário JSON."""
        return {
            "task_id": self.task_id,
            "name": self.name,
            "legacy_time_sec": self.legacy_time_sec,
            "target_time_sec": self.target_time_sec,
            "time_saved_sec": self.time_saved_sec,
            "time_reduction_pct": self.time_reduction_pct,
            "legacy_screen_switches": self.legacy_screen_switches,
            "target_screen_switches": self.target_screen_switches,
            "screen_switches_saved": self.screen_switches_saved,
            "screen_switches_reduction_pct": self.screen_switches_reduction_pct,
            "legacy_interaction_steps": self.legacy_interaction_steps,
            "target_interaction_steps": self.target_interaction_steps,
            "legacy_homing": self.legacy_homing,
            "target_homing": self.target_homing,
            "homing_saved": self.homing_saved,
            "is_regression": self.is_regression,
            "meets_recommended_target": self.meets_recommended_target,
        }


@dataclass(frozen=True)
class KlmReport:
    """Relatório agregado do orçamento KLM-GOMS para um workspace consolidado."""

    workspace_id: str
    operator_profile: dict[str, float]
    tasks: list[TaskKlmResult]
    total_legacy_time_sec: float
    total_target_time_sec: float
    total_time_saved_sec: float
    total_time_reduction_pct: float
    total_legacy_screen_switches: int
    total_target_screen_switches: int
    total_screen_switches_saved: int
    total_screen_switches_reduction_pct: float
    total_legacy_interaction_steps: int
    total_target_interaction_steps: int
    total_legacy_homing: int
    total_target_homing: int
    total_homing_saved: int
    has_regression: bool
    meets_recommended_target: bool
    min_reduction_pct: float
    meets_min_reduction: bool

    def to_dict(self) -> dict[str, Any]:
        """Serializa o relatório completo de KLM-GOMS para dicionário JSON."""
        return {
            "workspace_id": self.workspace_id,
            "operator_profile": dict(self.operator_profile),
            "tasks": [task.to_dict() for task in self.tasks],
            "totals": {
                "legacy_time_sec": self.total_legacy_time_sec,
                "target_time_sec": self.total_target_time_sec,
                "time_saved_sec": self.total_time_saved_sec,
                "time_reduction_pct": self.total_time_reduction_pct,
                "legacy_screen_switches": self.total_legacy_screen_switches,
                "target_screen_switches": self.total_target_screen_switches,
                "screen_switches_saved": self.total_screen_switches_saved,
                "screen_switches_reduction_pct": self.total_screen_switches_reduction_pct,
                "legacy_interaction_steps": self.total_legacy_interaction_steps,
                "target_interaction_steps": self.total_target_interaction_steps,
                "legacy_homing": self.total_legacy_homing,
                "target_homing": self.total_target_homing,
                "homing_saved": self.total_homing_saved,
            },
            "has_regression": self.has_regression,
            "meets_recommended_target": self.meets_recommended_target,
            "min_reduction_pct": self.min_reduction_pct,
            "meets_min_reduction": self.meets_min_reduction,
        }


def compute_flow_time_sec(
    operators: dict[str, int | float],
    operator_profile: dict[str, float],
) -> float:
    """Calcula exatamente o tempo total em segundos pela fórmula KLM-GOMS."""
    total = (
        float(operators["M"]) * float(operator_profile["mental_prep_sec"])
        + float(operators["P"]) * float(operator_profile["point_sec"])
        + float(operators["H"]) * float(operator_profile["homing_sec"])
        + float(operators["K"]) * float(operator_profile["keystroke_sec"])
        + float(operators["W_sec"])
    )
    return round(total, 4)


def compute_interaction_steps(operators: dict[str, int | float]) -> int:
    """Calcula o total de passos de interação (M + P + H + K) do fluxo."""
    return (
        int(operators["M"])
        + int(operators["P"])
        + int(operators["H"])
        + int(operators["K"])
    )


def _compute_reduction_pct(legacy_value: float, saved_value: float) -> float:
    """Calcula a redução percentual com proteção contra divisão por zero."""
    if legacy_value <= 0.0:
        return 0.0
    return round((saved_value / legacy_value) * 100.0, 2)


def evaluate_klm_budget(
    klm_path: Path,
    min_reduction_pct: float = 0.0,
    schemas_dir: Path | None = None,
) -> KlmReport:
    """Valida klm-budget.yaml contra seu schema e calcula métricas KLM-GOMS e fluidez moderna."""
    data, issues = validate_yaml_against_schema(
        klm_path,
        SCHEMA_FILES["klm_budget"],
        rel_label=str(klm_path),
        schemas_dir=schemas_dir,
    )
    if issues or data is None:
        details = "; ".join(issue.message for issue in issues)
        raise ValueError(f"Arquivo KLM inválido ({klm_path}): {details}")

    profile: dict[str, float] = {
        "keystroke_sec": float(data["operator_profile"]["keystroke_sec"]),
        "point_sec": float(data["operator_profile"]["point_sec"]),
        "homing_sec": float(data["operator_profile"]["homing_sec"]),
        "mental_prep_sec": float(data["operator_profile"]["mental_prep_sec"]),
    }

    task_results: list[TaskKlmResult] = []
    for task in data["tasks"]:
        legacy_flow = task["legacy_flow"]
        target_flow = task["target_flow"]

        legacy_ops = legacy_flow["operators"]
        target_ops = target_flow["operators"]

        legacy_time = compute_flow_time_sec(legacy_ops, profile)
        target_time = compute_flow_time_sec(target_ops, profile)
        saved_time = round(legacy_time - target_time, 4)
        reduction_pct = _compute_reduction_pct(legacy_time, saved_time)

        legacy_switches = int(legacy_flow["screen_switches"])
        target_switches = int(target_flow["screen_switches"])
        switches_saved = legacy_switches - target_switches
        switches_reduction_pct = _compute_reduction_pct(
            float(legacy_switches),
            float(switches_saved),
        )

        legacy_steps = compute_interaction_steps(legacy_ops)
        target_steps = compute_interaction_steps(target_ops)

        legacy_homing = int(legacy_ops["H"])
        target_homing = int(target_ops["H"])
        homing_saved = legacy_homing - target_homing

        # Regressão avalia exclusivamente o tempo total do fluxo (nunca penaliza H ou P isoladamente).
        is_regression = target_time > legacy_time
        meets_recommended = (reduction_pct >= RECOMMENDED_REDUCTION_PCT) and (not is_regression)

        task_results.append(
            TaskKlmResult(
                task_id=str(task["id"]),
                name=str(task["name"]),
                legacy_time_sec=legacy_time,
                target_time_sec=target_time,
                time_saved_sec=saved_time,
                time_reduction_pct=reduction_pct,
                legacy_screen_switches=legacy_switches,
                target_screen_switches=target_switches,
                screen_switches_saved=switches_saved,
                screen_switches_reduction_pct=switches_reduction_pct,
                legacy_interaction_steps=legacy_steps,
                target_interaction_steps=target_steps,
                legacy_homing=legacy_homing,
                target_homing=target_homing,
                homing_saved=homing_saved,
                is_regression=is_regression,
                meets_recommended_target=meets_recommended,
            )
        )

    total_legacy = round(sum(t.legacy_time_sec for t in task_results), 4)
    total_target = round(sum(t.target_time_sec for t in task_results), 4)
    total_saved = round(total_legacy - total_target, 4)
    total_reduction_pct = _compute_reduction_pct(total_legacy, total_saved)

    total_legacy_switches = sum(t.legacy_screen_switches for t in task_results)
    total_target_switches = sum(t.target_screen_switches for t in task_results)
    total_switches_saved = total_legacy_switches - total_target_switches
    total_switches_reduction_pct = _compute_reduction_pct(
        float(total_legacy_switches),
        float(total_switches_saved),
    )

    total_legacy_steps = sum(t.legacy_interaction_steps for t in task_results)
    total_target_steps = sum(t.target_interaction_steps for t in task_results)

    total_legacy_homing = sum(t.legacy_homing for t in task_results)
    total_target_homing = sum(t.target_homing for t in task_results)
    total_homing_saved = total_legacy_homing - total_target_homing

    has_regression = (total_target > total_legacy) or any(t.is_regression for t in task_results)
    meets_recommended = (total_reduction_pct >= RECOMMENDED_REDUCTION_PCT) and (
        not has_regression
    )
    meets_min = total_reduction_pct >= min_reduction_pct

    return KlmReport(
        workspace_id=str(data["workspace_id"]),
        operator_profile=profile,
        tasks=task_results,
        total_legacy_time_sec=total_legacy,
        total_target_time_sec=total_target,
        total_time_saved_sec=total_saved,
        total_time_reduction_pct=total_reduction_pct,
        total_legacy_screen_switches=total_legacy_switches,
        total_target_screen_switches=total_target_switches,
        total_screen_switches_saved=total_switches_saved,
        total_screen_switches_reduction_pct=total_switches_reduction_pct,
        total_legacy_interaction_steps=total_legacy_steps,
        total_target_interaction_steps=total_target_steps,
        total_legacy_homing=total_legacy_homing,
        total_target_homing=total_target_homing,
        total_homing_saved=total_homing_saved,
        has_regression=has_regression,
        meets_recommended_target=meets_recommended,
        min_reduction_pct=min_reduction_pct,
        meets_min_reduction=meets_min,
    )


def format_klm_markdown(report: KlmReport) -> str:
    """Gera relatório Markdown legível com comparativo KLM-GOMS por tarefa e consolidado."""
    status = "REGRESSÃO" if report.has_regression else (
        "META RECOMENDADA ATINGIDA (>=30%)"
        if report.meets_recommended_target
        else "SEM REGRESSÃO (ABAIXO DE 30%)"
    )

    lines = [
        f"# Orçamento KLM-GOMS — {report.workspace_id}",
        "",
        f"- **Status ergonômico:** {status}",
        (
            f"- **Perfil do operador:** K={report.operator_profile['keystroke_sec']:.2f}s, "
            f"P={report.operator_profile['point_sec']:.2f}s, "
            f"H={report.operator_profile['homing_sec']:.2f}s, "
            f"M={report.operator_profile['mental_prep_sec']:.2f}s"
        ),
        (
            f"- **Fluidez de navegação:** trocas de tela reduzidas em "
            f"{report.total_screen_switches_reduction_pct:.2f}% "
            f"({report.total_legacy_screen_switches} → {report.total_target_screen_switches}); "
            f"passos de interação: {report.total_legacy_interaction_steps} → {report.total_target_interaction_steps}"
        ),
        "",
        "| Tarefa | Legado (s) | Alvo (s) | Economia (s) | Redução (%) | Trocas de Tela | Passos | Homing (H) | Status |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]

    for task in report.tasks:
        task_status = (
            "REGRESSÃO"
            if task.is_regression
            else ("PASS (>=30%)" if task.meets_recommended_target else "WARN (<30%)")
        )
        lines.append(
            f"| {task.task_id}: {task.name} | "
            f"{task.legacy_time_sec:.2f} | "
            f"{task.target_time_sec:.2f} | "
            f"{task.time_saved_sec:.2f} | "
            f"{task.time_reduction_pct:.2f}% | "
            f"{task.legacy_screen_switches} → {task.target_screen_switches} ({task.screen_switches_reduction_pct:.0f}%) | "
            f"{task.legacy_interaction_steps} → {task.target_interaction_steps} | "
            f"{task.legacy_homing} → {task.target_homing} | "
            f"{task_status} |"
        )

    lines.append(
        f"| **TOTAL** | "
        f"**{report.total_legacy_time_sec:.2f}** | "
        f"**{report.total_target_time_sec:.2f}** | "
        f"**{report.total_time_saved_sec:.2f}** | "
        f"**{report.total_time_reduction_pct:.2f}%** | "
        f"**{report.total_legacy_screen_switches} → {report.total_target_screen_switches} "
        f"({report.total_screen_switches_reduction_pct:.0f}%)** | "
        f"**{report.total_legacy_interaction_steps} → {report.total_target_interaction_steps}** | "
        f"**{report.total_legacy_homing} → {report.total_target_homing}** | "
        f"**{status}** |"
    )
    return "\n".join(lines)


def _format_klm_text(report: KlmReport) -> str:
    """Formata saída resumida para terminal."""
    lines = [
        f"KLM-GOMS [{report.workspace_id}]",
        (
            f"Total: {report.total_legacy_time_sec:.2f}s -> {report.total_target_time_sec:.2f}s "
            f"(economia {report.total_time_saved_sec:.2f}s / {report.total_time_reduction_pct:.2f}%)"
        ),
        (
            f"Trocas de tela: {report.total_legacy_screen_switches} -> "
            f"{report.total_target_screen_switches} "
            f"(economia {report.total_screen_switches_saved} / {report.total_screen_switches_reduction_pct:.2f}%)"
        ),
        (
            f"Passos de interação (M+P+H+K): {report.total_legacy_interaction_steps} -> "
            f"{report.total_target_interaction_steps}"
        ),
        (
            f"Homing (H): {report.total_legacy_homing} -> {report.total_target_homing} "
            f"(economia {report.total_homing_saved})"
        ),
        (
            f"Regressão: {'SIM' if report.has_regression else 'NÃO'} | "
            f"Meta recomendada (>=30%): {'SIM' if report.meets_recommended_target else 'NÃO'}"
        ),
    ]
    return "\n".join(lines)


def _build_arg_parser() -> argparse.ArgumentParser:
    """Constrói o parser CLI para execução direta de scripts/klm_calc.py."""
    parser = argparse.ArgumentParser(
        description="Calcula orçamento ergonômico KLM-GOMS a partir de klm-budget.yaml."
    )
    parser.add_argument(
        "klm_budget_yaml",
        type=Path,
        help="Caminho para o arquivo klm-budget.yaml.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emite resultado completo em JSON.",
    )
    parser.add_argument(
        "--markdown",
        action="store_true",
        dest="as_markdown",
        help="Emite relatório formatado em Markdown.",
    )
    parser.add_argument(
        "--fail-on-regression",
        action="store_true",
        help="Retorna código de saída 1 caso exista regressão de tempo em qualquer tarefa.",
    )
    parser.add_argument(
        "--min-reduction",
        type=float,
        default=0.0,
        help="Percentual mínimo de redução exigido (padrão: 0.0).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Ponto de entrada CLI da calculadora KLM-GOMS."""
    configure_utf8_stdio()
    parser = _build_arg_parser()
    args = parser.parse_args(argv)

    try:
        report = evaluate_klm_budget(
            klm_path=resolve_user_path(args.klm_budget_yaml),
            min_reduction_pct=args.min_reduction,
        )
    except (FileNotFoundError, ValueError) as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 1

    if args.as_json:
        print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    elif args.as_markdown:
        print(format_klm_markdown(report))
    else:
        print(_format_klm_text(report))

    if args.fail_on_regression and report.has_regression:
        return 1
    if not report.meets_min_reduction:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
