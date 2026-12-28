"""Validador determinístico de schemas JSON e fechamento matemático do livro-razão."""

from __future__ import annotations

import argparse
import importlib.resources
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator

# Permite execução direta via `python scripts/ledger_check.py` sem alterar PYTHONPATH.
if __package__ in {None, ""}:
    _ROOT_DIR = Path(__file__).resolve().parent.parent
    if str(_ROOT_DIR) not in sys.path:
        sys.path.insert(0, str(_ROOT_DIR))

from scripts._platform import configure_utf8_stdio, resolve_user_path
from scripts.evidence import EVIDENCE_BUNDLE_REL_PATH, load_evidence_bundle

VALID_PHASES: tuple[str, ...] = ("discovery", "reimagine", "verification", "handoff", "all")
DIVERGENCE_VERDICTS: frozenset[str] = frozenset({"EVOLVE", "AUTOMATE", "ABSORB_SHADOW"})
UX_REQUIRED_VERDICTS: frozenset[str] = frozenset({"PRESERVE", "EVOLVE", "ABSORB_SHADOW"})
PARITY_REQUIRED_VERDICTS: frozenset[str] = frozenset(
    {"PRESERVE", "EVOLVE", "AUTOMATE", "ABSORB_SHADOW"}
)
DIVERGENCE_ID_PATTERN: re.Pattern[str] = re.compile(r"^DIV-[0-9]{3,}$")
GHERKIN_SCENARIO_PATTERN: re.Pattern[str] = re.compile(
    r"^\s*(?:Scenario(?:\s+Outline|\s+Template)?|Cen[áa]rio|Esquema\s+do\s+Cen[áa]rio|Exemplo|Example)\s*:\s*(.+?)\s*$",
    re.IGNORECASE,
)

SCHEMA_FILES: dict[str, str] = {
    "rule_ledger": "rule-ledger.schema.json",
    "rule_decisions": "rule-decisions.schema.json",
    "ux_consolidation_map": "ux-consolidation-map.schema.json",
    "klm_budget": "klm-budget.schema.json",
    "parity_matrix": "parity-matrix.schema.json",
    "evidence_bundle": "evidence-bundle.schema.json",
    "data_catalog": "data-catalog.schema.json",
    "target_data_model": "target-data-model.schema.json",
    "thin_slices": "thin-slices.schema.json",
}


@dataclass(frozen=True)
class CheckIssue:
    """Representa um erro ou aviso determinístico encontrado na auditoria do ledger."""

    code: str
    severity: str  # "error" ou "warning"
    file: str
    message: str
    rule_id: str | None = None
    path: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serializa a ocorrência para dicionário JSON/YAML."""
        data: dict[str, Any] = {
            "code": self.code,
            "severity": self.severity,
            "file": self.file,
            "message": self.message,
        }
        if self.rule_id is not None:
            data["rule_id"] = self.rule_id
        if self.path is not None:
            data["path"] = self.path
        return data


@dataclass
class LedgerCheckReport:
    """Resultado consolidado da validação de schemas e invariantes de rastreabilidade."""

    passed: bool
    phase: str
    errors: list[CheckIssue] = field(default_factory=list)
    warnings: list[CheckIssue] = field(default_factory=list)
    summary: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serializa o relatório completo para dicionário JSON."""
        return {
            "passed": self.passed,
            "phase": self.phase,
            "errors": [issue.to_dict() for issue in self.errors],
            "warnings": [issue.to_dict() for issue in self.warnings],
            "summary": dict(self.summary),
        }


def resolve_schemas_dir(schemas_dir: Path | None = None) -> Path:
    """Localiza o diretório schemas/ tanto no repositório local quanto no pacote instalado."""
    if schemas_dir is not None:
        resolved = resolve_user_path(schemas_dir)
        if resolved.is_dir():
            return resolved
        raise FileNotFoundError(f"Diretório de schemas informado não encontrado: {schemas_dir}")

    repo_schemas = Path(__file__).resolve().parent.parent / "schemas"
    if repo_schemas.is_dir():
        return repo_schemas

    bundled_local = (
        Path(__file__).resolve().parent.parent / "codesteer_reforge" / "bundled_schemas"
    )
    if bundled_local.is_dir():
        return bundled_local

    try:
        package_schemas = importlib.resources.files("codesteer_reforge").joinpath(
            "bundled_schemas"
        )
        candidate = Path(str(package_schemas))
        if candidate.is_dir():
            return candidate
    except (ModuleNotFoundError, TypeError, OSError):
        pass

    raise FileNotFoundError(
        "Não foi possível localizar o diretório de schemas JSON (schemas/ ou bundled_schemas/)."
    )


def _format_json_path(path_parts: list[Any]) -> str:
    """Formata o caminho absoluto de um erro jsonschema em notação legível."""
    if not path_parts:
        return "$"
    formatted = ""
    for part in path_parts:
        if isinstance(part, int):
            formatted += f"[{part}]"
        else:
            formatted = f"{formatted}.{part}" if formatted else str(part)
    return formatted


def load_schema(schema_name: str, schemas_dir: Path | None = None) -> dict[str, Any]:
    """Carrega um JSON Schema Draft 2020-12 do diretório de schemas resolvido."""
    resolved_dir = resolve_schemas_dir(schemas_dir)
    schema_path = resolved_dir / schema_name
    if not schema_path.is_file():
        raise FileNotFoundError(f"Arquivo de schema não encontrado: {schema_path}")
    return json.loads(schema_path.read_text(encoding="utf-8"))


def validate_yaml_against_schema(
    yaml_path: Path,
    schema_name: str,
    rel_label: str | None = None,
    schemas_dir: Path | None = None,
) -> tuple[dict[str, Any] | None, list[CheckIssue]]:
    """Carrega um arquivo YAML e valida contra o JSON Schema Draft 2020-12 correspondente."""
    file_label = rel_label or str(yaml_path)
    issues: list[CheckIssue] = []

    if not yaml_path.is_file():
        issues.append(
            CheckIssue(
                code="MISSING_FILE",
                severity="error",
                file=file_label,
                message=f"Artefato obrigatório não encontrado: {file_label}",
            )
        )
        return None, issues

    try:
        raw_text = yaml_path.read_text(encoding="utf-8")
        data = yaml.safe_load(raw_text)
    except (OSError, yaml.YAMLError) as exc:
        issues.append(
            CheckIssue(
                code="YAML_PARSE_ERROR",
                severity="error",
                file=file_label,
                message=f"Falha ao ler ou fazer parse de YAML em {file_label}: {exc}",
            )
        )
        return None, issues

    if not isinstance(data, dict):
        issues.append(
            CheckIssue(
                code="SCHEMA_ERROR",
                severity="error",
                file=file_label,
                path="$",
                message=f"O documento raiz em {file_label} deve ser um objeto YAML (mapeamento).",
            )
        )
        return None, issues

    schema = load_schema(schema_name, schemas_dir=schemas_dir)
    validator = Draft202012Validator(schema)
    schema_errors = sorted(
        validator.iter_errors(data),
        key=lambda err: ([str(p) for p in err.absolute_path], err.message),
    )
    for err in schema_errors:
        field_path = _format_json_path(list(err.absolute_path))
        issues.append(
            CheckIssue(
                code="SCHEMA_ERROR",
                severity="error",
                file=file_label,
                path=field_path,
                message=f"[{field_path}] {err.message}",
            )
        )

    return data, issues


def _extract_unique_rules(
    ledger_data: dict[str, Any],
    errors: list[CheckIssue],
) -> dict[str, dict[str, Any]]:
    """Extrai mapa de regras por ID e sinaliza IDs duplicados no rule-ledger.yaml."""
    rules_by_id: dict[str, dict[str, Any]] = {}
    for idx, rule in enumerate(ledger_data.get("rules", [])):
        if not isinstance(rule, dict):
            continue
        rule_id = rule.get("id")
        if not isinstance(rule_id, str):
            continue
        if rule_id in rules_by_id:
            errors.append(
                CheckIssue(
                    code="DUPLICATE_RULE_ID",
                    severity="error",
                    file="discovery/rule-ledger.yaml",
                    rule_id=rule_id,
                    path=f"rules[{idx}].id",
                    message=f"ID de regra duplicado em rule-ledger.yaml: {rule_id}",
                )
            )
        else:
            rules_by_id[rule_id] = rule
    return rules_by_id


def _extract_unique_decisions(
    decisions_data: dict[str, Any],
    errors: list[CheckIssue],
) -> dict[str, dict[str, Any]]:
    """Extrai mapa de decisões por rule_id e sinaliza duplicidades em rule-decisions.yaml."""
    decisions_by_id: dict[str, dict[str, Any]] = {}
    for idx, decision in enumerate(decisions_data.get("decisions", [])):
        if not isinstance(decision, dict):
            continue
        rule_id = decision.get("rule_id")
        if not isinstance(rule_id, str):
            continue
        if rule_id in decisions_by_id:
            errors.append(
                CheckIssue(
                    code="DUPLICATE_DECISION_ID",
                    severity="error",
                    file="reimagine/rule-decisions.yaml",
                    rule_id=rule_id,
                    path=f"decisions[{idx}].rule_id",
                    message=f"Decisão duplicada em rule-decisions.yaml para a regra: {rule_id}",
                )
            )
        else:
            decisions_by_id[rule_id] = decision
    return decisions_by_id


