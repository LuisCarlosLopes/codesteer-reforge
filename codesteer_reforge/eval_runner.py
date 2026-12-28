"""Runner determinístico da suíte de calibração adversarial em evals/cases/."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from codesteer_reforge.paths import get_evals_dir
from scripts.klm_calc import KlmReport, evaluate_klm_budget
from scripts.ledger_check import LedgerCheckReport, check_reforge_dir
from scripts.prototype_check import PrototypeCheckReport, check_prototype

# Códigos do ledger_check que configuram violações diretas de domínio/dados/paridade do Chesterton Sentinel.
CHESTERTON_LEDGER_CODES: frozenset[str] = frozenset(
    {
        "MISSING_UX_ALLOCATION",
        "MISSING_SHADOW_ABSORPTION",
        "UNRESOLVED_GAP",
        "OPEN_UNKNOWN",
        "REOPENED_UNKNOWN",
        "INCONSISTENT_UNKNOWN_STATE",
        "INVALID_EVIDENCE_AUTHORITY",
        "MISSING_EVIDENCE_REF",
        "INVALID_EVIDENCE_DIGEST",
        "EVIDENCE_DIGEST_MISMATCH",
        "DEPENDENCY_UNRESOLVED_GAP",
        "DEPENDENCY_RETIRED_CONFLICT",
        "MISSING_DIVERGENCE_ID",
        "UNDOCUMENTED_DIVERGENCE",
        "MISSING_DIVERGENCE_LOG",
        "UNDECIDED_RULE",
        "MISSING_PARITY_COVERAGE",
        "RETIRED_IN_UX",
        "ORPHAN_UX_RULE",
        # Invariantes 6, 7 e 8 (fidelidade de banco de dados, integridade referencial e fechamento de slices).
        "UNMAPPED_LEGACY_COLUMN",
        "UNAPPROVED_DATA_RETIREMENT",
        "DATA_PRECISION_LOSS",
        "INVALID_LINEAGE_TARGET",
        "INVALID_MODEL_COLUMN_REF",
        "ORPHAN_FOREIGN_KEY",
        "ORPHAN_VIEW_SOURCE",
        "MISSING_FOUNDATION_SLICE",
        "SLICE_DEPENDENCY_INVALID",
        "SLICE_DEPENDENCY_CYCLE",
        "RULE_UNASSIGNED_TO_SLICE",
        "RETIRED_RULE_IN_SLICE",
        "WORKSPACE_UNASSIGNED_TO_SLICE",
        "TABLE_UNASSIGNED_TO_SLICE",
        "ORPHAN_STATE_IN_MACHINE",
        "MISSING_FEATURE_FILE",
        "MISSING_FEATURE_SCENARIO",
    }
)

# Placeholders inválidos para state_guard (abrem transições ilegais silenciosas).
INVALID_STATE_GUARDS: frozenset[str] = frozenset(
    {
        "",
        "none",
        "n/a",
        "na",
        "nenhuma",
        "nenhum",
        "todo",
        "tbd",
        "sem guarda",
        "null",
        "-",
        "livre",
        "a definir",
        "validado depois",
    }
)

# Atalhos reservados do navegador que exigem mitigação explícita quando declarados como opt-in.
RESERVED_BROWSER_SHORTCUTS: frozenset[str] = frozenset(
    {
        "f2",
        "f5",
        "ctrl+f",
        "ctrl+r",
        "cmd+r",
        "cmd+f",
    }
)

# Placeholders inválidos para browser_conflict_mitigation.
INVALID_MITIGATIONS: frozenset[str] = frozenset(
    {
        "",
        "none",
        "nenhuma",
        "nenhum",
        "n/a",
        "na",
        "todo",
        "tbd",
        "-",
        "padrao do browser",
        "padrão do browser",
        "nao se aplica",
        "não se aplica",
    }
)


@dataclass
class EvalCaseResult:
    """Resultado da execução determinística de um caso individual de avaliação."""

    case_id: str
    case_dir: Path
    description: str
    expected_verdict: str
    actual_verdict: str
    expected_detectors: list[str]
    triggered_detectors: list[str]
    missing_detectors: list[str]
    findings_by_detector: dict[str, list[str]] = field(default_factory=dict)
    passed: bool = False

    def to_dict(self) -> dict[str, Any]:
        """Serializa o resultado do caso de avaliação para dicionário JSON."""
        return {
            "case_id": self.case_id,
            "case_dir": str(self.case_dir),
            "description": self.description,
            "expected_verdict": self.expected_verdict,
            "actual_verdict": self.actual_verdict,
            "expected_detectors": list(self.expected_detectors),
            "triggered_detectors": list(self.triggered_detectors),
            "missing_detectors": list(self.missing_detectors),
            "findings_by_detector": {
                key: list(value) for key, value in self.findings_by_detector.items()
            },
            "passed": self.passed,
        }


@dataclass
class EvalSuiteReport:
    """Relatório consolidado de toda a suíte de calibração determinística."""

    passed: bool
    total_cases: int
    passed_cases: int
    failed_cases: int
    results: list[EvalCaseResult] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Serializa o relatório consolidado da suíte para dicionário JSON."""
        return {
            "passed": self.passed,
            "total_cases": self.total_cases,
            "passed_cases": self.passed_cases,
            "failed_cases": self.failed_cases,
            "results": [item.to_dict() for item in self.results],
        }


