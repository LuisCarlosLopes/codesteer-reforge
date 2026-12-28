"""Máquina de estados física (.reforge/state.json) e trilha de auditoria (.reforge/trace.jsonl)."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Permite execução direta via `python scripts/trace.py` sem alterar PYTHONPATH.
if __package__ in {None, ""}:
    _ROOT_DIR = Path(__file__).resolve().parent.parent
    if str(_ROOT_DIR) not in sys.path:
        sys.path.insert(0, str(_ROOT_DIR))

from scripts._platform import configure_utf8_stdio, resolve_user_path
from scripts.ledger_check import check_reforge_dir

PHASES: tuple[str, ...] = (
    "init",
    "discovery",
    "reimagine",
    "verification",
    "handoff",
    "completed",
)
GATES: tuple[str, ...] = ("gate_1", "gate_2", "gate_3")
STATE_FILENAME: str = "state.json"
TRACE_FILENAME: str = "trace.jsonl"

GATE_1_REQUIRED_FILES: tuple[str, ...] = ("discovery/rule-ledger.yaml",)
REIMAGINE_REQUIRED_FILES: tuple[str, ...] = (
    "reimagine/rule-decisions.yaml",
    "reimagine/ux-consolidation-map.yaml",
    "reimagine/klm-budget.yaml",
)
GATE_2_REQUIRED_FILES: tuple[str, ...] = (
    "discovery/rule-ledger.yaml",
    "reimagine/rule-decisions.yaml",
    "reimagine/ux-consolidation-map.yaml",
    "reimagine/klm-budget.yaml",
    "verification/parity-matrix.yaml",
    "prototype/index.html",
)
JUDGE_FILES: tuple[str, ...] = (
    "verification/chesterton-judgement.md",
    "verification/ux-judgement.md",
    "verification/ux-quality-judgement.md",
)
JUDGE_OUTPUT_FILES: dict[str, str] = {
    "chesterton-sentinel": "verification/chesterton-judgement.md",
    "ux-quality-judge": "verification/ux-judgement.md",
    "ux-ergonomics-judge": "verification/ux-judgement.md",
}

# Detecta veredito BLOCK explícito em relatórios de juízes adversariais (read-only),
# incluindo o formato oficial '- **Veredito Final:** `BLOCK`'.
JUDGE_BLOCK_PATTERN: re.Pattern[str] = re.compile(
    r"(?:veredito(?:\s+final)?|final\s+verdict|verdict|status)\s*[\*_]*\s*[:\-]\s*[\*`_\s]*BLOCK\b",
    re.IGNORECASE,
)
JUDGE_VERDICT_PATTERN: re.Pattern[str] = re.compile(
    r"(?:veredito(?:\s+final)?|final\s+verdict|verdict|status)\s*[\*_]*\s*[:\-]\s*[\*`_\s]*(PASS|WARN|BLOCK)\b",
    re.IGNORECASE,
)


def is_gate_approved(gate_entry: Any) -> bool:
    """Retorna True se o gate estiver aprovado usando 'status' como fonte de verdade."""
    if not isinstance(gate_entry, dict):
        return False
    status = gate_entry.get("status")
    if isinstance(status, str):
        return status == "approved"
    return bool(gate_entry.get("approved", False))


def utc_now_iso() -> str:
    """Retorna o timestamp UTC real em formato ISO-8601."""
    return datetime.now(timezone.utc).isoformat()


def compute_file_sha256(path: Path) -> str:
    """Calcula o hash SHA-256 hexadecimal real de um arquivo local."""
    resolved = resolve_user_path(path)
    if not resolved.is_file():
        raise FileNotFoundError(f"Arquivo não encontrado para cálculo de SHA-256: {path}")

    digest = hashlib.sha256()
    with resolved.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_state(reforge_dir: Path) -> dict[str, Any]:
    """Carrega o estado físico salvo em .reforge/state.json."""
    state_path = resolve_user_path(reforge_dir) / STATE_FILENAME
    if not state_path.is_file():
        raise FileNotFoundError(f"Arquivo de estado não encontrado: {state_path}")
    return json.loads(state_path.read_text(encoding="utf-8"))


def save_state(reforge_dir: Path, state: dict[str, Any]) -> None:
    """Persiste o estado físico em .reforge/state.json com timestamp UTC atualizado e LF fixo."""
    resolved_dir = resolve_user_path(reforge_dir)
    resolved_dir.mkdir(parents=True, exist_ok=True)
    state["updated_at"] = utc_now_iso()
    state_path = resolved_dir / STATE_FILENAME
    state_path.write_text(
        json.dumps(state, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def append_trace_event(
    reforge_dir: Path,
    event_type: str,
    phase: str,
    actor: str,
    details: dict[str, Any] | None = None,
    artifacts: list[Path] | None = None,
) -> dict[str, Any]:
    """Acrescenta um evento estruturado com timestamps UTC e hashes SHA-256 ao trace.jsonl."""
    resolved_dir = resolve_user_path(reforge_dir)
    resolved_dir.mkdir(parents=True, exist_ok=True)

    artifact_records: list[dict[str, Any]] = []
    for artifact in artifacts or []:
        expanded_artifact = artifact.expanduser()
        artifact_path = (
            expanded_artifact if expanded_artifact.is_absolute() else (resolved_dir / expanded_artifact)
        )
        resolved_artifact = artifact_path.resolve()
        try:
            display_path = resolved_artifact.relative_to(resolved_dir).as_posix()
        except ValueError:
            display_path = str(resolved_artifact)

        if resolved_artifact.is_file():
            artifact_records.append(
                {
                    "path": display_path,
                    "exists": True,
                    "sha256": compute_file_sha256(resolved_artifact),
                }
            )
        else:
            artifact_records.append(
                {
                    "path": display_path,
                    "exists": False,
                    "sha256": None,
                }
            )

    event: dict[str, Any] = {
        "timestamp": utc_now_iso(),
        "event_type": event_type,
        "phase": phase,
        "actor": actor,
        "details": details or {},
        "artifacts": artifact_records,
    }

    trace_path = resolved_dir / TRACE_FILENAME
    with trace_path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(event, ensure_ascii=False) + "\n")

    return event


def initialize_state(
    reforge_dir: Path,
    project: str,
    repo_path: Path,
    adapter_name: str,
    atlas_indexed: bool,
    module: str | None = None,
) -> dict[str, Any]:
    """Inicializa state.json e registra o evento inicial em trace.jsonl."""
    resolved_dir = resolve_user_path(reforge_dir)
    resolved_repo = resolve_user_path(repo_path)
    resolved_dir.mkdir(parents=True, exist_ok=True)
    now = utc_now_iso()

    state: dict[str, Any] = {
        "version": 1,
        "project": project,
        "repo_path": str(resolved_repo),
        "adapter": adapter_name,
        "atlas_indexed": bool(atlas_indexed),
        "current_phase": "init",
        "created_at": now,
        "updated_at": now,
        "gates": {
            "gate_1": {
                "status": "pending",
                "approved": False,
                "approved_by": None,
                "approved_at": None,
                "notes": "",
            },
            "gate_2": {
                "status": "pending",
                "approved": False,
                "approved_by": None,
                "approved_at": None,
                "notes": "",
            },
            "gate_3": {
                "status": "pending",
                "approved": False,
                "approved_by": None,
                "approved_at": None,
                "notes": "",
                "slices": {},
            },
        },
        "phase_history": [
            {
                "phase": "init",
                "entered_at": now,
                "actor": "reforge-orchestrator",
            }
        ],
    }
    if module:
        state["module"] = module

    save_state(resolved_dir, state)
    details: dict[str, Any] = {
        "project": project,
        "repo_path": str(resolved_repo),
        "adapter": adapter_name,
        "atlas_indexed": bool(atlas_indexed),
    }
    if module:
        details["module"] = module
    append_trace_event(
        reforge_dir=resolved_dir,
        event_type="session_initialized",
        phase="init",
        actor="reforge-orchestrator",
        details=details,
        artifacts=[resolved_dir / STATE_FILENAME],
    )
    return state


def _check_judgements_not_blocked(reforge_dir: Path) -> list[str]:
    """Verifica se relatórios dos juízes adversariais existentes não emitiram veredito BLOCK."""
    violations: list[str] = []
    for rel_judge in JUDGE_FILES:
        judge_path = reforge_dir / rel_judge
        if judge_path.is_file():
            content = judge_path.read_text(encoding="utf-8")
            if JUDGE_BLOCK_PATTERN.search(content):
                violations.append(
                    f"Veredito BLOCK detectado em {rel_judge}; resolva os bloqueios antes do Gate 2."
                )
    return violations


def record_judgement(
    reforge_dir: Path,
    judge: str,
    content: str,
    actor: str = "reforge-orchestrator",
) -> dict[str, Any]:
    """Persiste parecer Markdown de juiz 100% read-only, valida veredito e registra em trace.jsonl."""
    if judge not in JUDGE_OUTPUT_FILES:
        valid = ", ".join(sorted(JUDGE_OUTPUT_FILES.keys()))
        raise ValueError(f"Juiz inválido '{judge}'. Use um de: {valid}")

    normalized_content = content.strip()
    if not normalized_content:
        raise ValueError("Conteúdo do parecer do juiz não pode estar vazio.")

    matches = list(JUDGE_VERDICT_PATTERN.finditer(normalized_content))
    if not matches:
        raise ValueError(
            f"Parecer de '{judge}' não contém veredito válido (esperado PASS, WARN ou BLOCK)."
        )

    verdict = matches[-1].group(1).upper()
    blocked = verdict == "BLOCK" or bool(JUDGE_BLOCK_PATTERN.search(normalized_content))
    if blocked:
        verdict = "BLOCK"

    resolved_dir = resolve_user_path(reforge_dir)
    rel_output = JUDGE_OUTPUT_FILES[judge]
    output_path = (resolved_dir / rel_output).resolve()
    if not output_path.is_relative_to(resolved_dir):
        raise ValueError(f"Caminho de saída inseguro para parecer do juiz: {rel_output}")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(normalized_content + "\n", encoding="utf-8", newline="\n")

    current_phase = "verification"
    if (resolved_dir / STATE_FILENAME).is_file():
        state = load_state(resolved_dir)
        current_phase = str(state.get("current_phase", "verification"))

    append_trace_event(
        reforge_dir=resolved_dir,
        event_type="judgement_recorded",
        phase=current_phase,
        actor=actor,
        details={
            "judge": judge,
            "rel_path": rel_output,
            "verdict": verdict,
            "blocked": blocked,
        },
        artifacts=[output_path],
    )

    return {
        "judge": judge,
        "path": str(output_path),
        "verdict": verdict,
        "blocked": blocked,
    }


def validate_gate_preconditions(
    reforge_dir: Path,
    gate: str,
    slice_id: str | None = None,
) -> list[str]:
    """Verifica as pré-condições físicas obrigatórias para aprovação de um Gate HITL."""
    if gate not in GATES:
        return [f"Gate inválido '{gate}'. Use um de: {', '.join(GATES)}"]

    resolved_dir = resolve_user_path(reforge_dir)
    violations: list[str] = []

    if gate == "gate_1":
        missing_gate_1 = [
            rel_file
            for rel_file in GATE_1_REQUIRED_FILES
            if not (resolved_dir / rel_file).is_file()
        ]
        for rel_file in missing_gate_1:
            violations.append(
                f"Gate 1 exige o artefato obrigatório '{rel_file}' em {resolved_dir}."
            )
        if not missing_gate_1:
            report = check_reforge_dir(resolved_dir, phase="discovery")
            if not report.passed:
                for issue in report.errors:
                    violations.append(f"ledger_check [{issue.code}]: {issue.message}")
        return violations

    if gate == "gate_2":
        missing_files = [
            rel_file
            for rel_file in GATE_2_REQUIRED_FILES
            if not (resolved_dir / rel_file).is_file()
        ]
        for rel_file in missing_files:
            violations.append(
                f"Gate 2 exige o artefato obrigatório '{rel_file}' em {resolved_dir}."
            )

        violations.extend(_check_judgements_not_blocked(resolved_dir))

        if not missing_files:
            report = check_reforge_dir(resolved_dir, phase="all")
            if not report.passed:
                for issue in report.errors:
                    violations.append(f"ledger_check [{issue.code}]: {issue.message}")
        return violations

    # Gate 3: registro opcional pós-handoff por fatia entregue após Gate 2 aprovado.
    if not slice_id or not slice_id.strip():
        violations.append("Gate 3 exige o identificador da fatia (slice_id).")

    state_path = resolved_dir / STATE_FILENAME
    if not state_path.is_file():
        violations.append(f"Arquivo de estado não encontrado: {state_path}")
    else:
        state = load_state(resolved_dir)
        if not is_gate_approved(state.get("gates", {}).get("gate_2")):
            violations.append("Gate 3 exige que o Gate 2 esteja aprovado previamente.")

    return violations


def record_gate_approval(
    reforge_dir: Path,
    gate: str,
    approved_by: str,
    notes: str = "",
    approved: bool = True,
    slice_id: str | None = None,
    auto_advance: bool = True,
) -> dict[str, Any]:
    """Registra aprovação ou rejeição de um Gate HITL após validar pré-condições físicas."""
    if gate not in GATES:
        raise ValueError(f"Gate inválido '{gate}'. Use um de: {', '.join(GATES)}")
    if not approved_by.strip():
        raise ValueError("O campo 'approved_by' é obrigatório para registrar decisão de gate.")

    resolved_dir = resolve_user_path(reforge_dir)
    state = load_state(resolved_dir)

    if gate == "gate_3" and (not slice_id or not slice_id.strip()):
        raise ValueError("Gate 3 exige o parâmetro 'slice_id' não vazio.")

    if approved:
        violations = validate_gate_preconditions(resolved_dir, gate, slice_id=slice_id)
        if violations:
            raise ValueError(
                f"Pré-condições físicas do {gate} não atendidas: " + "; ".join(violations)
            )

    now = utc_now_iso()
    decision_status = "approved" if approved else "rejected"
    gate_artifacts: list[Path] = []
    auto_advanced_to: str | None = None
    previous_phase = str(state.get("current_phase", "init"))

    if gate == "gate_1":
        state["gates"]["gate_1"] = {
            "status": decision_status,
            "approved": decision_status == "approved",
            "approved_by": approved_by,
            "approved_at": now,
            "notes": notes,
        }
        gate_artifacts = [resolved_dir / rel for rel in GATE_1_REQUIRED_FILES]
        if approved and auto_advance and previous_phase in {"init", "discovery"}:
            auto_advanced_to = "reimagine"
    elif gate == "gate_2":
        state["gates"]["gate_2"] = {
            "status": decision_status,
            "approved": decision_status == "approved",
            "approved_by": approved_by,
            "approved_at": now,
            "notes": notes,
        }
        gate_artifacts = [resolved_dir / rel for rel in GATE_2_REQUIRED_FILES]
        for rel_judge in JUDGE_FILES:
            judge_path = resolved_dir / rel_judge
            if judge_path.is_file():
                gate_artifacts.append(judge_path)
        if approved and auto_advance and previous_phase in {"reimagine", "verification"}:
            auto_advanced_to = "handoff"
    else:
        if slice_id is None:
            raise ValueError("Gate 3 exige o parâmetro 'slice_id' não vazio.")
        gate_3_state = state["gates"].setdefault(
            "gate_3",
            {
                "status": "pending",
                "approved": False,
                "approved_by": None,
                "approved_at": None,
                "notes": "",
                "slices": {},
            },
        )
        slices = gate_3_state.setdefault("slices", {})
        slices[slice_id] = {
            "status": decision_status,
            "approved": decision_status == "approved",
            "approved_by": approved_by,
            "approved_at": now,
            "notes": notes,
        }
        has_any_approved = any(is_gate_approved(entry) for entry in slices.values())
        gate_3_status = "approved" if has_any_approved else "rejected"
        gate_3_state["status"] = gate_3_status
        gate_3_state["approved"] = gate_3_status == "approved"
        gate_3_state["approved_by"] = approved_by
        gate_3_state["approved_at"] = now
        gate_3_state["notes"] = notes

    if auto_advanced_to is not None:
        state["current_phase"] = auto_advanced_to
        history = state.setdefault("phase_history", [])
        if not history or history[-1].get("phase") != auto_advanced_to:
            history.append(
                {
                    "phase": auto_advanced_to,
                    "entered_at": now,
                    "actor": approved_by,
                }
            )

    save_state(resolved_dir, state)
    event_details: dict[str, Any] = {
        "gate": gate,
        "approved": decision_status == "approved",
        "status": decision_status,
        "notes": notes,
        "slice_id": slice_id,
    }
    if auto_advanced_to is not None:
        event_details["auto_advanced_from"] = previous_phase
        event_details["auto_advanced_to"] = auto_advanced_to

    append_trace_event(
        reforge_dir=resolved_dir,
        event_type="gate_decision",
        phase=str(state.get("current_phase", "init")),
        actor=approved_by,
        details=event_details,
        artifacts=[resolved_dir / STATE_FILENAME, *gate_artifacts],
    )
    return state


def validate_phase_preconditions(reforge_dir: Path, target_phase: str) -> list[str]:
    """Retorna lista de violações físicas que impedem a transição para target_phase."""
    if target_phase not in PHASES:
        return [f"Fase inválida '{target_phase}'. Fases válidas: {', '.join(PHASES)}"]

    resolved_dir = resolve_user_path(reforge_dir)
    state_path = resolved_dir / STATE_FILENAME
    if not state_path.is_file():
        return [f"Arquivo de estado não encontrado: {state_path}"]

    state = load_state(resolved_dir)
    gates = state.get("gates", {})
    violations: list[str] = []

    if target_phase in {"init", "discovery"}:
        return violations

    if target_phase == "reimagine":
        if not is_gate_approved(gates.get("gate_1")):
            violations.append("Fase 'reimagine' exige aprovação prévia do Gate 1.")
        for rel_file in GATE_1_REQUIRED_FILES:
            if not (resolved_dir / rel_file).is_file():
                violations.append(
                    f"Fase 'reimagine' exige artefato físico '{rel_file}' em {resolved_dir}."
                )
        return violations

    if target_phase == "verification":
        if not is_gate_approved(gates.get("gate_1")):
            violations.append("Fase 'verification' exige aprovação prévia do Gate 1.")
        for rel_file in (*GATE_1_REQUIRED_FILES, *REIMAGINE_REQUIRED_FILES):
            if not (resolved_dir / rel_file).is_file():
                violations.append(
                    f"Fase 'verification' exige artefato físico '{rel_file}' em {resolved_dir}."
                )
        return violations

    if target_phase == "handoff":
        if not is_gate_approved(gates.get("gate_2")):
            violations.append("Fase 'handoff' exige aprovação prévia do Gate 2.")
        violations.extend(validate_gate_preconditions(resolved_dir, "gate_2"))
        return violations

    if target_phase == "completed":
        if not is_gate_approved(gates.get("gate_2")):
            violations.append("Fase 'completed' exige aprovação prévia do Gate 2.")
        violations.extend(validate_gate_preconditions(resolved_dir, "gate_2"))
        return violations

    return violations


def advance_phase(
    reforge_dir: Path,
    target_phase: str,
    actor: str = "reforge-orchestrator",
) -> dict[str, Any]:
    """Avança a fase atual em state.json somente se todas as pré-condições físicas passarem."""
    resolved_dir = resolve_user_path(reforge_dir)
    violations = validate_phase_preconditions(resolved_dir, target_phase)
    if violations:
        raise ValueError(
            f"Não é possível avançar para a fase '{target_phase}': " + "; ".join(violations)
        )

    state = load_state(resolved_dir)
    previous_phase = str(state.get("current_phase", "init"))
    now = utc_now_iso()

    state["current_phase"] = target_phase
    history = state.setdefault("phase_history", [])
    if not history or history[-1].get("phase") != target_phase:
        history.append(
            {
                "phase": target_phase,
                "entered_at": now,
                "actor": actor,
            }
        )

    save_state(resolved_dir, state)
    append_trace_event(
        reforge_dir=resolved_dir,
        event_type="phase_advanced",
        phase=target_phase,
        actor=actor,
        details={
            "from_phase": previous_phase,
            "to_phase": target_phase,
        },
        artifacts=[resolved_dir / STATE_FILENAME],
    )
    return state


def _build_arg_parser() -> argparse.ArgumentParser:
    """Constrói o parser CLI com subcomandos init, event, gate, advance e status."""
    parser = argparse.ArgumentParser(
        description="Gerencia máquina de estados (.reforge/state.json) e trace.jsonl."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # Subcomando: init
    init_parser = subparsers.add_parser("init", help="Inicializa .reforge/state.json.")
    init_parser.add_argument("--reforge-dir", type=Path, required=True)
    init_parser.add_argument("--project", required=True)
    init_parser.add_argument("--repo", type=Path, required=True)
    init_parser.add_argument("--adapter", default="default_atlas")
    init_parser.add_argument("--atlas-indexed", action="store_true")

    # Subcomando: event
    event_parser = subparsers.add_parser("event", help="Registra um evento em trace.jsonl.")
    event_parser.add_argument("--reforge-dir", type=Path, required=True)
    event_parser.add_argument("--type", dest="event_type", required=True)
    event_parser.add_argument("--phase", required=True)
    event_parser.add_argument("--actor", required=True)
    event_parser.add_argument("--details-json", default="{}")
    event_parser.add_argument("--artifact", action="append", type=Path, default=[])

    # Subcomando: gate
    gate_parser = subparsers.add_parser("gate", help="Registra decisão de Gate HITL.")
    gate_parser.add_argument("--reforge-dir", type=Path, required=True)
    gate_parser.add_argument("--gate", choices=GATES, required=True)
    gate_parser.add_argument("--approved-by", required=True)
    gate_parser.add_argument("--notes", default="")
    gate_parser.add_argument("--reject", action="store_true")
    gate_parser.add_argument("--slice-id", default=None)
    gate_parser.add_argument("--no-auto-advance", action="store_true")

    # Subcomando: judgement
    judge_parser = subparsers.add_parser(
        "judgement",
        help="Persiste parecer Markdown retornado por um juiz read-only.",
    )
    judge_parser.add_argument("--reforge-dir", type=Path, required=True)
    judge_parser.add_argument("--judge", choices=sorted(JUDGE_OUTPUT_FILES.keys()), required=True)
    judge_parser.add_argument("--file", type=Path, required=True)
    judge_parser.add_argument("--actor", default="reforge-orchestrator")

    # Subcomando: advance
    advance_parser = subparsers.add_parser("advance", help="Avança a fase da sessão.")
    advance_parser.add_argument("--reforge-dir", type=Path, required=True)
    advance_parser.add_argument("--phase", choices=PHASES, required=True)
    advance_parser.add_argument("--actor", default="reforge-orchestrator")

    # Subcomando: status
    status_parser = subparsers.add_parser("status", help="Exibe o estado atual em JSON.")
    status_parser.add_argument("--reforge-dir", type=Path, required=True)

    return parser


def main(argv: list[str] | None = None) -> int:
    """Ponto de entrada CLI do módulo scripts/trace.py."""
    configure_utf8_stdio()
    parser = _build_arg_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "init":
            result = initialize_state(
                reforge_dir=args.reforge_dir,
                project=args.project,
                repo_path=args.repo,
                adapter_name=args.adapter,
                atlas_indexed=args.atlas_indexed,
            )
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0

        if args.command == "event":
            details = json.loads(args.details_json)
            if not isinstance(details, dict):
                raise ValueError("--details-json precisa ser um objeto JSON.")
            result = append_trace_event(
                reforge_dir=args.reforge_dir,
                event_type=args.event_type,
                phase=args.phase,
                actor=args.actor,
                details=details,
                artifacts=args.artifact,
            )
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0

        if args.command == "gate":
            result = record_gate_approval(
                reforge_dir=args.reforge_dir,
                gate=args.gate,
                approved_by=args.approved_by,
                notes=args.notes,
                approved=not args.reject,
                slice_id=args.slice_id,
                auto_advance=not args.no_auto_advance,
            )
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0

        if args.command == "judgement":
            content = resolve_user_path(args.file).read_text(encoding="utf-8")
            result = record_judgement(
                reforge_dir=args.reforge_dir,
                judge=args.judge,
                content=content,
                actor=args.actor,
            )
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0

        if args.command == "advance":
            result = advance_phase(
                reforge_dir=args.reforge_dir,
                target_phase=args.phase,
                actor=args.actor,
            )
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0

        if args.command == "status":
            result = load_state(args.reforge_dir)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 1

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