def _collect_transitive_dependencies(
    start_rule_id: str,
    rules_by_id: dict[str, dict[str, Any]],
) -> list[str]:
    """Percorre o fecho transitivo de depends_on visitando cada nó no máximo uma vez (seguro contra ciclos)."""
    visited: set[str] = set()
    ordered: list[str] = []
    stack: list[str] = list(
        reversed(
            [
                dep
                for dep in (rules_by_id.get(start_rule_id, {}).get("depends_on") or [])
                if isinstance(dep, str)
            ]
        )
    )
    while stack:
        current = stack.pop()
        if current == start_rule_id or current in visited:
            continue
        visited.add(current)
        ordered.append(current)
        dep_rule = rules_by_id.get(current)
        if dep_rule is not None:
            for nxt in reversed(dep_rule.get("depends_on") or []):
                if isinstance(nxt, str) and nxt not in visited and nxt != start_rule_id:
                    stack.append(nxt)
    return ordered


def _rule_has_active_unknown(rule: dict[str, Any]) -> str | None:
    """Retorna 'open' ou 'reopened' se a regra possuir unknown_lifecycle ativo; caso contrário None."""
    ul = rule.get("unknown_lifecycle")
    if isinstance(ul, dict):
        status = ul.get("status")
        if status in {"open", "reopened"}:
            return str(status)
    return None


def _is_int_metric(value: Any) -> bool:
    """Retorna True se o valor for um inteiro real (excluindo bool)."""
    return isinstance(value, int) and not isinstance(value, bool)


def _normalize_scenario_name(name: str) -> str:
    """Normaliza espaços e caixa do nome de cenário Gherkin para comparação robusta."""
    return " ".join(name.split()).casefold()


def _resolve_feature_file(resolved_reforge: Path, feature_file: str) -> Path | None:
    """Resolve com segurança o caminho de um arquivo .feature dentro de .reforge/."""
    raw = feature_file.strip()
    if not raw:
        return None

    rel_path = Path(raw)
    if rel_path.is_absolute():
        return None

    candidates = [
        (resolved_reforge / rel_path).resolve(),
        (resolved_reforge / "verification" / rel_path).resolve(),
    ]
    for candidate in candidates:
        if not candidate.is_relative_to(resolved_reforge):
            continue
        if candidate.is_file():
            return candidate
    return None


def _extract_gherkin_scenarios(feature_path: Path) -> set[str]:
    """Extrai o conjunto normalizado de nomes de cenários declarados em um arquivo .feature."""
    scenarios: set[str] = set()
    content = feature_path.read_text(encoding="utf-8")
    for line in content.splitlines():
        match = GHERKIN_SCENARIO_PATTERN.match(line)
        if match:
            scenarios.add(_normalize_scenario_name(match.group(1)))
    return scenarios


def _validate_state_machines(
    ledger_data: dict[str, Any],
    ledger_rel: str,
    errors: list[CheckIssue],
) -> int:
    """Valida que todas as máquinas de estado em rule-ledger.yaml não possuem estados órfãos."""
    machines = ledger_data.get("state_machines") or []
    if not isinstance(machines, list):
        return 0

    valid_machines = 0
    for idx, machine in enumerate(machines):
        if not isinstance(machine, dict):
            continue
        valid_machines += 1
        entity = str(machine.get("entity") or f"machine[{idx}]")
        initial_state = machine.get("initial_state")
        states = [s for s in (machine.get("states") or []) if isinstance(s, str)]
        state_set = set(states)
        transitions = [t for t in (machine.get("transitions") or []) if isinstance(t, dict)]

        if not isinstance(initial_state, str) or initial_state not in state_set:
            errors.append(
                CheckIssue(
                    code="ORPHAN_STATE_IN_MACHINE",
                    severity="error",
                    file=ledger_rel,
                    path=f"state_machines[{idx}].initial_state",
                    message=(
                        f"Máquina de estado '{entity}' declara initial_state "
                        f"'{initial_state}' ausente em states[]."
                    ),
                )
            )
            continue

        adjacency: dict[str, list[str]] = {state: [] for state in state_set}
        for t_idx, trans in enumerate(transitions):
            src = trans.get("from")
            dst = trans.get("to")
            if not isinstance(src, str) or src not in state_set:
                errors.append(
                    CheckIssue(
                        code="ORPHAN_STATE_IN_MACHINE",
                        severity="error",
                        file=ledger_rel,
                        path=f"state_machines[{idx}].transitions[{t_idx}].from",
                        message=(
                            f"Máquina de estado '{entity}' referencia estado origem "
                            f"'{src}' não declarado em states[]."
                        ),
                    )
                )
                continue
            if not isinstance(dst, str) or dst not in state_set:
                errors.append(
                    CheckIssue(
                        code="ORPHAN_STATE_IN_MACHINE",
                        severity="error",
                        file=ledger_rel,
                        path=f"state_machines[{idx}].transitions[{t_idx}].to",
                        message=(
                            f"Máquina de estado '{entity}' referencia estado destino "
                            f"'{dst}' não declarado em states[]."
                        ),
                    )
                )
                continue
            adjacency[src].append(dst)

        # BFS a partir de initial_state para garantir alcançabilidade de todos os estados.
        reachable: set[str] = {initial_state}
        queue: list[str] = [initial_state]
        while queue:
            current = queue.pop(0)
            for nxt in adjacency.get(current, []):
                if nxt not in reachable:
                    reachable.add(nxt)
                    queue.append(nxt)

        for state in states:
            if state not in reachable:
                errors.append(
                    CheckIssue(
                        code="ORPHAN_STATE_IN_MACHINE",
                        severity="error",
                        file=ledger_rel,
                        path=f"state_machines[{idx}].states",
                        message=(
                            f"Máquina de estado '{entity}' possui estado desconectado/inalcançável "
                            f"'{state}' a partir de '{initial_state}'."
                        ),
                    )
                )

    return valid_machines