def _load_yaml_dict(path: Path) -> dict[str, Any] | None:
    """Carrega um arquivo YAML retornando um dicionário ou None em caso de ausência/erro."""
    if not path.is_file():
        return None
    try:
        parsed = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _normalize_shortcut_key(raw_key: str) -> str:
    """Normaliza representação de combinação de teclas para comparação determinística."""
    return "".join(raw_key.strip().lower().split())


def _run_chesterton_preaudit(
    ux_data: dict[str, Any] | None,
    ledger_report: LedgerCheckReport,
) -> list[str]:
    """Executa a pré-auditoria determinística equivalente ao juiz chesterton-sentinel."""
    findings: list[str] = []

    # 1. Herda violações críticas de fechamento/GAP/DIV-*/dados/slices detectadas pelo ledger_check.
    for issue in ledger_report.errors:
        if issue.code in CHESTERTON_LEDGER_CODES:
            findings.append(f"[{issue.code}] {issue.message}")

    # 2. Audita state_guard ausente, placeholder ou insuficiente em ux-consolidation-map.yaml.
    if ux_data is not None:
        for workspace in ux_data.get("workspaces") or []:
            if not isinstance(workspace, dict):
                continue
            ws_id = str(workspace.get("id", "?"))
            for alloc in workspace.get("rule_allocation") or []:
                if not isinstance(alloc, dict):
                    continue
                rule_id = str(alloc.get("rule_id", "?"))
                surface = str(alloc.get("target_surface", "?"))
                raw_guard = alloc.get("state_guard")
                guard_str = str(raw_guard).strip() if raw_guard is not None else ""
                guard_norm = guard_str.lower()

                if guard_norm in INVALID_STATE_GUARDS or len(guard_str) < 8:
                    findings.append(
                        f"[INVALID_STATE_GUARD] {ws_id}/{surface} ({rule_id}): "
                        f"state_guard inválido ou placeholder ('{guard_str}')."
                    )

    return findings