def _validate_target_data_model_and_lineage(
    target_model_data: dict[str, Any],
    data_catalog_data: dict[str, Any] | None,
    target_model_rel: str,
    referenced_divergences: dict[str, list[str]],
    errors: list[CheckIssue],
) -> tuple[dict[str, dict[str, dict[str, Any]]], dict[str, set[str]]]:
    """Valida Invariante 6 (Linhagem 100% As-Is -> To-Be) e Invariante 7 (Integridade Relacional)."""
    target_table_columns: dict[str, dict[str, dict[str, Any]]] = {}
    target_view_columns: dict[str, set[str]] = {}
    target_views: dict[str, dict[str, Any]] = {}

    # Coleta tabelas e colunas do modelo alvo.
    for t_idx, table in enumerate(target_model_data.get("tables") or []):
        if not isinstance(table, dict):
            continue
        t_name = table.get("name")
        if not isinstance(t_name, str) or not t_name:
            continue
        if t_name in target_table_columns:
            errors.append(
                CheckIssue(
                    code="DUPLICATE_TARGET_TABLE",
                    severity="error",
                    file=target_model_rel,
                    path=f"tables[{t_idx}].name",
                    message=f"Tabela duplicada em target-data-model.yaml: '{t_name}'.",
                )
            )
            continue

        col_map: dict[str, dict[str, Any]] = {}
        for c_idx, col in enumerate(table.get("columns") or []):
            if not isinstance(col, dict):
                continue
            c_name = col.get("name")
            if not isinstance(c_name, str) or not c_name:
                continue
            if c_name in col_map:
                errors.append(
                    CheckIssue(
                        code="INVALID_MODEL_COLUMN_REF",
                        severity="error",
                        file=target_model_rel,
                        path=f"tables[{t_idx}].columns[{c_idx}].name",
                        message=f"Coluna duplicada '{c_name}' na tabela '{t_name}'.",
                    )
                )
            else:
                col_map[c_name] = col
        target_table_columns[t_name] = col_map

    # Coleta views e projeções do modelo alvo.
    for view in target_model_data.get("views_and_projections") or []:
        if not isinstance(view, dict):
            continue
        v_name = view.get("name")
        if not isinstance(v_name, str) or not v_name:
            continue
        target_views[v_name] = view
        v_cols: set[str] = set()
        for col in view.get("columns") or []:
            if isinstance(col, dict) and isinstance(col.get("name"), str):
                v_cols.add(col["name"])
        target_view_columns[v_name] = v_cols

    # Invariante 7: Integridade relacional fechada no modelo alvo.
    for t_idx, table in enumerate(target_model_data.get("tables") or []):
        if not isinstance(table, dict):
            continue
        t_name = table.get("name")
        if not isinstance(t_name, str) or t_name not in target_table_columns:
            continue
        col_map = target_table_columns[t_name]

        for pk_idx, pk_col in enumerate(table.get("primary_key") or []):
            if isinstance(pk_col, str) and pk_col not in col_map:
                errors.append(
                    CheckIssue(
                        code="INVALID_MODEL_COLUMN_REF",
                        severity="error",
                        file=target_model_rel,
                        path=f"tables[{t_idx}].primary_key[{pk_idx}]",
                        message=(
                            f"Invariante 7 violada: coluna PK '{pk_col}' não existe "
                            f"em tables['{t_name}'].columns."
                        ),
                    )
                )

        for uc_idx, uc in enumerate(table.get("unique_constraints") or []):
            if not isinstance(uc, dict):
                continue
            for col_idx, uc_col in enumerate(uc.get("columns") or []):
                if isinstance(uc_col, str) and uc_col not in col_map:
                    errors.append(
                        CheckIssue(
                            code="INVALID_MODEL_COLUMN_REF",
                            severity="error",
                            file=target_model_rel,
                            path=f"tables[{t_idx}].unique_constraints[{uc_idx}].columns[{col_idx}]",
                            message=(
                                f"Invariante 7 violada: coluna UNIQUE '{uc_col}' não existe "
                                f"em tables['{t_name}'].columns."
                            ),
                        )
                    )

        for idx_pos, idx_def in enumerate(table.get("indexes") or []):
            if not isinstance(idx_def, dict):
                continue
            for col_idx, idx_col in enumerate(idx_def.get("columns") or []):
                if isinstance(idx_col, str) and idx_col not in col_map:
                    errors.append(
                        CheckIssue(
                            code="INVALID_MODEL_COLUMN_REF",
                            severity="error",
                            file=target_model_rel,
                            path=f"tables[{t_idx}].indexes[{idx_pos}].columns[{col_idx}]",
                            message=(
                                f"Invariante 7 violada: coluna de índice '{idx_col}' não existe "
                                f"em tables['{t_name}'].columns."
                            ),
                        )
                    )

        for fk_idx, fk in enumerate(table.get("foreign_keys") or []):
            if not isinstance(fk, dict):
                continue
            fk_cols = [c for c in (fk.get("columns") or []) if isinstance(c, str)]
            for col_idx, fk_col in enumerate(fk_cols):
                if fk_col not in col_map:
                    errors.append(
                        CheckIssue(
                            code="INVALID_MODEL_COLUMN_REF",
                            severity="error",
                            file=target_model_rel,
                            path=f"tables[{t_idx}].foreign_keys[{fk_idx}].columns[{col_idx}]",
                            message=(
                                f"Invariante 7 violada: coluna FK '{fk_col}' não existe "
                                f"em tables['{t_name}'].columns."
                            ),
                        )
                    )

            if fk.get("external_boundary") is True:
                continue

            ref_table = fk.get("ref_table")
            ref_cols = [c for c in (fk.get("ref_columns") or []) if isinstance(c, str)]
            if not isinstance(ref_table, str) or ref_table not in target_table_columns:
                errors.append(
                    CheckIssue(
                        code="ORPHAN_FOREIGN_KEY",
                        severity="error",
                        file=target_model_rel,
                        path=f"tables[{t_idx}].foreign_keys[{fk_idx}].ref_table",
                        message=(
                            f"Invariante 7 violada: FK em '{t_name}' referencia tabela inexistente "
                            f"'{ref_table}' (marque external_boundary: true se for sistema externo)."
                        ),
                    )
                )
            else:
                ref_col_map = target_table_columns[ref_table]
                if len(fk_cols) != len(ref_cols):
                    errors.append(
                        CheckIssue(
                            code="ORPHAN_FOREIGN_KEY",
                            severity="error",
                            file=target_model_rel,
                            path=f"tables[{t_idx}].foreign_keys[{fk_idx}]",
                            message=(
                                f"Invariante 7 violada: FK em '{t_name}' possui aridade incompatível "
                                f"({len(fk_cols)} colunas locais vs {len(ref_cols)} em '{ref_table}')."
                            ),
                        )
                    )
                for rc_idx, ref_col in enumerate(ref_cols):
                    if ref_col not in ref_col_map:
                        errors.append(
                            CheckIssue(
                                code="ORPHAN_FOREIGN_KEY",
                                severity="error",
                                file=target_model_rel,
                                path=f"tables[{t_idx}].foreign_keys[{fk_idx}].ref_columns[{rc_idx}]",
                                message=(
                                    f"Invariante 7 violada: FK em '{t_name}' referencia coluna "
                                    f"inexistente '{ref_table}.{ref_col}'."
                                ),
                            )
                        )

    known_relations = set(target_table_columns.keys()) | set(target_views.keys())
    for v_idx, view in enumerate(target_model_data.get("views_and_projections") or []):
        if not isinstance(view, dict):
            continue
        v_name = str(view.get("name") or f"view[{v_idx}]")
        for s_idx, src_table in enumerate(view.get("source_tables") or []):
            if not isinstance(src_table, str):
                continue
            if src_table in known_relations:
                continue
            if src_table.startswith(("external.", "ext.")):
                continue
            errors.append(
                CheckIssue(
                    code="ORPHAN_VIEW_SOURCE",
                    severity="error",
                    file=target_model_rel,
                    path=f"views_and_projections[{v_idx}].source_tables[{s_idx}]",
                    message=(
                        f"Invariante 7 violada: view/projeção '{v_name}' referencia fonte "
                        f"inexistente '{src_table}' no modelo alvo."
                    ),
                )
            )

    # Invariante 6: Linhagem 100% do banco legado (As-Is -> To-Be).
    legacy_columns: dict[tuple[str, str], dict[str, Any]] = {}
    if isinstance(data_catalog_data, dict):
        for leg_table in data_catalog_data.get("tables") or []:
            if not isinstance(leg_table, dict):
                continue
            lt_name = leg_table.get("name")
            if not isinstance(lt_name, str) or not lt_name:
                continue
            for leg_col in leg_table.get("columns") or []:
                if not isinstance(leg_col, dict):
                    continue
                lc_name = leg_col.get("name")
                if isinstance(lc_name, str) and lc_name:
                    legacy_columns[(lt_name, lc_name)] = leg_col

    mapped_legacy_cols: set[tuple[str, str]] = set()
    for lin_idx, entry in enumerate(target_model_data.get("column_lineage") or []):
        if not isinstance(entry, dict):
            continue
        verdict = entry.get("verdict")
        leg_table = entry.get("legacy_table")
        leg_col = entry.get("legacy_column")
        tgt_table = entry.get("target_table")
        tgt_col = entry.get("target_column")
        approved_by = entry.get("approved_by")
        div_id = entry.get("intended_divergence_id")

        if isinstance(leg_table, str) and leg_table and isinstance(leg_col, str) and leg_col:
            mapped_legacy_cols.add((leg_table, leg_col))

        lineage_ref_label = (
            f"{leg_table}.{leg_col}"
            if isinstance(leg_table, str) and isinstance(leg_col, str)
            else f"{tgt_table}.{tgt_col}"
        )
        if isinstance(div_id, str) and DIVERGENCE_ID_PATTERN.match(div_id):
            referenced_divergences.setdefault(div_id, []).append(f"DATA:{lineage_ref_label}")

        if verdict == "RETIRE_DATA":
            if not isinstance(approved_by, str) or not approved_by.strip():
                errors.append(
                    CheckIssue(
                        code="UNAPPROVED_DATA_RETIREMENT",
                        severity="error",
                        file=target_model_rel,
                        path=f"column_lineage[{lin_idx}].approved_by",
                        message=(
                            f"Invariante 6 violada: descarte de coluna legada '{lineage_ref_label}' "
                            f"(RETIRE_DATA) exige aprovação explícita em approved_by."
                        ),
                    )
                )
            continue

        # Para qualquer veredito diferente de RETIRE_DATA, destino precisa existir no modelo alvo.
        target_col_def: dict[str, Any] | None = None
        if isinstance(tgt_table, str) and tgt_table in target_table_columns:
            if not isinstance(tgt_col, str) or tgt_col not in target_table_columns[tgt_table]:
                errors.append(
                    CheckIssue(
                        code="INVALID_LINEAGE_TARGET",
                        severity="error",
                        file=target_model_rel,
                        path=f"column_lineage[{lin_idx}].target_column",
                        message=(
                            f"Invariante 6 violada: coluna destino '{tgt_table}.{tgt_col}' "
                            f"não existe em target-data-model.yaml."
                        ),
                    )
                )
            else:
                target_col_def = target_table_columns[tgt_table][tgt_col]
        elif isinstance(tgt_table, str) and tgt_table in target_views:
            v_cols = target_view_columns.get(tgt_table, set())
            if v_cols and (not isinstance(tgt_col, str) or tgt_col not in v_cols):
                errors.append(
                    CheckIssue(
                        code="INVALID_LINEAGE_TARGET",
                        severity="error",
                        file=target_model_rel,
                        path=f"column_lineage[{lin_idx}].target_column",
                        message=(
                            f"Invariante 6 violada: coluna destino '{tgt_table}.{tgt_col}' "
                            f"não existe na view/projeção '{tgt_table}'."
                        ),
                    )
                )
        else:
            errors.append(
                CheckIssue(
                    code="INVALID_LINEAGE_TARGET",
                    severity="error",
                    file=target_model_rel,
                    path=f"column_lineage[{lin_idx}].target_table",
                    message=(
                        f"Invariante 6 violada: tabela ou view destino '{tgt_table}' "
                        f"referenciada na linhagem não existe em target-data-model.yaml."
                    ),
                )
            )

        # Verificação de perda silenciosa de tamanho/precisão/escala.
        if (
            verdict in {"MAP_DIRECT", "TRANSFORM"}
            and isinstance(leg_table, str)
            and isinstance(leg_col, str)
            and (leg_table, leg_col) in legacy_columns
            and target_col_def is not None
        ):
            leg_col_def = legacy_columns[(leg_table, leg_col)]
            narrowed_metrics: list[str] = []
            for metric in ("length", "precision", "scale"):
                leg_val = leg_col_def.get(metric)
                tgt_val = target_col_def.get(metric)
                if _is_int_metric(leg_val) and _is_int_metric(tgt_val) and tgt_val < leg_val:
                    narrowed_metrics.append(f"{metric} ({leg_val} -> {tgt_val})")

            if narrowed_metrics and not (
                isinstance(div_id, str) and DIVERGENCE_ID_PATTERN.match(div_id)
            ):
                errors.append(
                    CheckIssue(
                        code="DATA_PRECISION_LOSS",
                        severity="error",
                        file=target_model_rel,
                        path=f"column_lineage[{lin_idx}]",
                        message=(
                            f"Invariante 6 violada: estreitamento de dado em "
                            f"'{leg_table}.{leg_col}' -> '{tgt_table}.{tgt_col}' "
                            f"({', '.join(narrowed_metrics)}) sem intended_divergence_id (DIV-NNN)."
                        ),
                    )
                )

    if legacy_columns:
        for leg_table, leg_col in sorted(legacy_columns.keys()):
            if (leg_table, leg_col) not in mapped_legacy_cols:
                errors.append(
                    CheckIssue(
                        code="UNMAPPED_LEGACY_COLUMN",
                        severity="error",
                        file=target_model_rel,
                        message=(
                            f"Invariante 6 violada: coluna legada '{leg_table}.{leg_col}' "
                            f"de data-catalog.yaml não possui destino em column_lineage[]."
                        ),
                    )
                )

    return target_table_columns, target_view_columns