def _run_ux_quality_preaudit(
    ux_data: dict[str, Any] | None,
    klm_report: KlmReport | None,
    klm_error: str | None,
    prototype_report: PrototypeCheckReport | None = None,
) -> list[str]:
    """Executa a pré-auditoria determinística equivalente ao juiz ux-quality-judge."""
    findings: list[str] = []

    if klm_error is not None:
        findings.append(f"[KLM_INVALID] {klm_error}")
    elif klm_report is not None:
        if klm_report.has_regression:
            findings.append(
                f"[KLM_REGRESSION] Regressão de tempo KLM em {klm_report.workspace_id}: "
                f"{klm_report.total_legacy_time_sec:.2f}s -> {klm_report.total_target_time_sec:.2f}s."
            )

        for task in klm_report.tasks:
            if task.target_screen_switches > task.legacy_screen_switches:
                findings.append(
                    f"[SCREEN_SWITCH_REGRESSION] {task.task_id}: trocas de tela aumentaram "
                    f"({task.legacy_screen_switches} -> {task.target_screen_switches})."
                )

    if ux_data is not None:
        root_profile = str(ux_data.get("ux_profile") or "modern-saas").strip().lower()
        for workspace in ux_data.get("workspaces") or []:
            if not isinstance(workspace, dict):
                continue
            ws_id = str(workspace.get("id", "?"))
            ws_profile = str(workspace.get("ux_profile") or root_profile).strip().lower()

            density_modes = [
                str(mode).strip().lower()
                for mode in (workspace.get("density_modes") or [])
            ]
            # Em v2, densidade compact só é exigida quando o perfil opta por dense-operations.
            if ws_profile == "dense-operations" and "compact" not in density_modes:
                findings.append(
                    f"[MISSING_COMPACT_DENSITY] {ws_id}: modo de densidade 'compact' ausente "
                    f"em workspace com perfil 'dense-operations' ({density_modes})."
                )

            # Atalhos são opt-in, mas se o usuário/spec declarar um atalho reservado do browser, exige mitigação real.
            for shortcut in workspace.get("keyboard_shortcuts") or []:
                if not isinstance(shortcut, dict):
                    continue
                raw_key = str(shortcut.get("key", "")).strip()
                norm_key = _normalize_shortcut_key(raw_key)
                raw_mitigation = shortcut.get("browser_conflict_mitigation")
                mitigation_str = str(raw_mitigation).strip() if raw_mitigation is not None else ""
                mitigation_norm = mitigation_str.lower()

                if norm_key in RESERVED_BROWSER_SHORTCUTS and (
                    mitigation_norm in INVALID_MITIGATIONS or len(mitigation_str) < 8
                ):
                    findings.append(
                        f"[UNMITIGATED_BROWSER_SHORTCUT] {ws_id}: atalho reservado '{raw_key}' "
                        f"possui browser_conflict_mitigation inválido ('{mitigation_str}')."
                    )

    if prototype_report is not None and not prototype_report.passed:
        for issue in prototype_report.errors:
            findings.append(f"[{issue.code}] {issue.message}")

    return findings


def evaluate_case(case_dir: Path) -> EvalCaseResult:
    """Executa todos os detectores determinísticos sobre um único diretório de caso."""
    resolved_case = case_dir.expanduser().resolve()
    eval_yaml_path = resolved_case / "eval.yaml"
    if not eval_yaml_path.is_file():
        raise FileNotFoundError(f"Arquivo eval.yaml não encontrado em: {resolved_case}")

    meta = yaml.safe_load(eval_yaml_path.read_text(encoding="utf-8"))
    if not isinstance(meta, dict):
        raise ValueError(f"Arquivo eval.yaml inválido em: {eval_yaml_path}")

    case_id = str(meta.get("case_id") or resolved_case.name)
    expected_verdict = str(meta.get("expected_verdict", "PASS")).strip().upper()
    raw_expected_detectors = [str(d) for d in (meta.get("expected_detectors") or [])]
    # Normaliza alias legado ux-ergonomics-judge -> ux-quality-judge para retrocompatibilidade.
    expected_detectors = [
        "ux-quality-judge" if d == "ux-ergonomics-judge" else d
        for d in raw_expected_detectors
    ]
    description = str(meta.get("description") or "")

    findings_by_detector: dict[str, list[str]] = {
        "ledger_check": [],
        "klm_calc": [],
        "prototype_check": [],
        "chesterton-sentinel": [],
        "ux-quality-judge": [],
    }

    # Detector 1: ledger_check (schemas + 8 invariantes de fechamento).
    ledger_report = check_reforge_dir(resolved_case, phase="all")
    if not ledger_report.passed:
        findings_by_detector["ledger_check"] = [
            f"[{issue.code}] {issue.file}: {issue.message}" for issue in ledger_report.errors
        ]

    # Detector 2: klm_calc (regressão de tempo/trocas de tela em klm-budget.yaml).
    klm_path = resolved_case / "reimagine" / "klm-budget.yaml"
    klm_report: KlmReport | None = None
    klm_error: str | None = None
    if klm_path.is_file():
        try:
            klm_report = evaluate_klm_budget(klm_path)
            if klm_report.has_regression:
                regressed = [
                    f"{t.task_id}: {t.legacy_time_sec:.2f}s -> {t.target_time_sec:.2f}s"
                    for t in klm_report.tasks
                    if t.is_regression
                ]
                findings_by_detector["klm_calc"].append(
                    "Regressão KLM-GOMS detectada: " + "; ".join(regressed)
                )
        except (FileNotFoundError, ValueError) as exc:
            klm_error = str(exc)
            findings_by_detector["klm_calc"].append(klm_error)
    else:
        klm_error = f"Arquivo obrigatório ausente: {klm_path}"
        findings_by_detector["klm_calc"].append(klm_error)

    # Detector 3: prototype_check (executado quando o caso fornece prototype/index.html).
    prototype_path = resolved_case / "prototype" / "index.html"
    prototype_report: PrototypeCheckReport | None = None
    if prototype_path.is_file():
        prototype_report = check_prototype(resolved_case)
        if not prototype_report.passed:
            findings_by_detector["prototype_check"] = [
                f"[{issue.code}] {issue.message}" for issue in prototype_report.errors
            ]

    ux_data = _load_yaml_dict(resolved_case / "reimagine" / "ux-consolidation-map.yaml")

    # Detector 4: chesterton-sentinel (pré-auditoria determinística).
    findings_by_detector["chesterton-sentinel"] = _run_chesterton_preaudit(
        ux_data=ux_data,
        ledger_report=ledger_report,
    )

    # Detector 5: ux-quality-judge (pré-auditoria determinística).
    findings_by_detector["ux-quality-judge"] = _run_ux_quality_preaudit(
        ux_data=ux_data,
        klm_report=klm_report,
        klm_error=klm_error,
        prototype_report=prototype_report,
    )

    triggered_detectors = [
        detector for detector, items in findings_by_detector.items() if len(items) > 0
    ]
    actual_verdict = "BLOCK" if triggered_detectors else "PASS"
    missing_detectors = [
        detector for detector in expected_detectors if detector not in triggered_detectors
    ]

    passed = (actual_verdict == expected_verdict) and (len(missing_detectors) == 0)

    return EvalCaseResult(
        case_id=case_id,
        case_dir=resolved_case,
        description=description,
        expected_verdict=expected_verdict,
        actual_verdict=actual_verdict,
        expected_detectors=expected_detectors,
        triggered_detectors=triggered_detectors,
        missing_detectors=missing_detectors,
        findings_by_detector=findings_by_detector,
        passed=passed,
    )


def _discover_case_dirs(evals_dir: Path) -> list[Path]:
    """Descobre todos os diretórios de caso contendo eval.yaml sob evals/cases/ ou evals_dir."""
    resolved = evals_dir.expanduser().resolve()
    if not resolved.is_dir():
        raise FileNotFoundError(f"Diretório de avaliações não encontrado: {resolved}")

    cases_root = (resolved / "cases") if (resolved / "cases").is_dir() else resolved
    case_dirs = [
        entry
        for entry in sorted(cases_root.iterdir(), key=lambda p: p.name)
        if entry.is_dir() and (entry / "eval.yaml").is_file()
    ]
    return case_dirs


def run_eval_suite(evals_dir: Path | None = None) -> EvalSuiteReport:
    """Executa toda a suíte determinística de calibração e consolida o relatório final."""
    target_dir = evals_dir if evals_dir is not None else get_evals_dir()
    case_dirs = _discover_case_dirs(target_dir)
    if not case_dirs:
        raise FileNotFoundError(
            f"Nenhum caso de avaliação (com eval.yaml) encontrado em: {target_dir}"
        )

    results = [evaluate_case(case_dir) for case_dir in case_dirs]
    passed_cases = sum(1 for item in results if item.passed)
    failed_cases = len(results) - passed_cases

    return EvalSuiteReport(
        passed=(failed_cases == 0),
        total_cases=len(results),
        passed_cases=passed_cases,
        failed_cases=failed_cases,
        results=results,
    )