def _is_legacy_v1_thin_slices(data: Any) -> bool:
    """Detecta formato legado v1 de thin-slices.yaml (chaves track/name/priority sem campos v2)."""
    if not isinstance(data, dict):
        return False
    if "target_stack" in data:
        return False
    slices = data.get("slices")
    if not isinstance(slices, list) or not slices:
        return False
    v2_keys = {"kind", "order", "bounded_context", "delivery_scope", "title", "owned_tables"}
    v1_keys = {"track", "name", "priority"}
    saw_v1 = False
    for sl in slices:
        if not isinstance(sl, dict):
            return False
        if any(k in sl for k in v2_keys):
            return False
        if any(k in sl for k in v1_keys):
            saw_v1 = True
    return saw_v1


def _validate_thin_slices(
    thin_slices_data: dict[str, Any],
    thin_slices_rel: str,
    rules_by_id: dict[str, dict[str, Any]],
    decisions_by_id: dict[str, dict[str, Any]],
    workspace_ids: set[str],
    target_table_names: set[str],
    referenced_divergences: dict[str, list[str]],
    errors: list[CheckIssue],
) -> int:
    """Valida Invariante 8: DAG sem ciclos, fundação presente e fechamento 100% nas Thin Slices."""
    slices = thin_slices_data.get("slices") or []
    if not isinstance(slices, list):
        return 0

    slices_by_id: dict[str, dict[str, Any]] = {}
    has_foundation = False

    for idx, sl in enumerate(slices):
        if not isinstance(sl, dict):
            continue
        sl_id = sl.get("id")
        if not isinstance(sl_id, str) or not sl_id:
            continue
        if sl_id in slices_by_id:
            errors.append(
                CheckIssue(
                    code="DUPLICATE_SLICE_ID",
                    severity="error",
                    file=thin_slices_rel,
                    path=f"slices[{idx}].id",
                    message=f"ID de fatia duplicado em thin-slices.yaml: '{sl_id}'.",
                )
            )
            continue
        slices_by_id[sl_id] = sl
        if sl.get("kind") == "foundation":
            has_foundation = True

    if not has_foundation:
        errors.append(
            CheckIssue(
                code="MISSING_FOUNDATION_SLICE",
                severity="error",
                file=thin_slices_rel,
                message=(
                    "Invariante 8 violada: thin-slices.yaml exige ao menos uma fatia "
                    "com kind='foundation' (ex.: 000-foundation)."
                ),
            )
        )

    # Validação de referências de dependências entre fatias.
    graph: dict[str, list[str]] = {sid: [] for sid in slices_by_id}
    for idx, sl in enumerate(slices):
        if not isinstance(sl, dict):
            continue
        sl_id = sl.get("id")
        if not isinstance(sl_id, str) or sl_id not in slices_by_id:
            continue
        for dep_idx, dep_id in enumerate(sl.get("dependencies") or []):
            if not isinstance(dep_id, str):
                continue
            if dep_id == sl_id or dep_id not in slices_by_id:
                errors.append(
                    CheckIssue(
                        code="SLICE_DEPENDENCY_INVALID",
                        severity="error",
                        file=thin_slices_rel,
                        path=f"slices[{idx}].dependencies[{dep_idx}]",
                        message=(
                            f"Invariante 8 violada: fatia '{sl_id}' declara dependência "
                            f"inválida '{dep_id}'."
                        ),
                    )
                )
            else:
                graph[sl_id].append(dep_id)

    # Detecção determinística de ciclos no DAG via DFS com 3 cores (0=branco, 1=cinza, 2=preto).
    color: dict[str, int] = {sid: 0 for sid in slices_by_id}
    cycle_reported = False

    def _dfs(node: str, stack: list[str]) -> None:
        nonlocal cycle_reported
        color[node] = 1
        for dep in graph.get(node, []):
            if color.get(dep) == 1:
                if not cycle_reported:
                    cycle_start = stack.index(dep) if dep in stack else 0
                    cycle_chain = " -> ".join([*stack[cycle_start:], dep])
                    errors.append(
                        CheckIssue(
                            code="SLICE_DEPENDENCY_CYCLE",
                            severity="error",
                            file=thin_slices_rel,
                            message=(
                                f"Invariante 8 violada: ciclo detectado nas dependências "
                                f"de thin-slices.yaml ({cycle_chain})."
                            ),
                        )
                    )
                    cycle_reported = True
            elif color.get(dep) == 0:
                _dfs(dep, [*stack, dep])
        color[node] = 2

    for sid in sorted(slices_by_id.keys()):
        if color[sid] == 0:
            _dfs(sid, [sid])

    # Fechamento 100% de regras ativas, workspaces e tabelas alvo nas fatias.
    assigned_active_rules: set[str] = set()
    assigned_workspaces: set[str] = set()
    assigned_tables: set[str] = set()

    for idx, sl in enumerate(slices):
        if not isinstance(sl, dict):
            continue
        sl_id = str(sl.get("id") or f"slices[{idx}]")

        for r_idx, rid in enumerate(sl.get("rule_ids") or []):
            if not isinstance(rid, str):
                continue
            assigned_active_rules.add(rid)
            if rules_by_id and rid not in rules_by_id:
                errors.append(
                    CheckIssue(
                        code="ORPHAN_SLICE_RULE",
                        severity="error",
                        file=thin_slices_rel,
                        rule_id=rid,
                        path=f"slices[{idx}].rule_ids[{r_idx}]",
                        message=(
                            f"Invariante 8 violada: regra '{rid}' na fatia '{sl_id}' "
                            f"não existe em rule-ledger.yaml."
                        ),
                    )
                )
            elif rid in decisions_by_id and decisions_by_id[rid].get("verdict") == "RETIRE":
                errors.append(
                    CheckIssue(
                        code="RETIRED_RULE_IN_SLICE",
                        severity="error",
                        file=thin_slices_rel,
                        rule_id=rid,
                        path=f"slices[{idx}].rule_ids[{r_idx}]",
                        message=(
                            f"Invariante 8 violada: regra aposentada (RETIRE) '{rid}' "
                            f"não pode constar em rule_ids ativos da fatia '{sl_id}'."
                        ),
                    )
                )

        for div_id in sl.get("intended_divergence_ids") or []:
            if isinstance(div_id, str) and DIVERGENCE_ID_PATTERN.match(div_id):
                referenced_divergences.setdefault(div_id, []).append(f"SLICE:{sl_id}")

        for w_idx, ws_id in enumerate(sl.get("workspace_ids") or []):
            if not isinstance(ws_id, str):
                continue
            assigned_workspaces.add(ws_id)
            if workspace_ids and ws_id not in workspace_ids:
                errors.append(
                    CheckIssue(
                        code="ORPHAN_SLICE_WORKSPACE",
                        severity="error",
                        file=thin_slices_rel,
                        path=f"slices[{idx}].workspace_ids[{w_idx}]",
                        message=(
                            f"Invariante 8 violada: workspace '{ws_id}' na fatia '{sl_id}' "
                            f"não existe em ux-consolidation-map.yaml."
                        ),
                    )
                )

        for t_idx, tbl in enumerate(sl.get("owned_tables") or []):
            if not isinstance(tbl, str):
                continue
            assigned_tables.add(tbl)
            if target_table_names and tbl not in target_table_names:
                errors.append(
                    CheckIssue(
                        code="ORPHAN_SLICE_TABLE",
                        severity="error",
                        file=thin_slices_rel,
                        path=f"slices[{idx}].owned_tables[{t_idx}]",
                        message=(
                            f"Invariante 8 violada: tabela '{tbl}' na fatia '{sl_id}' "
                            f"não existe em target-data-model.yaml."
                        ),
                    )
                )

    for rule_id, decision in sorted(decisions_by_id.items()):
        if decision.get("verdict") != "RETIRE" and rule_id not in assigned_active_rules:
            errors.append(
                CheckIssue(
                    code="RULE_UNASSIGNED_TO_SLICE",
                    severity="error",
                    file=thin_slices_rel,
                    rule_id=rule_id,
                    message=(
                        f"Invariante 8 violada: regra ativa '{rule_id}' não está alocada "
                        f"em nenhuma fatia de thin-slices.yaml."
                    ),
                )
            )

    for ws_id in sorted(workspace_ids):
        if ws_id not in assigned_workspaces:
            errors.append(
                CheckIssue(
                    code="WORKSPACE_UNASSIGNED_TO_SLICE",
                    severity="error",
                    file=thin_slices_rel,
                    message=(
                        f"Invariante 8 violada: workspace '{ws_id}' não está alocado "
                        f"em nenhuma fatia de thin-slices.yaml."
                    ),
                )
            )

    for tbl_name in sorted(target_table_names):
        if tbl_name not in assigned_tables:
            errors.append(
                CheckIssue(
                    code="TABLE_UNASSIGNED_TO_SLICE",
                    severity="error",
                    file=thin_slices_rel,
                    message=(
                        f"Invariante 8 violada: tabela alvo '{tbl_name}' de "
                        f"target-data-model.yaml não está em owned_tables de nenhuma fatia."
                    ),
                )
            )

    return len(slices_by_id)


def check_reforge_dir(
    reforge_dir: Path,
    phase: str = "all",
    strict_gaps: bool = False,
    schemas_dir: Path | None = None,
) -> LedgerCheckReport:
    """Valida artefatos de .reforge/ contra JSON Schemas e aplica as 8 invariantes de fechamento."""
    if phase not in VALID_PHASES:
        raise ValueError(f"Fase inválida '{phase}'. Use uma de: {', '.join(VALID_PHASES)}")

    resolved_reforge = resolve_user_path(reforge_dir)
    resolved_schemas = resolve_schemas_dir(schemas_dir)
    errors: list[CheckIssue] = []
    warnings: list[CheckIssue] = []

    check_reimagine = phase in {"reimagine", "verification", "handoff", "all"}
    check_verification = phase in {"verification", "handoff", "all"}
    require_thin_slices = phase == "handoff"

    # 1. Validação obrigatória de discovery/rule-ledger.yaml.
    ledger_rel = "discovery/rule-ledger.yaml"
    ledger_data, ledger_issues = validate_yaml_against_schema(
        resolved_reforge / ledger_rel,
        SCHEMA_FILES["rule_ledger"],
        rel_label=ledger_rel,
        schemas_dir=resolved_schemas,
    )
    errors.extend(ledger_issues)

    # 1a. Validação automática de discovery/data-catalog.yaml quando presente (retrocompatível v1/v2).
    data_catalog_rel = "discovery/data-catalog.yaml"
    data_catalog_data: dict[str, Any] | None = None
    if (resolved_reforge / data_catalog_rel).is_file():
        data_catalog_data, dc_issues = validate_yaml_against_schema(
            resolved_reforge / data_catalog_rel,
            SCHEMA_FILES["data_catalog"],
            rel_label=data_catalog_rel,
            schemas_dir=resolved_schemas,
        )
        errors.extend(dc_issues)

    # 1b. Validação opcional de discovery/evidence-bundle.yaml (quando presente).
    evidence_bundle_data, evidence_raw_issues = load_evidence_bundle(
        resolved_reforge,
        schemas_dir=resolved_schemas,
    )
    for raw_issue in evidence_raw_issues:
        errors.append(
            CheckIssue(
                code=str(raw_issue.get("code") or "INVALID_EVIDENCE_DIGEST"),
                severity="error",
                file=str(raw_issue.get("file") or EVIDENCE_BUNDLE_REL_PATH.as_posix()),
                path=raw_issue.get("path"),
                message=str(raw_issue.get("message") or "Falha de integridade no pacote de evidências."),
            )
        )
    evidence_by_id: dict[str, dict[str, Any]] = {}
    if isinstance(evidence_bundle_data, dict):
        for rec in evidence_bundle_data.get("records") or []:
            if isinstance(rec, dict) and isinstance(rec.get("evidence_id"), str):
                evidence_by_id[rec["evidence_id"]] = rec

    rules_by_id: dict[str, dict[str, Any]] = {}
    state_machines_total: int = 0
    if ledger_data is not None:
        rules_by_id = _extract_unique_rules(ledger_data, errors)
        state_machines_total = _validate_state_machines(ledger_data, ledger_rel, errors)

    gap_rule_ids = sorted(
        rule_id
        for rule_id, rule in rules_by_id.items()
        if rule.get("confidence") == "GAP"
    )
    active_unknown_ids: dict[str, str] = {}
    rules_with_dependencies: int = 0

    # 1c. Auditoria epistêmica: autoridade de evidência, ciclo de vida de unknowns e referências depends_on.
    for rule_id, rule in sorted(rules_by_id.items()):
        confidence = rule.get("confidence")
        origin = rule.get("origin") if isinstance(rule.get("origin"), dict) else {}
        origin_authority = origin.get("evidence_authority")
        origin_ev_id = origin.get("evidence_id")
        origin_digest = origin.get("artifact_digest")

        # Anti-promoção silenciosa: regra CONFIRMED jamais pode se apoiar em autoridade 'inferred'.
        if confidence == "CONFIRMED" and origin_authority == "inferred":
            errors.append(
                CheckIssue(
                    code="INVALID_EVIDENCE_AUTHORITY",
                    severity="error",
                    file=ledger_rel,
                    rule_id=rule_id,
                    message=(
                        f"Violação de autoridade epistêmica: regra {rule_id} marcada como "
                        f"CONFIRMED não pode declarar origin.evidence_authority='inferred'."
                    ),
                )
            )

        # Validação de referência a evidence_id autenticado no bundle.
        if isinstance(origin_ev_id, str):
            if evidence_bundle_data is not None:
                ev_record = evidence_by_id.get(origin_ev_id)
                if ev_record is None:
                    errors.append(
                        CheckIssue(
                            code="MISSING_EVIDENCE_REF",
                            severity="error",
                            file=ledger_rel,
                            rule_id=rule_id,
                            message=(
                                f"Regra {rule_id} referencia evidence_id '{origin_ev_id}' "
                                f"inexistente em {EVIDENCE_BUNDLE_REL_PATH.as_posix()}."
                            ),
                        )
                    )
                else:
                    if confidence == "CONFIRMED" and ev_record.get("authority") == "inferred":
                        errors.append(
                            CheckIssue(
                                code="INVALID_EVIDENCE_AUTHORITY",
                                severity="error",
                                file=ledger_rel,
                                rule_id=rule_id,
                                message=(
                                    f"Violação de autoridade epistêmica: regra CONFIRMED {rule_id} "
                                    f"aponta para evidência '{origin_ev_id}' com authority='inferred'."
                                ),
                            )
                        )
                    if (
                        isinstance(origin_digest, str)
                        and ev_record.get("artifact_digest") != origin_digest
                    ):
                        errors.append(
                            CheckIssue(
                                code="EVIDENCE_DIGEST_MISMATCH",
                                severity="error",
                                file=ledger_rel,
                                rule_id=rule_id,
                                message=(
                                    f"Digest SHA-256 de {rule_id} diverge do registro autenticado "
                                    f"'{origin_ev_id}' em {EVIDENCE_BUNDLE_REL_PATH.as_posix()}."
                                ),
                            )
                        )
            else:
                issue = CheckIssue(
                    code="MISSING_EVIDENCE_REF",
                    severity="error" if check_reimagine else "warning",
                    file=ledger_rel,
                    rule_id=rule_id,
                    message=(
                        f"Regra {rule_id} referencia evidence_id '{origin_ev_id}', mas "
                        f"{EVIDENCE_BUNDLE_REL_PATH.as_posix()} não foi encontrado."
                    ),
                )
                if check_reimagine:
                    errors.append(issue)
                else:
                    warnings.append(issue)

        # Validação do ciclo de vida de unknowns (open, resolved, reopened).
        ul = rule.get("unknown_lifecycle")
        if isinstance(ul, dict):
            ul_status = ul.get("status")
            if ul_status in {"open", "reopened"}:
                active_unknown_ids[rule_id] = str(ul_status)
            elif ul_status == "resolved":
                if confidence == "GAP":
                    errors.append(
                        CheckIssue(
                            code="INCONSISTENT_UNKNOWN_STATE",
                            severity="error",
                            file=ledger_rel,
                            rule_id=rule_id,
                            message=(
                                f"Regra {rule_id} declara unknown_lifecycle.status='resolved', "
                                f"mas ainda permanece com confidence='GAP'."
                            ),
                        )
                    )
                res_ev_id = ul.get("resolution_evidence_id")
                if isinstance(res_ev_id, str) and evidence_bundle_data is not None:
                    res_rec = evidence_by_id.get(res_ev_id)
                    if res_rec is None:
                        errors.append(
                            CheckIssue(
                                code="MISSING_EVIDENCE_REF",
                                severity="error",
                                file=ledger_rel,
                                rule_id=rule_id,
                                message=(
                                    f"resolution_evidence_id '{res_ev_id}' de {rule_id} não existe "
                                    f"em {EVIDENCE_BUNDLE_REL_PATH.as_posix()}."
                                ),
                            )
                        )
                    elif res_rec.get("authority") == "inferred":
                        errors.append(
                            CheckIssue(
                                code="INVALID_EVIDENCE_AUTHORITY",
                                severity="error",
                                file=ledger_rel,
                                rule_id=rule_id,
                                message=(
                                    f"Resolução de unknown em {rule_id} não pode se apoiar em "
                                    f"evidência '{res_ev_id}' com authority='inferred'."
                                ),
                            )
                        )

        # Validação estrutural de depends_on.
        deps = rule.get("depends_on") or []
        if deps:
            rules_with_dependencies += 1
            for dep_id in deps:
                if not isinstance(dep_id, str):
                    continue
                if dep_id == rule_id:
                    errors.append(
                        CheckIssue(
                            code="SELF_RULE_DEPENDENCY",
                            severity="error",
                            file=ledger_rel,
                            rule_id=rule_id,
                            message=f"Regra {rule_id} não pode declarar depends_on em si mesma.",
                        )
                    )
                elif dep_id not in rules_by_id:
                    errors.append(
                        CheckIssue(
                            code="ORPHAN_RULE_DEPENDENCY",
                            severity="error",
                            file=ledger_rel,
                            rule_id=rule_id,
                            message=(
                                f"Regra {rule_id} depende de '{dep_id}', que não existe em "
                                f"rule-ledger.yaml."
                            ),
                        )
                    )

    # Na fase discovery isolada, GAPs e unknowns abertos/reabertos bloqueiam se strict_gaps=True.
    if phase == "discovery" and gap_rule_ids:
        severity = "error" if strict_gaps else "warning"
        issue = CheckIssue(
            code="UNRESOLVED_GAP",
            severity=severity,
            file=ledger_rel,
            message=(
                f"Regras com confiança GAP pendentes de resolução humana: "
                f"{', '.join(gap_rule_ids)}"
            ),
        )
        if strict_gaps:
            errors.append(issue)
        else:
            warnings.append(issue)

    if phase == "discovery" and active_unknown_ids:
        severity = "error" if strict_gaps else "warning"
        formatted = ", ".join(f"{rid} ({st})" for rid, st in sorted(active_unknown_ids.items()))
        issue = CheckIssue(
            code="OPEN_UNKNOWN",
            severity=severity,
            file=ledger_rel,
            message=f"Incertezas residuais ativas em unknown_lifecycle: {formatted}",
        )
        if strict_gaps:
            errors.append(issue)
        else:
            warnings.append(issue)

    decisions_by_id: dict[str, dict[str, Any]] = {}
    ux_data: dict[str, Any] | None = None
    klm_data: dict[str, Any] | None = None
    target_model_data: dict[str, Any] | None = None
    thin_slices_data: dict[str, Any] | None = None
    parity_data: dict[str, Any] | None = None
    referenced_divergences: dict[str, list[str]] = {}
    workspace_ids: set[str] = set()
    target_table_columns: dict[str, dict[str, dict[str, Any]]] = {}
    slices_total: int = 0

    if check_reimagine:
        # 2. Validação de artefatos da Fase 2 (Re-imagination).
        decisions_rel = "reimagine/rule-decisions.yaml"
        decisions_data, decisions_issues = validate_yaml_against_schema(
            resolved_reforge / decisions_rel,
            SCHEMA_FILES["rule_decisions"],
            rel_label=decisions_rel,
            schemas_dir=resolved_schemas,
        )
        errors.extend(decisions_issues)

        ux_rel = "reimagine/ux-consolidation-map.yaml"
        ux_data, ux_issues = validate_yaml_against_schema(
            resolved_reforge / ux_rel,
            SCHEMA_FILES["ux_consolidation_map"],
            rel_label=ux_rel,
            schemas_dir=resolved_schemas,
        )
        errors.extend(ux_issues)

        klm_rel = "reimagine/klm-budget.yaml"
        klm_data, klm_issues = validate_yaml_against_schema(
            resolved_reforge / klm_rel,
            SCHEMA_FILES["klm_budget"],
            rel_label=klm_rel,
            schemas_dir=resolved_schemas,
        )
        errors.extend(klm_issues)

        if decisions_data is not None:
            decisions_by_id = _extract_unique_decisions(decisions_data, errors)

            # Invariante 1: Cobertura de decisão 100% (sem regras sem decisão e sem órfãos).
            for rule_id in sorted(rules_by_id.keys()):
                if rule_id not in decisions_by_id:
                    errors.append(
                        CheckIssue(
                            code="UNDECIDED_RULE",
                            severity="error",
                            file=decisions_rel,
                            rule_id=rule_id,
                            message=(
                                f"Invariante 1 violada: regra {rule_id} existe em "
                                f"rule-ledger.yaml mas não possui decisão em rule-decisions.yaml."
                            ),
                        )
                    )

            for rule_id in sorted(decisions_by_id.keys()):
                if rule_id not in rules_by_id:
                    errors.append(
                        CheckIssue(
                            code="ORPHAN_DECISION",
                            severity="error",
                            file=decisions_rel,
                            rule_id=rule_id,
                            message=(
                                f"Invariante 1 violada: decisão órfã para {rule_id} em "
                                f"rule-decisions.yaml sem correspondente em rule-ledger.yaml."
                            ),
                        )
                    )

            # Invariante 2: Zero lacuna GAP não resolvida em regras ativas (verdict != RETIRE).
            for rule_id in gap_rule_ids:
                decision = decisions_by_id.get(rule_id)
                verdict = decision.get("verdict") if decision else None
                if verdict != "RETIRE":
                    errors.append(
                        CheckIssue(
                            code="UNRESOLVED_GAP",
                            severity="error",
                            file=ledger_rel,
                            rule_id=rule_id,
                            message=(
                                f"Invariante 2 violada: regra {rule_id} permanece com "
                                f"confidence=GAP e veredito '{verdict or 'AUSENTE'}' "
                                f"(apenas regras aposentadas com RETIRE podem manter GAP)."
                            ),
                        )
                    )

            # Invariante 2b: Incertezas residuais abertas ou reabertas bloqueiam regras ativas.
            for rule_id, ul_status in sorted(active_unknown_ids.items()):
                decision = decisions_by_id.get(rule_id)
                verdict = decision.get("verdict") if decision else None
                if verdict != "RETIRE":
                    code = "REOPENED_UNKNOWN" if ul_status == "reopened" else "OPEN_UNKNOWN"
                    errors.append(
                        CheckIssue(
                            code=code,
                            severity="error",
                            file=ledger_rel,
                            rule_id=rule_id,
                            message=(
                                f"Invariante 2 violada: regra ativa {rule_id} possui "
                                f"unknown_lifecycle.status='{ul_status}' pendente de resolução."
                            ),
                        )
                    )

            # Invariante 2c: Fecho transitivo de dependências (depends_on) entre regras.
            for rule_id, decision in sorted(decisions_by_id.items()):
                verdict = decision.get("verdict")
                if verdict == "RETIRE" or rule_id not in rules_by_id:
                    continue
                transitive_deps = _collect_transitive_dependencies(rule_id, rules_by_id)
                for dep_id in transitive_deps:
                    dep_rule = rules_by_id.get(dep_id)
                    if dep_rule is None:
                        continue
                    dep_decision = decisions_by_id.get(dep_id)
                    dep_verdict = dep_decision.get("verdict") if dep_decision else None
                    dep_ul_status = _rule_has_active_unknown(dep_rule)
                    if dep_verdict != "RETIRE" and (
                        dep_rule.get("confidence") == "GAP" or dep_ul_status is not None
                    ):
                        errors.append(
                            CheckIssue(
                                code="DEPENDENCY_UNRESOLVED_GAP",
                                severity="error",
                                file=ledger_rel,
                                rule_id=rule_id,
                                message=(
                                    f"Fecho transitivo violado: regra ativa {rule_id} depende "
                                    f"de {dep_id}, que possui lacuna GAP ou unknown ativo."
                                ),
                            )
                        )
                    elif dep_verdict == "RETIRE" and verdict == "PRESERVE":
                        errors.append(
                            CheckIssue(
                                code="DEPENDENCY_RETIRED_CONFLICT",
                                severity="error",
                                file=decisions_rel,
                                rule_id=rule_id,
                                message=(
                                    f"Fecho transitivo violado: regra PRESERVE {rule_id} depende "
                                    f"de regra aposentada (RETIRE) {dep_id} sem divergência "
                                    f"intencional (EVOLVE/DIV-NNN)."
                                ),
                            )
                        )

            # Invariante 5 (parte 1): Vereditos divergentes devem declarar intended_divergence_id.
            for rule_id, decision in sorted(decisions_by_id.items()):
                verdict = decision.get("verdict")
                div_id = decision.get("intended_divergence_id")
                if verdict in DIVERGENCE_VERDICTS:
                    if not isinstance(div_id, str) or not DIVERGENCE_ID_PATTERN.match(div_id):
                        errors.append(
                            CheckIssue(
                                code="MISSING_DIVERGENCE_ID",
                                severity="error",
                                file=decisions_rel,
                                rule_id=rule_id,
                                message=(
                                    f"Invariante 5 violada: regra {rule_id} com veredito "
                                    f"{verdict} exige intended_divergence_id válido (DIV-NNN)."
                                ),
                            )
                        )
                    else:
                        referenced_divergences.setdefault(div_id, []).append(rule_id)
                elif isinstance(div_id, str) and DIVERGENCE_ID_PATTERN.match(div_id):
                    referenced_divergences.setdefault(div_id, []).append(rule_id)

        # Invariante 3: Alocação fechada na UX consolidada e vínculo com KLM.
        allocated_rules: set[str] = set()
        absorbed_shadows: set[str] = set()

        if ux_data is not None:
            for ws_idx, workspace in enumerate(ux_data.get("workspaces", [])):
                if not isinstance(workspace, dict):
                    continue
                ws_id = workspace.get("id")
                if isinstance(ws_id, str):
                    if ws_id in workspace_ids:
                        errors.append(
                            CheckIssue(
                                code="DUPLICATE_WORKSPACE_ID",
                                severity="error",
                                file=ux_rel,
                                path=f"workspaces[{ws_idx}].id",
                                message=f"ID de workspace duplicado em ux-consolidation-map.yaml: {ws_id}",
                            )
                        )
                    workspace_ids.add(ws_id)

                for sh_idx, sh_id in enumerate(workspace.get("absorbs_shadow_it") or []):
                    if not isinstance(sh_id, str):
                        continue
                    absorbed_shadows.add(sh_id)
                    if rules_by_id and sh_id not in rules_by_id:
                        errors.append(
                            CheckIssue(
                                code="ORPHAN_SHADOW_ABSORPTION",
                                severity="error",
                                file=ux_rel,
                                rule_id=sh_id,
                                path=f"workspaces[{ws_idx}].absorbs_shadow_it[{sh_idx}]",
                                message=(
                                    f"Item de Shadow IT {sh_id} em absorbs_shadow_it "
                                    f"não existe em rule-ledger.yaml."
                                ),
                            )
                        )

                for alloc_idx, alloc in enumerate(workspace.get("rule_allocation") or []):
                    if not isinstance(alloc, dict):
                        continue
                    rule_id = alloc.get("rule_id")
                    if not isinstance(rule_id, str):
                        continue
                    allocated_rules.add(rule_id)
                    if rules_by_id and rule_id not in rules_by_id:
                        errors.append(
                            CheckIssue(
                                code="ORPHAN_UX_RULE",
                                severity="error",
                                file=ux_rel,
                                rule_id=rule_id,
                                path=f"workspaces[{ws_idx}].rule_allocation[{alloc_idx}].rule_id",
                                message=(
                                    f"Invariante 3 violada: regra {rule_id} alocada em "
                                    f"{ws_id} não existe em rule-ledger.yaml."
                                ),
                            )
                        )
                    elif (
                        rule_id in decisions_by_id
                        and decisions_by_id[rule_id].get("verdict") == "RETIRE"
                    ):
                        errors.append(
                            CheckIssue(
                                code="RETIRED_IN_UX",
                                severity="error",
                                file=ux_rel,
                                rule_id=rule_id,
                                path=f"workspaces[{ws_idx}].rule_allocation[{alloc_idx}].rule_id",
                                message=(
                                    f"Invariante 3 violada: regra aposentada (RETIRE) "
                                    f"{rule_id} não deve permanecer alocada em {ws_id}."
                                ),
                            )
                        )

            for rule_id, decision in sorted(decisions_by_id.items()):
                rule = rules_by_id.get(rule_id)
                if rule is None:
                    continue
                verdict = decision.get("verdict")
                if verdict in UX_REQUIRED_VERDICTS and rule.get("ui_impact") is True:
                    if rule_id not in allocated_rules:
                        errors.append(
                            CheckIssue(
                                code="MISSING_UX_ALLOCATION",
                                severity="error",
                                file=ux_rel,
                                rule_id=rule_id,
                                message=(
                                    f"Invariante 3 violada: regra {rule_id} (veredito {verdict}, "
                                    f"ui_impact=true) não está alocada em nenhum workspace "
                                    f"de ux-consolidation-map.yaml."
                                ),
                            )
                        )
                if rule_id.startswith("SH-") and verdict == "ABSORB_SHADOW":
                    if rule_id not in absorbed_shadows:
                        errors.append(
                            CheckIssue(
                                code="MISSING_SHADOW_ABSORPTION",
                                severity="error",
                                file=ux_rel,
                                rule_id=rule_id,
                                message=(
                                    f"Invariante 3 violada: item de Shadow IT {rule_id} com "
                                    f"veredito ABSORB_SHADOW precisa constar em absorbs_shadow_it "
                                    f"de pelo menos um workspace."
                                ),
                            )
                        )

        if klm_data is not None and workspace_ids:
            klm_ws_id = klm_data.get("workspace_id")
            if isinstance(klm_ws_id, str) and klm_ws_id not in workspace_ids:
                errors.append(
                    CheckIssue(
                        code="UNKNOWN_KLM_WORKSPACE",
                        severity="error",
                        file=klm_rel,
                        path="workspace_id",
                        message=(
                            f"Workspace '{klm_ws_id}' referenciado em klm-budget.yaml "
                            f"não está definido em ux-consolidation-map.yaml."
                        ),
                    )
                )

        # 2b. Validação automática de reimagine/target-data-model.yaml (Invariantes 6 e 7).
        target_model_rel = "reimagine/target-data-model.yaml"
        if (resolved_reforge / target_model_rel).is_file():
            target_model_data, tm_issues = validate_yaml_against_schema(
                resolved_reforge / target_model_rel,
                SCHEMA_FILES["target_data_model"],
                rel_label=target_model_rel,
                schemas_dir=resolved_schemas,
            )
            errors.extend(tm_issues)
            if target_model_data is not None:
                target_table_columns, _ = _validate_target_data_model_and_lineage(
                    target_model_data=target_model_data,
                    data_catalog_data=data_catalog_data,
                    target_model_rel=target_model_rel,
                    referenced_divergences=referenced_divergences,
                    errors=errors,
                )

        # 2c. Validação de reimagine/thin-slices.yaml (obrigatório em phase='handoff'; automático se existir).
        thin_slices_rel = "reimagine/thin-slices.yaml"
        thin_slices_path = resolved_reforge / thin_slices_rel
        if require_thin_slices or thin_slices_path.is_file():
            raw_thin_data: Any = None
            if thin_slices_path.is_file():
                try:
                    raw_thin_data = yaml.safe_load(thin_slices_path.read_text(encoding="utf-8"))
                except (OSError, yaml.YAMLError):
                    raw_thin_data = None

            is_legacy_v1_slices = (
                not require_thin_slices
                and target_model_data is None
                and _is_legacy_v1_thin_slices(raw_thin_data)
            )
            if not is_legacy_v1_slices:
                thin_slices_data, ts_issues = validate_yaml_against_schema(
                    thin_slices_path,
                    SCHEMA_FILES["thin_slices"],
                    rel_label=thin_slices_rel,
                    schemas_dir=resolved_schemas,
                )
                errors.extend(ts_issues)
                if thin_slices_data is not None:
                    slices_total = _validate_thin_slices(
                        thin_slices_data=thin_slices_data,
                        thin_slices_rel=thin_slices_rel,
                        rules_by_id=rules_by_id,
                        decisions_by_id=decisions_by_id,
                        workspace_ids=workspace_ids,
                        target_table_names=set(target_table_columns.keys()),
                        referenced_divergences=referenced_divergences,
                        errors=errors,
                    )

    parity_by_id: dict[str, dict[str, Any]] = {}
    if check_verification:
        # 3. Validação da Fase 3 (Verification & Outcome Parity).
        parity_rel = "verification/parity-matrix.yaml"
        parity_data, parity_issues = validate_yaml_against_schema(
            resolved_reforge / parity_rel,
            SCHEMA_FILES["parity_matrix"],
            rel_label=parity_rel,
            schemas_dir=resolved_schemas,
        )
        errors.extend(parity_issues)

        if parity_data is not None:
            for idx, entry in enumerate(parity_data.get("coverage", [])):
                if not isinstance(entry, dict):
                    continue
                rule_id = entry.get("rule_id")
                if not isinstance(rule_id, str):
                    continue
                if rule_id in parity_by_id:
                    errors.append(
                        CheckIssue(
                            code="DUPLICATE_PARITY_RULE",
                            severity="error",
                            file=parity_rel,
                            rule_id=rule_id,
                            path=f"coverage[{idx}].rule_id",
                            message=f"Entrada duplicada em parity-matrix.yaml para {rule_id}.",
                        )
                    )
                else:
                    parity_by_id[rule_id] = entry

                div_id = entry.get("intended_divergence_id")
                if isinstance(div_id, str) and DIVERGENCE_ID_PATTERN.match(div_id):
                    referenced_divergences.setdefault(div_id, []).append(rule_id)

            # Invariante 4: Cobertura completa e consistente no Oráculo de Paridade.
            for rule_id, entry in sorted(parity_by_id.items()):
                if rule_id not in rules_by_id:
                    errors.append(
                        CheckIssue(
                            code="ORPHAN_PARITY_RULE",
                            severity="error",
                            file=parity_rel,
                            rule_id=rule_id,
                            message=(
                                f"Invariante 4 violada: regra {rule_id} em parity-matrix.yaml "
                                f"não existe em rule-ledger.yaml."
                            ),
                        )
                    )
                    continue

                decision = decisions_by_id.get(rule_id)
                if decision is None:
                    continue

                decision_verdict = decision.get("verdict")
                parity_verdict = entry.get("verdict")
                if decision_verdict == "RETIRE":
                    errors.append(
                        CheckIssue(
                            code="RETIRED_IN_PARITY",
                            severity="error",
                            file=parity_rel,
                            rule_id=rule_id,
                            message=(
                                f"Invariante 4 violada: regra aposentada (RETIRE) {rule_id} "
                                f"não pode constar em parity-matrix.yaml."
                            ),
                        )
                    )
                    continue

                if parity_verdict != decision_verdict:
                    errors.append(
                        CheckIssue(
                            code="PARITY_VERDICT_MISMATCH",
                            severity="error",
                            file=parity_rel,
                            rule_id=rule_id,
                            message=(
                                f"Invariante 4 violada: regra {rule_id} possui veredito "
                                f"'{parity_verdict}' em parity-matrix.yaml, mas "
                                f"'{decision_verdict}' em rule-decisions.yaml."
                            ),
                        )
                    )

                decision_div = decision.get("intended_divergence_id")
                parity_div = entry.get("intended_divergence_id")
                if decision_div != parity_div:
                    errors.append(
                        CheckIssue(
                            code="PARITY_DIVERGENCE_MISMATCH",
                            severity="error",
                            file=parity_rel,
                            rule_id=rule_id,
                            message=(
                                f"Invariante 4 violada: intended_divergence_id de {rule_id} "
                                f"diverge entre rule-decisions.yaml ('{decision_div}') e "
                                f"parity-matrix.yaml ('{parity_div}')."
                            ),
                        )
                    )

            for rule_id, decision in sorted(decisions_by_id.items()):
                verdict = decision.get("verdict")
                if verdict in PARITY_REQUIRED_VERDICTS and rule_id not in parity_by_id:
                    errors.append(
                        CheckIssue(
                            code="MISSING_PARITY_COVERAGE",
                            severity="error",
                            file=parity_rel,
                            rule_id=rule_id,
                            message=(
                                f"Invariante 4 violada: regra {rule_id} (veredito {verdict}) "
                                f"não possui cobertura de teste em parity-matrix.yaml."
                            ),
                        )
                    )

            # Invariante 8 (parte física): validação real dos arquivos .feature e cenários Gherkin.
            parity_tests_dir = resolved_reforge / "verification" / "parity-tests"
            has_parity_tests_dir = parity_tests_dir.is_dir() and any(
                parity_tests_dir.rglob("*.feature")
            )
            feature_scenarios_cache: dict[Path, set[str]] = {}
            for rule_id, entry in sorted(parity_by_id.items()):
                feature_file = entry.get("feature_file")
                if not isinstance(feature_file, str) or not feature_file.strip():
                    continue
                resolved_feature = _resolve_feature_file(resolved_reforge, feature_file)
                if resolved_feature is None:
                    if has_parity_tests_dir:
                        errors.append(
                            CheckIssue(
                                code="MISSING_FEATURE_FILE",
                                severity="error",
                                file=parity_rel,
                                rule_id=rule_id,
                                message=(
                                    f"Arquivo Gherkin '{feature_file}' referenciado por {rule_id} "
                                    f"em parity-matrix.yaml não foi encontrado em {resolved_reforge}."
                                ),
                            )
                        )
                    continue

                if resolved_feature not in feature_scenarios_cache:
                    feature_scenarios_cache[resolved_feature] = _extract_gherkin_scenarios(
                        resolved_feature
                    )
                available_scenarios = feature_scenarios_cache[resolved_feature]
                for scenario_name in entry.get("scenarios") or []:
                    if not isinstance(scenario_name, str) or not scenario_name.strip():
                        continue
                    if _normalize_scenario_name(scenario_name) not in available_scenarios:
                        errors.append(
                            CheckIssue(
                                code="MISSING_FEATURE_SCENARIO",
                                severity="error",
                                file=feature_file,
                                rule_id=rule_id,
                                message=(
                                    f"Cenário '{scenario_name}' listado para {rule_id} em "
                                    f"parity-matrix.yaml não existe em '{feature_file}'."
                                ),
                            )
                        )

    # Invariante 5 (parte 2): Documentação das divergências em intended-divergence-log.md.
    if check_reimagine and referenced_divergences:
        div_log_rel = "reimagine/intended-divergence-log.md"
        div_log_path = resolved_reforge / div_log_rel
        if div_log_path.is_file():
            raw_div_log_text = div_log_path.read_text(encoding="utf-8")
            # Remove comentários HTML para evitar falso positivo em anotações ou comentários ocultos.
            div_log_text = re.sub(r"<!--.*?-->", "", raw_div_log_text, flags=re.DOTALL)
            for div_id in sorted(referenced_divergences.keys()):
                if not re.search(rf"\b{re.escape(div_id)}\b", div_log_text):
                    related = ", ".join(sorted(set(referenced_divergences[div_id])))
                    errors.append(
                        CheckIssue(
                            code="UNDOCUMENTED_DIVERGENCE",
                            severity="error",
                            file=div_log_rel,
                            message=(
                                f"Invariante 5 violada: divergência {div_id} (referenciada "
                                f"por {related}) não está documentada em {div_log_rel}."
                            ),
                        )
                    )
        else:
            missing_divs = ", ".join(sorted(referenced_divergences.keys()))
            if check_verification:
                errors.append(
                    CheckIssue(
                        code="MISSING_DIVERGENCE_LOG",
                        severity="error",
                        file=div_log_rel,
                        message=(
                            f"Invariante 5 violada: arquivo obrigatório {div_log_rel} não "
                            f"encontrado para documentar as divergências: {missing_divs}."
                        ),
                    )
                )
            else:
                warnings.append(
                    CheckIssue(
                        code="MISSING_DIVERGENCE_LOG",
                        severity="warning",
                        file=div_log_rel,
                        message=(
                            f"Arquivo {div_log_rel} ainda não existe; será obrigatório na "
                            f"fase verification para documentar: {missing_divs}."
                        ),
                    )
                )

    summary: dict[str, Any] = {
        "rules_total": len(rules_by_id),
        "decisions_total": len(decisions_by_id),
        "gap_rules": len(gap_rule_ids),
        "active_unknowns_total": len(active_unknown_ids),
        "evidence_records_total": len(evidence_by_id),
        "rules_with_dependencies": rules_with_dependencies,
        "state_machines_total": state_machines_total,
        "legacy_tables_total": len(data_catalog_data.get("tables", []))
        if isinstance(data_catalog_data, dict)
        else 0,
        "target_tables_total": len(target_table_columns),
        "slices_total": slices_total,
        "workspaces_total": len(ux_data.get("workspaces", [])) if isinstance(ux_data, dict) else 0,
        "parity_entries_total": len(parity_by_id),
        "divergences_referenced": sorted(referenced_divergences.keys()),
        "errors_count": len(errors),
        "warnings_count": len(warnings),
    }

    return LedgerCheckReport(
        passed=len(errors) == 0,
        phase=phase,
        errors=errors,
        warnings=warnings,
        summary=summary,
    )


def _format_report_text(report: LedgerCheckReport) -> str:
    """Formata o resultado de ledger_check para exibição humana em terminal."""
    status = "PASS" if report.passed else "FAIL"
    lines = [
        f"Ledger Check [{report.phase}]: {status}",
        (
            f"Resumo: regras={report.summary.get('rules_total', 0)}, "
            f"decisões={report.summary.get('decisions_total', 0)}, "
            f"workspaces={report.summary.get('workspaces_total', 0)}, "
            f"paridade={report.summary.get('parity_entries_total', 0)}, "
            f"erros={len(report.errors)}, avisos={len(report.warnings)}"
        ),
    ]
    if report.errors:
        lines.append("\nErros:")
        for issue in report.errors:
            loc = f"{issue.file} ({issue.path})" if issue.path else issue.file
            lines.append(f"  - [{issue.code}] {loc}: {issue.message}")
    if report.warnings:
        lines.append("\nAvisos:")
        for issue in report.warnings:
            loc = f"{issue.file} ({issue.path})" if issue.path else issue.file
            lines.append(f"  - [{issue.code}] {loc}: {issue.message}")
    return "\n".join(lines)


def _build_arg_parser() -> argparse.ArgumentParser:
    """Constrói o parser CLI para execução standalone de scripts/ledger_check.py."""
    parser = argparse.ArgumentParser(
        description="Valida schemas JSON e as 8 invariantes de fechamento do CodeSteer Reforge."
    )
    parser.add_argument(
        "reforge_dir",
        type=Path,
        help="Caminho para o diretório .reforge do projeto analisado.",
    )
    parser.add_argument(
        "--phase",
        choices=VALID_PHASES,
        default="all",
        help="Escopo de validação (padrão: all).",
    )
    parser.add_argument(
        "--strict-gaps",
        action="store_true",
        help="Trata regras GAP na fase discovery como erro bloqueante.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emite o relatório estruturado em JSON.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Ponto de entrada CLI do validador de livro-razão."""
    configure_utf8_stdio()
    parser = _build_arg_parser()
    args = parser.parse_args(argv)

    try:
        report = check_reforge_dir(
            reforge_dir=args.reforge_dir,
            phase=args.phase,
            strict_gaps=args.strict_gaps,
        )
    except (FileNotFoundError, ValueError) as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 1

    if args.as_json:
        print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    else:
        print(_format_report_text(report))
    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
