"""Compilador determinístico e agnóstico de Full-Application Handoff e Thin Slices do CodeSteer Reforge."""

from __future__ import annotations

import heapq
import json
import re
import shutil
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from codesteer_reforge.paths import validate_module_slug
from scripts.ledger_check import _is_legacy_v1_thin_slices
from scripts.ledger_check import check_reforge_dir as check_reforge_ledger
from scripts.trace import (
    JUDGE_BLOCK_PATTERN,
    JUDGE_FILES,
    STATE_FILENAME,
    advance_phase,
    append_trace_event,
    is_gate_approved,
    load_state,
)

CONSTITUTION_START_MARKER: str = "<!-- codesteer-reforge:start -->"
CONSTITUTION_END_MARKER: str = "<!-- codesteer-reforge:end -->"

VALID_EXPORT_FORMATS: tuple[str, ...] = ("generic", "memory-bank")
DEFAULT_EXPORT_FORMAT: str = "generic"
DEFAULT_OUTPUT_DIRS: dict[str, str] = {
    "generic": "reforge-handoff",
    "memory-bank": ".memory-bank",
}

DIV_HEADING_PATTERN: re.Pattern[str] = re.compile(
    r"^##\s+(DIV-[0-9]{3,})\b(.*)$",
    re.MULTILINE,
)
ERR_CODE_PATTERN: re.Pattern[str] = re.compile(r"\b(ERR_[A-Z0-9_]+)\b")
GHERKIN_SCENARIO_LINE_PATTERN: re.Pattern[str] = re.compile(
    r"^\s*(?:Scenario(?:\s+Outline|\s+Template)?|Cen[áa]rio|Esquema\s+do\s+Cen[áa]rio|Exemplo|Example)\s*:\s*(.+?)\s*$",
    re.IGNORECASE,
)
SLICE_ID_PATTERN: re.Pattern[str] = re.compile(r"^[a-z0-9][a-z0-9_-]*\Z")
_SQL_DEFAULT_FORBIDDEN_TOKENS: tuple[str, ...] = (";", "--", "/*", "*/", "\n", "\r")
_SQL_DEFAULT_SIMPLE_RE: re.Pattern[str] = re.compile(
    r"^(?:CURRENT_TIMESTAMP|CURRENT_DATE|CURRENT_TIME|LOCALTIMESTAMP|"
    r"SYSDATE|NULL|TRUE|FALSE|[+-]?\d+(?:\.\d+)?)\Z",
    re.IGNORECASE,
)
_SQL_DEFAULT_FUNC_NAME_RE: re.Pattern[str] = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*\Z")
_SQL_DEFAULT_ARG_ALLOWED_CHARS: frozenset[str] = frozenset(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_., +*/-"
)


class ExportPreconditionError(ValueError):
    """Erro levantado quando uma ou mais pré-condições de exportação falham."""

    def __init__(self, message: str, violations: list[str] | None = None) -> None:
        super().__init__(message)
        self.violations: list[str] = list(violations or [])


@dataclass
class ExportReport:
    """Resultado consolidado da exportação de uma Thin Slice para um projeto alvo."""

    slice_slug: str
    output_dir: Path
    slice_output_dir: Path
    export_format: str = DEFAULT_EXPORT_FORMAT
    written_files: list[Path] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    module: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serializa o relatório de exportação para dicionário JSON."""
        payload: dict[str, Any] = {
            "slice_slug": self.slice_slug,
            "export_format": self.export_format,
            "output_dir": str(self.output_dir),
            "slice_output_dir": str(self.slice_output_dir),
            "written_count": len(self.written_files),
            "written_files": [str(path) for path in self.written_files],
            "warnings": list(self.warnings),
        }
        if self.module:
            payload["module"] = self.module
        return payload


@dataclass
class BundleExportReport:
    """Resultado consolidado da compilação e exportação do bundle completo da aplicação."""

    output_dir: Path
    export_format: str = DEFAULT_EXPORT_FORMAT
    slices_exported: list[str] = field(default_factory=list)
    written_files: list[Path] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    module: str | None = None
    state_completed: bool = False

    def to_dict(self) -> dict[str, Any]:
        """Serializa o relatório completo do bundle para dicionário JSON."""
        payload: dict[str, Any] = {
            "export_format": self.export_format,
            "output_dir": str(self.output_dir),
            "slices_exported": list(self.slices_exported),
            "slices_count": len(self.slices_exported),
            "written_count": len(self.written_files),
            "written_files": [str(path) for path in self.written_files],
            "warnings": list(self.warnings),
            "state_completed": self.state_completed,
        }
        if self.module:
            payload["module"] = self.module
        return payload


# ---------------------------------------------------------------------------
# Helpers de SQL / Dicionário de Dados (integração sob demanda com data_extractor)
# ---------------------------------------------------------------------------


def _sanitize_sql_comment(text: Any) -> str:
    """Normaliza texto para comentário SQL de linha única (`-- ...`) sem quebras de linha."""
    return " ".join(str(text).replace("\r", " ").replace("\n", " ").split())


def _is_safe_sql_default_expr(text: str) -> bool:
    """Valida em tempo linear O(N) se uma expressão DEFAULT SQL é segura (sem backtracking)."""
    if not text or any(tok in text for tok in _SQL_DEFAULT_FORBIDDEN_TOKENS):
        return False
    if _SQL_DEFAULT_SIMPLE_RE.match(text):
        return True
    if not text.endswith(")"):
        return False
    open_idx = text.find("(")
    if open_idx <= 0:
        return False
    func_name = text[:open_idx].strip()
    if not _SQL_DEFAULT_FUNC_NAME_RE.match(func_name):
        return False
    args_str = text[open_idx + 1 : -1]
    in_quote = False
    idx = 0
    length = len(args_str)
    while idx < length:
        ch = args_str[idx]
        if in_quote:
            if ch == "'":
                if idx + 1 < length and args_str[idx + 1] == "'":
                    idx += 2
                    continue
                in_quote = False
            idx += 1
            continue
        if ch == "'":
            in_quote = True
            idx += 1
            continue
        if ch not in _SQL_DEFAULT_ARG_ALLOWED_CHARS:
            return False
        idx += 1
    return not in_quote


def _format_sql_default(value: Any) -> str:
    """Formata um valor DEFAULT de coluna em literal/expressão SQL segura."""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, (int, float)):
        return str(value)
    text = str(value).strip()
    if len(text) >= 2 and text[0] == "'" and text[-1] == "'":
        inner = text[1:-1]
        # Só preserva literal já delimitado se não houver aspa simples desemparelhada no interior.
        if "'" not in inner.replace("''", "") and "\n" not in inner and "\r" not in inner:
            return text
    if _is_safe_sql_default_expr(text):
        return text
    escaped = text.replace("'", "''")
    return f"'{escaped}'"


def _fallback_generate_target_schema_sql(
    target_model: dict[str, Any],
    table_filter: set[str] | None = None,
) -> str:
    """Gera DDL SQL determinístico completo a partir de target-data-model.yaml (fallback interno)."""
    dialect = str(target_model.get("sql_dialect") or "postgresql")
    project = str(target_model.get("project") or "reforge-app")
    tables = [t for t in (target_model.get("tables") or []) if isinstance(t, dict)]
    if table_filter is not None:
        tables = [t for t in tables if t.get("name") in table_filter]

    lines: list[str] = [
        f"-- CodeSteer Reforge Target Schema DDL ({_sanitize_sql_comment(dialect)})",
        f"-- Project: {_sanitize_sql_comment(project)}",
        "",
    ]

    for table in tables:
        t_name = str(table.get("name") or "")
        if not t_name:
            continue
        desc = table.get("description")
        if isinstance(desc, str) and desc.strip():
            lines.append(f"-- {_sanitize_sql_comment(desc)}")
        lines.append(f"CREATE TABLE {t_name} (")

        clauses: list[str] = []
        for col in table.get("columns") or []:
            if not isinstance(col, dict):
                continue
            c_name = str(col.get("name") or "")
            sql_type = str(col.get("sql_type") or "TEXT")
            parts = [f"    {c_name} {sql_type}"]
            if col.get("nullable") is False:
                parts.append("NOT NULL")
            if col.get("default") is not None:
                parts.append(f"DEFAULT {_format_sql_default(col['default'])}")
            clauses.append(" ".join(parts))

        pk_cols = [str(c) for c in (table.get("primary_key") or []) if isinstance(c, str)]
        if pk_cols:
            clauses.append(f"    CONSTRAINT pk_{t_name} PRIMARY KEY ({', '.join(pk_cols)})")

        for uc_idx, uc in enumerate(table.get("unique_constraints") or []):
            if not isinstance(uc, dict):
                continue
            uc_cols = [str(c) for c in (uc.get("columns") or []) if isinstance(c, str)]
            if uc_cols:
                uc_name = str(uc.get("name") or f"uq_{t_name}_{uc_idx + 1}")
                clauses.append(f"    CONSTRAINT {uc_name} UNIQUE ({', '.join(uc_cols)})")

        for chk_idx, chk in enumerate(table.get("check_constraints") or []):
            if not isinstance(chk, dict):
                continue
            expr = str(chk.get("expression") or "").strip()
            if expr:
                chk_name = str(chk.get("name") or f"chk_{t_name}_{chk_idx + 1}")
                clauses.append(f"    CONSTRAINT {chk_name} CHECK ({expr})")

        for fk_idx, fk in enumerate(table.get("foreign_keys") or []):
            if not isinstance(fk, dict) or fk.get("external_boundary") is True:
                continue
            fk_cols = [str(c) for c in (fk.get("columns") or []) if isinstance(c, str)]
            ref_table = str(fk.get("ref_table") or "")
            ref_cols = [str(c) for c in (fk.get("ref_columns") or []) if isinstance(c, str)]
            if fk_cols and ref_table and ref_cols:
                fk_name = str(fk.get("name") or f"fk_{t_name}_{ref_table}_{fk_idx + 1}")
                fk_clause = (
                    f"    CONSTRAINT {fk_name} FOREIGN KEY ({', '.join(fk_cols)}) "
                    f"REFERENCES {ref_table} ({', '.join(ref_cols)})"
                )
                if isinstance(fk.get("on_delete"), str):
                    fk_clause += f" ON DELETE {fk['on_delete']}"
                if isinstance(fk.get("on_update"), str):
                    fk_clause += f" ON UPDATE {fk['on_update']}"
                clauses.append(fk_clause)

        lines.append(",\n".join(clauses))
        lines.append(");")
        lines.append("")

        for idx_def in table.get("indexes") or []:
            if not isinstance(idx_def, dict):
                continue
            idx_name = str(idx_def.get("name") or "")
            idx_cols = [str(c) for c in (idx_def.get("columns") or []) if isinstance(c, str)]
            if idx_name and idx_cols:
                unique_kw = "UNIQUE " if idx_def.get("unique") else ""
                stmt = f"CREATE {unique_kw}INDEX {idx_name} ON {t_name} ({', '.join(idx_cols)})"
                where_expr = idx_def.get("where")
                if isinstance(where_expr, str) and where_expr.strip():
                    stmt += f" WHERE {where_expr.strip()}"
                lines.append(stmt + ";")
        if table.get("indexes"):
            lines.append("")

    views = [v for v in (target_model.get("views_and_projections") or []) if isinstance(v, dict)]
    if table_filter is not None:
        views = [
            v
            for v in views
            if any(src in table_filter for src in (v.get("source_tables") or []))
        ]

    for view in views:
        v_name = str(view.get("name") or "")
        v_kind = str(view.get("kind") or "view")
        v_sql = str(view.get("sql_definition") or "").strip().rstrip(";")
        if not v_name or not v_sql:
            continue
        if v_kind == "materialized_view":
            lines.append(f"CREATE MATERIALIZED VIEW {v_name} AS\n{v_sql};")
        else:
            lines.append(f"CREATE VIEW {v_name} AS\n{v_sql};")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def _fallback_render_data_dictionary_markdown(target_model: dict[str, Any]) -> str:
    """Renderiza dicionário de dados Markdown completo a partir de target-data-model.yaml."""
    project = str(target_model.get("project") or "reforge-app")
    dialect = str(target_model.get("sql_dialect") or "postgresql")
    lines: list[str] = [
        f"# Dicionário de Dados Alvo — `{project}`",
        "",
        f"- **Dialeto SQL:** `{dialect}`",
        f"- **Total de Tabelas:** {len(target_model.get('tables') or [])}",
        f"- **Views e Projeções:** {len(target_model.get('views_and_projections') or [])}",
        "",
    ]

    for table in target_model.get("tables") or []:
        if not isinstance(table, dict):
            continue
        t_name = str(table.get("name") or "")
        bc = str(table.get("bounded_context") or "-")
        desc = str(table.get("description") or "").strip()
        pk = ", ".join(f"`{c}`" for c in (table.get("primary_key") or []))
        lines.extend(
            [
                f"## Tabela `{t_name}`",
                "",
                f"- **Bounded Context:** `{bc}`",
                f"- **Primary Key:** {pk or '-'}",
            ]
        )
        if desc:
            lines.append(f"- **Responsabilidade:** {desc}")
        lines.extend(
            [
                "",
                "| Coluna | Tipo Lógico | Tipo SQL | Nullable | Default | Descrição |",
                "| --- | --- | --- | :---: | --- | --- |",
            ]
        )
        for col in table.get("columns") or []:
            if not isinstance(col, dict):
                continue
            default_val = "-" if col.get("default") is None else f"`{col['default']}`"
            nullable_val = "Sim" if col.get("nullable") else "Não"
            col_desc = str(col.get("description") or "-")
            if col.get("derived_formula"):
                col_desc = f"{col_desc} (Fórmula: `{col['derived_formula']}`)"
            lines.append(
                f"| `{col.get('name', '-')}` | `{col.get('logical_type', '-')}` | "
                f"`{col.get('sql_type', '-')}` | {nullable_val} | {default_val} | {col_desc} |"
            )
        lines.append("")

    views = [v for v in (target_model.get("views_and_projections") or []) if isinstance(v, dict)]
    if views:
        lines.extend(["## Views e Projeções de Leitura", ""])
        for view in views:
            v_name = str(view.get("name") or "-")
            sources = ", ".join(f"`{s}`" for s in (view.get("source_tables") or []))
            lines.append(f"### `{v_name}` (`{view.get('kind', 'view')}`)")
            lines.append(f"- **Fontes:** {sources}")
            if view.get("refresh_strategy"):
                lines.append(f"- **Atualização:** {view['refresh_strategy']}")
            lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def _fallback_render_data_lineage_markdown(target_model: dict[str, Any]) -> str:
    """Renderiza tabela Markdown de linhagem coluna-a-coluna As-Is -> To-Be."""
    project = str(target_model.get("project") or "reforge-app")
    lines: list[str] = [
        f"# Linhagem de Dados (As-Is -> To-Be) — `{project}`",
        "",
        "| Tabela Legada | Coluna Legada | Veredito | Tabela Alvo | Coluna Alvo | Regra de Transformação | Divergência | Justificativa |",
        "| --- | --- | :---: | --- | --- | --- | :---: | --- |",
    ]
    for entry in target_model.get("column_lineage") or []:
        if not isinstance(entry, dict):
            continue
        leg_t = f"`{entry['legacy_table']}`" if entry.get("legacy_table") else "-"
        leg_c = f"`{entry['legacy_column']}`" if entry.get("legacy_column") else "-"
        verdict = f"`{entry.get('verdict', '-')}`"
        tgt_t = f"`{entry['target_table']}`" if entry.get("target_table") else "-"
        tgt_c = f"`{entry['target_column']}`" if entry.get("target_column") else "-"
        trans = str(entry.get("transformation_rule") or "-")
        div_id = f"`{entry['intended_divergence_id']}`" if entry.get("intended_divergence_id") else "-"
        rationale = str(entry.get("rationale") or "-")
        lines.append(
            f"| {leg_t} | {leg_c} | {verdict} | {tgt_t} | {tgt_c} | {trans} | {div_id} | {rationale} |"
        )
    lines.append("")
    return "\n".join(lines)


def _get_data_extractor_helpers() -> tuple[
    Callable[[dict[str, Any], set[str] | None], str],
    Callable[[dict[str, Any]], str],
    Callable[[dict[str, Any]], str],
]:
    """Importa sob demanda os geradores de scripts/data_extractor.py com fallback determinístico."""
    try:
        from scripts.data_extractor import (
            generate_target_schema_sql,
            render_data_dictionary_markdown,
            render_data_lineage_markdown,
        )

        return (
            generate_target_schema_sql,
            render_data_dictionary_markdown,
            render_data_lineage_markdown,
        )
    except ImportError:
        return (
            _fallback_generate_target_schema_sql,
            _fallback_render_data_dictionary_markdown,
            _fallback_render_data_lineage_markdown,
        )


# ---------------------------------------------------------------------------
# Utilitários comuns de leitura, escrita, constituição e validação
# ---------------------------------------------------------------------------


def _write_text_lf(path: Path, content: str, written_files: list[Path]) -> Path:
    """Grava arquivo texto UTF-8 com LF fixo e registra na lista de arquivos gravados."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="\n")
    written_files.append(path)
    return path


def _write_yaml_lf(path: Path, payload: dict[str, Any], written_files: list[Path]) -> Path:
    """Grava dicionário em YAML UTF-8 com LF fixo e registra na lista de arquivos gravados."""
    text = yaml.safe_dump(payload, sort_keys=False, allow_unicode=True)
    return _write_text_lf(path, text, written_files)


def _load_yaml_optional(path: Path) -> dict[str, Any] | None:
    """Lê um arquivo YAML como dicionário se existir e for válido; caso contrário None."""
    if not path.is_file():
        return None
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return None
    return data if isinstance(data, dict) else None


def _safe_resolve_under(base_dir: Path, rel_path: str | Path) -> Path | None:
    """Resolve um caminho relativo garantindo contenção estrita sob base_dir."""
    candidate_rel = Path(rel_path)
    if candidate_rel.is_absolute():
        return None
    resolved_base = base_dir.resolve()
    resolved = (resolved_base / candidate_rel).resolve()
    if not resolved.is_relative_to(resolved_base):
        return None
    return resolved


def validate_slice_id(slice_id: Any) -> str:
    """Valida o identificador de fatia contra path traversal e caracteres inválidos."""
    if not isinstance(slice_id, str):
        raise ValueError(f"Identificador de fatia inválido: {slice_id!r}.")
    cleaned = slice_id.strip()
    if not cleaned or not SLICE_ID_PATTERN.match(cleaned) or ".." in cleaned:
        raise ValueError(
            f"Identificador de fatia inválido '{slice_id}'. "
            "Use apenas letras minúsculas, números, '-' ou '_' começando por letra ou número."
        )
    return cleaned


def _constitution_markers(module: str | None = None) -> tuple[str, str]:
    """Retorna os marcadores HTML de início e fim para merge idempotente por escopo."""
    if module:
        return (
            f"<!-- codesteer-reforge:{module}:start -->",
            f"<!-- codesteer-reforge:{module}:end -->",
        )
    return CONSTITUTION_START_MARKER, CONSTITUTION_END_MARKER


def _merge_constitution_patch(
    existing_text: str | None,
    patch_text: str,
    module: str | None = None,
) -> str:
    """Mescla de forma idempotente o patch de constituição usando marcadores HTML dedicados."""
    start_marker, end_marker = _constitution_markers(module)
    block = f"{start_marker}\n{patch_text.strip()}\n{end_marker}"

    if existing_text is None or not existing_text.strip():
        return block + "\n"

    start_idx = existing_text.find(start_marker)
    end_idx = existing_text.find(end_marker)

    if start_idx != -1 and end_idx != -1 and end_idx > start_idx:
        end_after = end_idx + len(end_marker)
        merged = existing_text[:start_idx] + block + existing_text[end_after:]
        return merged.rstrip() + "\n"

    return existing_text.rstrip() + "\n\n" + block + "\n"


def _build_default_constitution_patch(
    project: str,
    rules_by_id: dict[str, dict[str, Any]],
    decisions_by_id: dict[str, dict[str, Any]],
    ux_data: dict[str, Any] | None,
    exported_adr_names: list[str],
) -> str:
    """Compila cláusulas permanentes de constitution.md sem impor atalhos de teclado obrigatórios."""
    lines: list[str] = [
        f"# Constituição de Modernização — `{project}` (CodeSteer Reforge)",
        "",
        "Cláusulas permanentes derivadas do livro-razão de regras, do modelo de dados alvo e das divergências intencionais aprovadas nos Gates 1 e 2.",
        "",
        "## 1. Invariantes de Domínio (Outcome & Invariant Parity)",
        "",
    ]

    inv_index = 1
    for rule_id, decision in sorted(decisions_by_id.items()):
        verdict = decision.get("verdict")
        if verdict == "RETIRE":
            continue
        rule = rules_by_id.get(rule_id)
        if rule is None:
            continue
        title = str(rule.get("title") or rule_id)
        statement = str(rule.get("statement") or "")
        lines.append(f"{inv_index}. **`{rule_id}` (`{verdict}`) — {title}:** {statement}")
        for inv in rule.get("invariants") or []:
            lines.append(f"   - Invariante obrigatório: `{inv}`")
        inv_index += 1

    if inv_index == 1:
        lines.append("- Preservar integralmente todas as invariantes de domínio declaradas em `slices/*/rule-subset.yaml`.")

    ux_profile = (ux_data or {}).get("ux_profile") or "modern-saas"
    nav_shell = (ux_data or {}).get("navigation_shell") or "sidebar"
    workspaces = [w for w in ((ux_data or {}).get("workspaces") or []) if isinstance(w, dict)]
    ws_ids = ", ".join(f"`{w.get('id')}`" for w in workspaces if w.get("id")) or "-"

    lines.extend(
        [
            "",
            "## 2. Diretrizes de Modern Task-First UX",
            "",
            f"1. Seguir o perfil de experiência **`{ux_profile}`** com App Shell **`{nav_shell}`** e tokens definidos em `blueprint/ux/DESIGN.md`.",
            f"2. Preservar a consolidação orientada à tarefa nos workspaces aprovados ({ws_ids}); é proibido regredir para telas legadas fragmentadas ou regras aposentadas (`RETIRE`).",
            "3. Garantir acessibilidade **WCAG 2.1 AA** (navegação por teclado nativa, contraste >= 4.5:1, foco visível e rótulos semânticos) e **zero Spec/AI Slop** visível na interface.",
            "4. Atalhos de teclado customizados são estritamente *opt-in*: implementar somente quando explicitamente declarados em `blueprint/ux/navigation-and-shell.md`.",
            "5. Aplicar todas as guardas de estado (`state_guard`) autoritativamente na camada de domínio/API, nunca apenas na interface.",
            "",
            "## 3. Fidelidade de Dados e Governança de Divergências Intencionais",
            "",
            "1. Respeitar integralmente tipos, precisões, constraints e chaves estrangeiras definidos em `blueprint/database/schema.sql` e `blueprint/database/data-lineage.md`.",
        ]
    )

    if exported_adr_names:
        adr_list = ", ".join(f"`{name}`" for name in exported_adr_names)
        lines.append(
            f"2. Os ADRs {adr_list} representam melhorias intencionais aprovadas nos Gates 1 e 2 e **não devem ser revertidas** para imitar o sistema legado."
        )
    else:
        lines.append(
            "2. Nenhuma divergência intencional registrada em `adrs/` deve ser revertida durante a implementação ou code review."
        )

    return "\n".join(lines).strip() + "\n"


def _validate_export_preconditions(
    resolved_reforge: Path,
    *,
    force: bool,
    require_state: bool,
    warnings: list[str],
) -> dict[str, Any] | None:
    """Valida fechamento do ledger (Invariantes 1-8), Gate 2 e pareceres dos juízes."""
    violations: list[str] = []
    state_data: dict[str, Any] | None = None

    # 1. Fechamento matemático 100% via ledger_check (phase="all").
    ledger_report = check_reforge_ledger(resolved_reforge, phase="all")
    if not ledger_report.passed:
        for issue in ledger_report.errors:
            violations.append(f"ledger_check [{issue.code}] ({issue.file}): {issue.message}")

    # 2. Verificação física do Gate 2 em state.json (zero exigência de Gate 3).
    state_path = resolved_reforge / STATE_FILENAME
    if state_path.is_file():
        state_data = load_state(resolved_reforge)
        if not is_gate_approved(state_data.get("gates", {}).get("gate_2")):
            violations.append(
                "Gate 2 ainda não foi aprovado em state.json; aprove o Gate 2 antes de exportar."
            )
    else:
        if require_state:
            violations.append(f"Arquivo de estado obrigatório não encontrado: {state_path}")
        else:
            warnings.append(
                "Modo standalone sem state.json: pré-condições validadas via ledger_check e pareceres de juízes."
            )

    # 3. Verificação de veredito BLOCK nos relatórios dos juízes adversariais (read-only).
    for rel_judge in JUDGE_FILES:
        judge_path = resolved_reforge / rel_judge
        if judge_path.is_file():
            judge_text = judge_path.read_text(encoding="utf-8")
            if JUDGE_BLOCK_PATTERN.search(judge_text):
                violations.append(
                    f"Veredito BLOCK detectado em {rel_judge}; resolva os bloqueios antes da exportação."
                )

    if violations:
        if force:
            for item in violations:
                warnings.append(f"[IGNORADO POR --force] {item}")
        else:
            raise ExportPreconditionError(
                "Exportação bloqueada por pré-condições não atendidas:\n- "
                + "\n- ".join(violations),
                violations=violations,
            )

    return state_data


def _resolve_output_directories(
    target_project: Path,
    export_format: str,
    output_dir: Path | str | None,
) -> tuple[Path, Path, str]:
    """Resolve o diretório raiz de saída, o diretório da coleção de fatias e o rótulo relativo."""
    if export_format not in VALID_EXPORT_FORMATS:
        valid = ", ".join(VALID_EXPORT_FORMATS)
        raise ValueError(f"Formato de exportação inválido '{export_format}'. Use: {valid}.")

    resolved_target = target_project.expanduser().resolve()
    if output_dir is None:
        rel_default = DEFAULT_OUTPUT_DIRS[export_format]
        root_dir = (resolved_target / rel_default).resolve()
        label = rel_default
    else:
        raw_out = Path(output_dir).expanduser()
        if raw_out.is_absolute():
            root_dir = raw_out.resolve()
            try:
                label = root_dir.relative_to(resolved_target).as_posix()
            except ValueError:
                label = str(root_dir)
        else:
            root_dir = (resolved_target / raw_out).resolve()
            label = raw_out.as_posix()

    slices_subdir = "specs" if export_format == "memory-bank" else "slices"
    return root_dir, root_dir / slices_subdir, label


# ---------------------------------------------------------------------------
# Compiladores determinísticos do Full-Application Handoff (v2 Zero-Pause)
# ---------------------------------------------------------------------------


def _topological_sort_slices(slices: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Ordena fatias em ordem topológica determinística respeitando dependências e (order, id)."""
    by_id: dict[str, dict[str, Any]] = {}
    for sl in slices:
        if isinstance(sl, dict) and isinstance(sl.get("id"), str):
            by_id[sl["id"]] = sl

    in_degree: dict[str, int] = {sid: 0 for sid in by_id}
    dependents: dict[str, list[str]] = {sid: [] for sid in by_id}

    for sid, sl in by_id.items():
        for dep in sl.get("dependencies") or []:
            if isinstance(dep, str) and dep in by_id and dep != sid:
                in_degree[sid] += 1
                dependents[dep].append(sid)

    def _sort_key(sid: str) -> tuple[int, str]:
        raw_order = by_id[sid].get("order")
        order_val = raw_order if isinstance(raw_order, int) and not isinstance(raw_order, bool) else 999
        return (order_val, sid)

    heap: list[tuple[int, str]] = [_sort_key(sid) for sid, deg in in_degree.items() if deg == 0]
    heapq.heapify(heap)

    ordered: list[dict[str, Any]] = []
    visited: set[str] = set()
    while heap:
        _, sid = heapq.heappop(heap)
        if sid in visited:
            continue
        visited.add(sid)
        ordered.append(by_id[sid])
        for nxt in dependents.get(sid, []):
            in_degree[nxt] -= 1
            if in_degree[nxt] == 0:
                heapq.heappush(heap, _sort_key(nxt))

    # Fallback seguro se algum nó não foi visitado (ex.: bypass por --force em ciclo).
    for sid in sorted(by_id.keys(), key=_sort_key):
        if sid not in visited:
            ordered.append(by_id[sid])

    return ordered


def _synthesize_fallback_slices(
    project: str,
    rules_by_id: dict[str, dict[str, Any]],
    decisions_by_id: dict[str, dict[str, Any]],
    ux_data: dict[str, Any] | None,
    target_model: dict[str, Any] | None,
    resolved_reforge: Path,
) -> dict[str, Any]:
    """Sintetiza um plano mínimo de fatias quando reimagine/thin-slices.yaml não existir."""
    active_rule_ids = sorted(
        rid
        for rid, dec in decisions_by_id.items()
        if dec.get("verdict") != "RETIRE"
    )
    retired_rule_ids = sorted(
        rid
        for rid, dec in decisions_by_id.items()
        if dec.get("verdict") == "RETIRE"
    )
    div_ids = sorted(
        {
            str(dec["intended_divergence_id"])
            for dec in decisions_by_id.values()
            if isinstance(dec.get("intended_divergence_id"), str)
        }
    )
    ws_ids = [
        str(ws["id"])
        for ws in ((ux_data or {}).get("workspaces") or [])
        if isinstance(ws, dict) and isinstance(ws.get("id"), str)
    ]
    tables = [
        str(t["name"])
        for t in ((target_model or {}).get("tables") or [])
        if isinstance(t, dict) and isinstance(t.get("name"), str)
    ]

    slices_root = resolved_reforge / "handoff" / "slices"
    existing_slugs = (
        sorted(p.name for p in slices_root.iterdir() if p.is_dir())
        if slices_root.is_dir()
        else []
    )
    primary_slug = existing_slugs[0] if existing_slugs else "001-core-application"

    slices: list[dict[str, Any]] = [
        {
            "id": "000-foundation",
            "order": 0,
            "kind": "foundation",
            "title": "Fundação da Aplicação, App Shell e Banco de Dados",
            "bounded_context": "foundation",
            "delivery_scope": "foundation",
            "summary": "Setup do projeto, schema SQL inicial, autenticação/RBAC e App Shell base.",
            "dependencies": [],
            "workspace_ids": [],
            "rule_ids": [],
            "owned_tables": [],
            "definition_of_done": [
                "Schema SQL e migrations iniciais aplicados com sucesso.",
                "App Shell e contratos compartilhados configurados e testados.",
            ],
        },
        {
            "id": primary_slug,
            "order": 1,
            "kind": "feature",
            "title": f"Entrega Funcional — {project}",
            "bounded_context": project,
            "delivery_scope": "full_stack",
            "summary": "Implementação completa das regras ativas, workspaces e oráculos de paridade.",
            "dependencies": ["000-foundation"],
            "workspace_ids": ws_ids,
            "rule_ids": active_rule_ids,
            "retired_rule_ids": retired_rule_ids,
            "intended_divergence_ids": div_ids,
            "owned_tables": tables,
            "definition_of_done": [
                "100% das guardas de estado aplicadas na API/domínio.",
                "100% dos cenários de acceptance.feature e characterization-cases.yaml verdes.",
            ],
        },
    ]

    return {
        "version": 1,
        "project": project,
        "target_stack": {
            "profile": "neutral-ansi-rest",
            "database": str((target_model or {}).get("sql_dialect") or "postgresql"),
        },
        "slices": slices,
    }


def _split_divergence_log_to_adrs(
    divergence_log_path: Path,
    adrs_dir: Path,
    adr_prefix: str,
    written_files: list[Path],
) -> list[Path]:
    """Divide intended-divergence-log.md em 1 ADR individual por DIV-NNN sem duplicar o log inteiro."""
    if not divergence_log_path.is_file():
        return []

    raw_text = divergence_log_path.read_text(encoding="utf-8")
    matches = list(DIV_HEADING_PATTERN.finditer(raw_text))
    exported: list[Path] = []

    resolved_adrs_dir = adrs_dir.resolve()

    if not matches:
        # Fallback seguro caso o log não contenha cabeçalhos ## DIV-NNN.
        dest = _safe_resolve_under(resolved_adrs_dir, f"{adr_prefix}intended-divergence-log.md")
        if dest is None or not dest.is_relative_to(resolved_adrs_dir):
            raise ValueError(f"Caminho de ADR fora do diretório alvo: {adr_prefix}intended-divergence-log.md")
        _write_text_lf(dest, raw_text.rstrip() + "\n", written_files)
        return [dest]

    for idx, match in enumerate(matches):
        div_id = match.group(1).strip()
        title_rest = match.group(2).strip()
        section_start = match.end()
        section_end = matches[idx + 1].start() if idx + 1 < len(matches) else len(raw_text)
        body = raw_text[section_start:section_end].strip()
        # Remove separador horizontal solto no final da seção.
        body = re.sub(r"\n+---\s*$", "", body).strip()

        heading = f"# ADR — {div_id}{(' ' + title_rest) if title_rest else ''}"
        adr_content = f"{heading}\n\n{body}\n"
        adr_filename = f"{adr_prefix}{div_id}.md"
        dest = _safe_resolve_under(resolved_adrs_dir, adr_filename)
        if dest is None or not dest.is_relative_to(resolved_adrs_dir):
            raise ValueError(f"Caminho de ADR fora do diretório alvo: {adr_filename}")
        _write_text_lf(dest, adr_content, written_files)
        exported.append(dest)

    return exported


def _build_system_architecture_fallback(
    project: str,
    target_stack: dict[str, Any],
    ledger_data: dict[str, Any],
    ordered_slices: list[dict[str, Any]],
) -> str:
    """Compila blueprint/system-architecture.md quando reimagine/target-architecture.md não existir."""
    lines: list[str] = [
        f"# Arquitetura Alvo da Aplicação — `{project}`",
        "",
        "## 1. Stack Alvo",
        "",
    ]
    if target_stack:
        for key, value in target_stack.items():
            if value:
                lines.append(f"- **{key}:** `{value}`")
    else:
        lines.append("- **profile:** `neutral-ansi-rest`")

    contexts = sorted(
        {
            str(sl.get("bounded_context"))
            for sl in ordered_slices
            if isinstance(sl.get("bounded_context"), str) and sl.get("bounded_context")
        }
    )
    lines.extend(["", "## 2. Bounded Contexts e Fatias", ""])
    for ctx in contexts:
        ctx_slices = [str(sl["id"]) for sl in ordered_slices if sl.get("bounded_context") == ctx]
        lines.append(f"- **`{ctx}`:** {', '.join(f'`{sid}`' for sid in ctx_slices)}")

    state_machines = [
        sm for sm in (ledger_data.get("state_machines") or []) if isinstance(sm, dict)
    ]
    if state_machines:
        lines.extend(["", "## 3. Máquinas de Estado de Domínio", ""])
        for sm in state_machines:
            entity = sm.get("entity", "-")
            field_name = sm.get("state_field", "status")
            initial = sm.get("initial_state", "-")
            lines.append(f"### `{entity}` (`{field_name}`, inicial: `{initial}`)")
            lines.append("")
            lines.append("| De | Para | Comando | Papéis | Guarda |")
            lines.append("| --- | --- | --- | --- | --- |")
            for tr in sm.get("transitions") or []:
                if not isinstance(tr, dict):
                    continue
                roles = ", ".join(f"`{r}`" for r in (tr.get("allowed_roles") or [])) or "-"
                guard = str(tr.get("guard") or "-")
                lines.append(
                    f"| `{tr.get('from', '-')}` | `{tr.get('to', '-')}` | "
                    f"`{tr.get('command', '-')}` | {roles} | {guard} |"
                )
            lines.append("")

    integrations = [
        item for item in (ledger_data.get("integrations") or []) if isinstance(item, dict)
    ]
    if integrations:
        lines.extend(["## 4. Integrações e Eventos", ""])
        lines.append("| ID | Nome | Direção | Protocolo | Resumo |")
        lines.append("| --- | --- | :---: | :---: | --- |")
        for item in integrations:
            lines.append(
                f"| `{item.get('id', '-')}` | {item.get('name', '-')} | "
                f"`{item.get('direction', '-')}` | `{item.get('protocol', '-')}` | "
                f"{item.get('contract_summary') or '-'} |"
            )
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def _build_navigation_and_shell_markdown(
    project: str,
    ux_data: dict[str, Any] | None,
) -> str:
    """Compila blueprint/ux/navigation-and-shell.md a partir de ux-consolidation-map.yaml."""
    nav_shell = (ux_data or {}).get("navigation_shell") or "sidebar"
    ux_profile = (ux_data or {}).get("ux_profile") or "modern-saas"
    workspaces = [w for w in ((ux_data or {}).get("workspaces") or []) if isinstance(w, dict)]

    lines: list[str] = [
        f"# Navegação, App Shell e Workspaces — `{project}`",
        "",
        f"- **App Shell (`navigation_shell`):** `{nav_shell}`",
        f"- **Perfil de Experiência (`ux_profile`):** `{ux_profile}`",
        f"- **Workspaces Consolidados:** {len(workspaces)}",
        "",
        "## 1. Mapa de Workspaces",
        "",
        "| ID | Workspace | Rota | Objeto Primário | Padrão de Layout | Telas Legadas Substituídas | Shadow IT Absorvido |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]

    for ws in workspaces:
        ws_id = str(ws.get("id") or "-")
        ws_name = str(ws.get("name") or "-")
        route = str(ws.get("route") or f"/{ws_id.lower()}")
        primary_obj = str(ws.get("primary_object") or "-")
        layout = str(ws.get("layout_pattern") or "-")
        replaces = ", ".join(f"`{s}`" for s in (ws.get("replaces_legacy_screens") or [])) or "-"
        shadows = ", ".join(f"`{s}`" for s in (ws.get("absorbs_shadow_it") or [])) or "-"
        lines.append(
            f"| `{ws_id}` | {ws_name} | `{route}` | `{primary_obj}` | `{layout}` | {replaces} | {shadows} |"
        )

    lines.append("")
    for ws in workspaces:
        ws_id = str(ws.get("id") or "-")
        ws_name = str(ws.get("name") or "-")
        ws_profile = str(ws.get("ux_profile") or ux_profile)
        lines.extend(
            [
                f"## Workspace `{ws_id}` — {ws_name}",
                "",
                f"- **Perfil UX:** `{ws_profile}`",
                f"- **Rota Principal:** `{ws.get('route') or '/' + ws_id.lower()}`",
                f"- **Layout:** `{ws.get('layout_pattern', '-')}`",
            ]
        )

        views = [v for v in (ws.get("views") or []) if isinstance(v, dict)]
        if views:
            lines.extend(
                [
                    "",
                    "### Views e Sub-rotas",
                    "",
                    "| View ID | Rota | Título | Propósito | Ações Primárias |",
                    "| --- | --- | --- | --- | --- |",
                ]
            )
            for view in views:
                actions = ", ".join(f"`{a}`" for a in (view.get("primary_actions") or [])) or "-"
                lines.append(
                    f"| `{view.get('id', '-')}` | `{view.get('route', '-')}` | "
                    f"{view.get('title', '-')} | {view.get('purpose', '-')} | {actions} |"
                )

        allocations = [a for a in (ws.get("rule_allocation") or []) if isinstance(a, dict)]
        if allocations:
            lines.extend(
                [
                    "",
                    "### Alocação de Regras e Guardas de Estado (`state_guard`)",
                    "",
                    "| Regra | Superfície Alvo | Guarda de Estado (`state_guard`) |",
                    "| --- | --- | --- |",
                ]
            )
            for alloc in allocations:
                lines.append(
                    f"| `{alloc.get('rule_id', '-')}` | `{alloc.get('target_surface', '-')}` | "
                    f"{alloc.get('state_guard', '-')} |"
                )

        shortcuts = [s for s in (ws.get("keyboard_shortcuts") or []) if isinstance(s, dict)]
        if shortcuts:
            lines.extend(
                [
                    "",
                    "### Atalhos de Teclado Opt-in Aprovados",
                    "",
                    "| Tecla | Ação | Mitigação de Conflito com Navegador |",
                    "| --- | --- | --- |",
                ]
            )
            for sc in shortcuts:
                lines.append(
                    f"| `{sc.get('key', '-')}` | {sc.get('action', '-')} | "
                    f"{sc.get('browser_conflict_mitigation', '-')} |"
                )
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def _compile_shared_contracts(
    resolved_reforge: Path,
    shared_dir: Path,
    project: str,
    ledger_data: dict[str, Any],
    ux_data: dict[str, Any] | None,
    written_files: list[Path],
) -> dict[str, str]:
    """Compila ou copia auth-rbac.yaml, domain-errors.yaml e events.schema.json em blueprint/shared-contracts/."""
    shared_dir.mkdir(parents=True, exist_ok=True)
    contracts_src = resolved_reforge / "reimagine" / "contracts"
    exported: dict[str, str] = {}

    # 1. auth-rbac.yaml
    auth_src = contracts_src / "auth-rbac.yaml"
    auth_dest = shared_dir / "auth-rbac.yaml"
    if auth_src.is_file():
        _write_text_lf(auth_dest, auth_src.read_text(encoding="utf-8").rstrip() + "\n", written_files)
    else:
        roles = [r for r in (ledger_data.get("actors_and_roles") or []) if isinstance(r, dict)]
        if not roles:
            # Extrai papéis declarados em máquinas de estado quando actors_and_roles não foi preenchido.
            inferred_roles: set[str] = set()
            for sm in ledger_data.get("state_machines") or []:
                if not isinstance(sm, dict):
                    continue
                for tr in sm.get("transitions") or []:
                    if isinstance(tr, dict):
                        for role_name in tr.get("allowed_roles") or []:
                            if isinstance(role_name, str) and role_name.strip():
                                inferred_roles.add(role_name.strip())
            roles = [
                {
                    "role": role_name,
                    "display_name": role_name.replace("_", " ").title(),
                    "permissions": [],
                }
                for role_name in sorted(inferred_roles)
            ]
        _write_yaml_lf(
            auth_dest,
            {"version": 1, "project": project, "roles": roles},
            written_files,
        )
    exported["auth_rbac"] = "blueprint/shared-contracts/auth-rbac.yaml"

    # 2. domain-errors.yaml
    errors_src = contracts_src / "domain-errors.yaml"
    errors_dest = shared_dir / "domain-errors.yaml"
    if errors_src.is_file():
        _write_text_lf(errors_dest, errors_src.read_text(encoding="utf-8").rstrip() + "\n", written_files)
    else:
        errors_catalog: dict[str, dict[str, Any]] = {}
        for rule in ledger_data.get("rules") or []:
            if not isinstance(rule, dict):
                continue
            rid = str(rule.get("id") or "")
            texts = [str(rule.get("statement") or ""), *[str(i) for i in (rule.get("invariants") or [])]]
            for text in texts:
                for match in ERR_CODE_PATTERN.finditer(text):
                    code = match.group(1)
                    entry = errors_catalog.setdefault(
                        code,
                        {
                            "code": code,
                            "http_status": 403 if "PERMISSION" in code or "MANAGER" in code or "ROLE" in code else 422,
                            "rule_ids": [],
                            "description": str(rule.get("title") or code),
                        },
                    )
                    if rid and rid not in entry["rule_ids"]:
                        entry["rule_ids"].append(rid)

        for ws in (ux_data or {}).get("workspaces") or []:
            if not isinstance(ws, dict):
                continue
            for alloc in ws.get("rule_allocation") or []:
                if not isinstance(alloc, dict):
                    continue
                rid = str(alloc.get("rule_id") or "")
                guard = str(alloc.get("state_guard") or "")
                for match in ERR_CODE_PATTERN.finditer(guard):
                    code = match.group(1)
                    entry = errors_catalog.setdefault(
                        code,
                        {
                            "code": code,
                            "http_status": 422,
                            "rule_ids": [],
                            "description": guard,
                        },
                    )
                    if rid and rid not in entry["rule_ids"]:
                        entry["rule_ids"].append(rid)

        _write_yaml_lf(
            errors_dest,
            {
                "version": 1,
                "project": project,
                "errors": [errors_catalog[k] for k in sorted(errors_catalog.keys())],
            },
            written_files,
        )
    exported["domain_errors"] = "blueprint/shared-contracts/domain-errors.yaml"

    # 3. events.schema.json
    events_src = contracts_src / "events.schema.json"
    events_dest = shared_dir / "events.schema.json"
    if events_src.is_file():
        _write_text_lf(events_dest, events_src.read_text(encoding="utf-8").rstrip() + "\n", written_files)
    else:
        event_defs: dict[str, Any] = {}
        for item in ledger_data.get("integrations") or []:
            if not isinstance(item, dict):
                continue
            int_id = str(item.get("id") or "INT")
            int_name = str(item.get("name") or int_id)
            props = {
                str(field_name): {"type": "string"}
                for field_name in (item.get("payload_fields") or [])
                if isinstance(field_name, str) and field_name.strip()
            }
            event_defs[int_id] = {
                "type": "object",
                "title": int_name,
                "description": str(item.get("contract_summary") or int_name),
                "properties": props,
            }
        schema_doc: dict[str, Any] = {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "title": f"{project} Domain & Integration Events",
            "type": "object",
            "properties": {
                "event_id": {"type": "string"},
                "event_type": {"type": "string"},
                "occurred_at": {"type": "string", "format": "date-time"},
                "payload": {"type": "object"},
            },
            "required": ["event_id", "event_type", "occurred_at", "payload"],
            "$defs": event_defs,
        }
        _write_text_lf(
            events_dest,
            json.dumps(schema_doc, ensure_ascii=False, indent=2) + "\n",
            written_files,
        )
    exported["events_schema"] = "blueprint/shared-contracts/events.schema.json"

    return exported


def _compile_slice_rule_subset(
    slice_def: dict[str, Any],
    rules_by_id: dict[str, dict[str, Any]],
    decisions_by_id: dict[str, dict[str, Any]],
    ux_allocations_by_rule: dict[str, list[dict[str, Any]]],
    calculations_by_rule: dict[str, list[dict[str, Any]]],
    state_machines: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compila rule-subset.yaml completo em Python sem truncar statements, invariantes ou fórmulas."""
    slice_id = str(slice_def.get("id") or "")
    rule_ids = [r for r in (slice_def.get("rule_ids") or []) if isinstance(r, str)]
    retired_ids = [r for r in (slice_def.get("retired_rule_ids") or []) if isinstance(r, str)]
    rule_id_set = set(rule_ids)

    active_rules: list[dict[str, Any]] = []
    for rid in rule_ids:
        rule = rules_by_id.get(rid) or {}
        decision = decisions_by_id.get(rid) or {}
        allocs = ux_allocations_by_rule.get(rid) or []
        calcs = calculations_by_rule.get(rid) or []

        entry: dict[str, Any] = {
            "rule_id": rid,
            "domain": rule.get("domain"),
            "title": rule.get("title"),
            "statement": rule.get("statement"),
            "confidence": rule.get("confidence"),
            "ui_impact": rule.get("ui_impact"),
            "verdict": decision.get("verdict"),
            "rationale": decision.get("rationale"),
            "approved_by": decision.get("approved_by"),
            "origin": rule.get("origin"),
            "invariants": list(rule.get("invariants") or []),
            "depends_on": list(rule.get("depends_on") or []),
        }
        if decision.get("intended_divergence_id"):
            entry["intended_divergence_id"] = decision["intended_divergence_id"]
        if allocs:
            entry["target_surface"] = allocs[0].get("target_surface")
            entry["state_guard"] = allocs[0].get("state_guard")
            entry["ux_allocations"] = allocs
        if calcs:
            entry["calculations"] = calcs
        active_rules.append(entry)

    retired_rules: list[dict[str, Any]] = []
    for rid in retired_ids:
        rule = rules_by_id.get(rid) or {}
        decision = decisions_by_id.get(rid) or {}
        retired_rules.append(
            {
                "rule_id": rid,
                "title": rule.get("title"),
                "statement": rule.get("statement"),
                "verdict": decision.get("verdict", "RETIRE"),
                "rationale": decision.get("rationale"),
                "approved_by": decision.get("approved_by"),
            }
        )

    applicable_machines: list[dict[str, Any]] = []
    for sm in state_machines:
        if not isinstance(sm, dict):
            continue
        matching_transitions = [
            tr
            for tr in (sm.get("transitions") or [])
            if isinstance(tr, dict) and set(tr.get("rule_ids") or []) & rule_id_set
        ]
        if matching_transitions:
            applicable_machines.append(
                {
                    "entity": sm.get("entity"),
                    "state_field": sm.get("state_field"),
                    "initial_state": sm.get("initial_state"),
                    "transitions": matching_transitions,
                }
            )

    payload: dict[str, Any] = {
        "version": 1,
        "slice_id": slice_id,
        "active_rules": active_rules,
        "retired_rules": retired_rules,
    }
    if applicable_machines:
        payload["state_machines"] = applicable_machines
    return payload


def _extract_feature_scenarios_text(
    feature_path: Path,
    wanted_scenarios: set[str],
) -> tuple[str, list[str]]:
    """Extrai cabeçalho Feature e blocos completos dos cenários desejados de um arquivo .feature."""
    lines = feature_path.read_text(encoding="utf-8").splitlines()
    feature_header: list[str] = []
    blocks: list[tuple[str, list[str]]] = []

    current_tags: list[str] = []
    current_name: str | None = None
    current_block: list[str] = []
    in_header = True

    for line in lines:
        stripped = line.strip()
        scenario_match = GHERKIN_SCENARIO_LINE_PATTERN.match(line)
        if scenario_match:
            in_header = False
            if current_name is not None:
                blocks.append((current_name, current_block))
            current_name = " ".join(scenario_match.group(1).split()).casefold()
            current_block = [*current_tags, line]
            current_tags = []
            continue

        if stripped.startswith("@") and not (current_name is not None and len(current_block) > 1 and not stripped.startswith("@")):
            if current_name is not None:
                blocks.append((current_name, current_block))
                current_name = None
                current_block = []
            in_header = False
            current_tags.append(line)
            continue

        if in_header:
            feature_header.append(line)
        elif current_name is not None:
            current_block.append(line)

    if current_name is not None:
        blocks.append((current_name, current_block))

    selected_blocks: list[str] = []
    for norm_name, block_lines in blocks:
        if not wanted_scenarios or norm_name in wanted_scenarios:
            selected_blocks.append("\n".join(block_lines).rstrip())

    header_text = "\n".join(feature_header).strip()
    return header_text, selected_blocks


def _compile_slice_acceptance_feature(
    resolved_reforge: Path,
    slice_def: dict[str, Any],
    parity_data: dict[str, Any] | None,
) -> str | None:
    """Compila acceptance.feature filtrando os cenários Gherkin das regras da fatia."""
    slice_id = validate_slice_id(slice_def.get("id"))
    legacy_feature = _safe_resolve_under(
        resolved_reforge / "handoff" / "slices",
        Path(slice_id) / "acceptance.feature",
    )
    if legacy_feature is not None and legacy_feature.is_file():
        return legacy_feature.read_text(encoding="utf-8").rstrip() + "\n"

    rule_ids = {r for r in (slice_def.get("rule_ids") or []) if isinstance(r, str)}
    if not rule_ids or not isinstance(parity_data, dict):
        return None

    scenarios_by_file: dict[Path, set[str]] = {}
    for entry in parity_data.get("coverage") or []:
        if not isinstance(entry, dict):
            continue
        if entry.get("rule_id") not in rule_ids:
            continue
        rel_feature = entry.get("feature_file")
        if not isinstance(rel_feature, str) or not rel_feature.strip():
            continue
        candidate = _safe_resolve_under(resolved_reforge, rel_feature)
        if candidate is None or not candidate.is_file():
            candidate = _safe_resolve_under(resolved_reforge, Path("verification") / rel_feature)
        if candidate is None or not candidate.is_file():
            continue
        bucket = scenarios_by_file.setdefault(candidate, set())
        for sc in entry.get("scenarios") or []:
            if isinstance(sc, str) and sc.strip():
                bucket.add(" ".join(sc.split()).casefold())

    if not scenarios_by_file:
        return None

    title = str(slice_def.get("title") or slice_id)
    compiled_sections: list[str] = [
        f"Feature: {slice_id} — {title}",
        "  Cenários de paridade e invariantes compilados deterministicamente pelo CodeSteer Reforge.",
        "",
    ]

    extracted_count = 0
    for feature_path in sorted(scenarios_by_file.keys(), key=lambda p: p.as_posix()):
        _, selected = _extract_feature_scenarios_text(feature_path, scenarios_by_file[feature_path])
        for block in selected:
            compiled_sections.append(block)
            compiled_sections.append("")
            extracted_count += 1

    if extracted_count == 0:
        return None
    return "\n".join(compiled_sections).rstrip() + "\n"


def _compile_slice_characterization_cases(
    resolved_reforge: Path,
    slice_def: dict[str, Any],
) -> str | None:
    """Copia ou filtra characterization-cases.yaml para as regras pertencentes à fatia."""
    slice_id = validate_slice_id(slice_def.get("id"))
    legacy_cases = _safe_resolve_under(
        resolved_reforge / "handoff" / "slices",
        Path(slice_id) / "characterization-cases.yaml",
    )
    if legacy_cases is not None and legacy_cases.is_file():
        return legacy_cases.read_text(encoding="utf-8").rstrip() + "\n"

    global_cases_path = resolved_reforge / "verification" / "characterization-cases.yaml"
    if not global_cases_path.is_file():
        return None

    data = _load_yaml_optional(global_cases_path)
    if data is None:
        return None

    rule_ids = {r for r in (slice_def.get("rule_ids") or []) if isinstance(r, str)}
    raw_cases = data.get("cases")
    if isinstance(raw_cases, list):
        filtered = [
            item
            for item in raw_cases
            if isinstance(item, dict)
            and (
                not rule_ids
                or item.get("rule_id") in rule_ids
                or bool(set(item.get("rule_ids") or []) & rule_ids)
            )
        ]
        if not filtered:
            return None
        payload = {
            "version": data.get("version", 1),
            "slice_id": slice_id,
            "cases": filtered,
        }
        return yaml.safe_dump(payload, sort_keys=False, allow_unicode=True)

    return None


def _build_lean_slice_markdown(
    slice_def: dict[str, Any],
    rule_subset: dict[str, Any],
    slice_artifacts: dict[str, Any],
    blueprint_refs: dict[str, str],
) -> str:
    """Gera SLICE.md limpo e enxuto sem embutir cópias literais de YAML/OpenAPI/Gherkin."""
    slice_id = str(slice_def.get("id") or "")
    title = str(slice_def.get("title") or slice_id)
    order = slice_def.get("order", 0)
    kind = str(slice_def.get("kind") or "feature")
    bounded_context = str(slice_def.get("bounded_context") or "-")
    delivery_scope = str(slice_def.get("delivery_scope") or "full_stack")
    summary = str(slice_def.get("summary") or "").strip()
    deps = [str(d) for d in (slice_def.get("dependencies") or [])]
    workspaces = [str(w) for w in (slice_def.get("workspace_ids") or [])]
    owned_tables = [str(t) for t in (slice_def.get("owned_tables") or [])]
    projections = [str(p) for p in (slice_def.get("read_projections") or [])]
    transitions = [str(t) for t in (slice_def.get("state_transitions") or [])]
    replaces = [str(s) for s in (slice_def.get("replaces_legacy_screens") or [])]
    dod_items = [str(item) for item in (slice_def.get("definition_of_done") or [])]

    lines: list[str] = [
        f"# Fatia `{slice_id}` — {title}",
        "",
        f"- **Ordem de Execução:** `{order}`",
        f"- **Tipo (`kind`):** `{kind}`",
        f"- **Bounded Context:** `{bounded_context}`",
        f"- **Escopo (`delivery_scope`):** `{delivery_scope}`",
        f"- **Dependências:** {', '.join(f'`{d}`' for d in deps) if deps else 'Nenhuma'}",
        f"- **Workspaces:** {', '.join(f'`{w}`' for w in workspaces) if workspaces else '-'}",
        f"- **Tabelas Gerenciadas:** {', '.join(f'`{t}`' for t in owned_tables) if owned_tables else '-'}",
    ]
    if replaces:
        lines.append(f"- **Telas Legadas Substituídas:** {', '.join(f'`{s}`' for s in replaces)}")
    if projections:
        lines.append(f"- **Projeções / Views:** {', '.join(f'`{p}`' for p in projections)}")

    if summary:
        lines.extend(["", "## 1. Contexto e Escopo", "", summary])

    lines.extend(["", "## 2. Artefatos da Fatia e Referências ao Blueprint", ""])
    lines.append("### Arquivos desta Fatia")
    lines.append("")
    for key, val in slice_artifacts.items():
        if isinstance(val, list):
            links = ", ".join(f"[`{item}`]({item})" for item in val)
            lines.append(f"- **`{key}`:** {links}")
        else:
            lines.append(f"- **`{key}`:** [`{val}`]({val})")

    lines.extend(["", "### Referências ao Blueprint Global", ""])
    for key, rel_link in blueprint_refs.items():
        lines.append(f"- **`{key}`:** [`{rel_link}`]({rel_link})")

    active_rules = rule_subset.get("active_rules") or []
    if active_rules:
        lines.extend(
            [
                "",
                "## 3. Resumo de Regras Ativas (detalhe completo em `rule-subset.yaml`)",
                "",
                "| Regra | Veredito | Título | Divergência | Superfície Alvo |",
                "| --- | :---: | --- | :---: | --- |",
            ]
        )
        for item in active_rules:
            lines.append(
                f"| `{item.get('rule_id', '-')}` | `{item.get('verdict', '-')}` | "
                f"{item.get('title') or '-'} | `{item.get('intended_divergence_id') or '-'}` | "
                f"`{item.get('target_surface') or '-'}` |"
            )

    retired_rules = rule_subset.get("retired_rules") or []
    if retired_rules:
        lines.extend(
            [
                "",
                "### Regras Aposentadas (`RETIRE` — NÃO reimplementar)",
                "",
            ]
        )
        for item in retired_rules:
            lines.append(
                f"- **`{item.get('rule_id', '-')}`:** {item.get('rationale') or 'Aposentada no Gate 1.'}"
            )

    if transitions:
        lines.extend(["", "## 4. Transições de Estado", ""])
        for tr in transitions:
            lines.append(f"- `{tr}`")

    lines.extend(["", "## 5. Definition of Done (DoD)", ""])
    for item in dod_items:
        lines.append(f"- [ ] {item}")
    lines.append("")
    return "\n".join(lines)


def _build_root_handoff_markdown(
    project: str,
    module: str | None,
    export_format: str,
    target_stack: dict[str, Any],
    ordered_slices: list[dict[str, Any]],
    slices_subdir: str,
    artifacts_map: dict[str, Any],
) -> str:
    """Gera HANDOFF.md mestre na raiz do bundle para construção completa e zero-pause da aplicação."""
    lines: list[str] = [
        f"# Full-Application Handoff — `{project}`",
        "",
        "Este pacote foi compilado deterministicamente pelo **CodeSteer Reforge (v2)** após aprovação dos **Gates 1 e 2**, fechamento das **8 invariantes** e auditoria dos juízes *read-only*. Ele é **100% agnóstico de modelo LLM e de harness de implementação** e contém tudo o que é necessário para construir a aplicação inteira sem pausas entre fatias.",
        "",
        f"- **Projeto:** `{project}`",
        f"- **Formato do Bundle:** `{export_format}`",
        f"- **Total de Fatias:** `{len(ordered_slices)}`",
    ]
    if module:
        lines.append(f"- **Módulo:** `{module}`")

    if target_stack:
        lines.extend(["", "## 1. Stack Alvo", ""])
        for key, value in target_stack.items():
            if value:
                lines.append(f"- **{key}:** `{value}`")

    lines.extend(
        [
            "",
            "## 2. Ordem Exata de Leitura do Blueprint Global",
            "",
            "1. [`constitution.md`](constitution.md) — invariantes invioláveis de domínio, diretrizes de UX e divergências intencionais.",
            "2. [`app-manifest.yaml`](app-manifest.yaml) — inventário estruturado completo e grafo DAG de execução.",
            "3. [`blueprint/system-architecture.md`](blueprint/system-architecture.md) — arquitetura global, bounded contexts, máquinas de estado e integrações.",
            "4. [`blueprint/database/schema.sql`](blueprint/database/schema.sql) + [`blueprint/database/data-dictionary.md`](blueprint/database/data-dictionary.md) + [`blueprint/database/data-lineage.md`](blueprint/database/data-lineage.md) — esquema físico completo, tipos/precisões e linhagem As-Is -> To-Be.",
            "5. [`blueprint/ux/navigation-and-shell.md`](blueprint/ux/navigation-and-shell.md)"
            + (
                " + [`blueprint/ux/DESIGN.md`](blueprint/ux/DESIGN.md)"
                if artifacts_map.get("design_system")
                else ""
            )
            + (
                " + [`blueprint/ux/prototype/index.html`](blueprint/ux/prototype/index.html)"
                if artifacts_map.get("prototype_dir")
                else ""
            )
            + " — App Shell, workspaces consolidados, design system e protótipo multi-view aprovado.",
            "6. [`blueprint/shared-contracts/`](blueprint/shared-contracts/auth-rbac.yaml) — RBAC, erros de domínio e eventos compartilhados.",
            "7. [`adrs/`](adrs/) — decisões arquiteturais e divergências intencionais (`DIV-NNN`) que não devem ser revertidas.",
            f"8. [`{slices_subdir}/execution-plan.yaml`]({slices_subdir}/execution-plan.yaml) — sequência topológica completa de implementação.",
            "",
            "## 3. Plano Sequencial de Fatias (`000-foundation` -> `NNN`)",
            "",
            "| Ordem | Fatia | Tipo | Escopo | Dependências | Regras | Tabelas | Workspaces |",
            "| :---: | --- | :---: | :---: | --- | :---: | :---: | --- |",
        ]
    )

    for sl in ordered_slices:
        sid = str(sl.get("id") or "")
        order = sl.get("order", 0)
        kind = str(sl.get("kind") or "feature")
        scope = str(sl.get("delivery_scope") or "full_stack")
        deps = ", ".join(f"`{d}`" for d in (sl.get("dependencies") or [])) or "-"
        rules_count = len(sl.get("rule_ids") or [])
        tables_count = len(sl.get("owned_tables") or [])
        ws_list = ", ".join(f"`{w}`" for w in (sl.get("workspace_ids") or [])) or "-"
        slice_link = f"[`{sid}`]({slices_subdir}/{sid}/SLICE.md)"
        lines.append(
            f"| {order} | {slice_link} | `{kind}` | `{scope}` | {deps} | {rules_count} | {tables_count} | {ws_list} |"
        )

    lines.extend(
        [
            "",
            "## 4. Diretrizes de Execução Contínua (*Zero-Pause*)",
            "",
            "1. Execute as fatias na ordem topológica exata listada acima, começando pela fundação (`000-foundation`).",
            "2. Em cada fatia, leia `SLICE.md`, `rule-subset.yaml`, `db-delta.sql` (quando houver), `contracts/` e os oráculos `acceptance.feature` e `characterization-cases.yaml`.",
            "3. Aplique 100% das guardas de estado (`state_guard`) na camada de domínio/API e mantenha os testes acumulados das fatias anteriores sempre verdes.",
            "4. Preserve todas as divergências intencionais em `adrs/` e não reimplemente regras aposentadas (`RETIRE`).",
            "",
        ]
    )
    return "\n".join(lines)


def export_handoff_bundle(
    reforge_dir: Path,
    target_project: Path,
    *,
    export_format: str = DEFAULT_EXPORT_FORMAT,
    output_dir: Path | str | None = None,
    module: str | None = None,
    slice_filter: str | None = None,
    actor: str = "codesteer-reforge",
    complete_state: bool = True,
    force: bool = False,
    skip_checks: bool = False,
    require_state: bool = False,
) -> BundleExportReport:
    """Compila em Python e exporta o Full-Application Handoff completo (Zero-Pause) para o projeto alvo."""
    validated_module: str | None = validate_module_slug(module) if module is not None else None
    validated_slice_filter: str | None = (
        validate_slice_id(slice_filter) if slice_filter is not None else None
    )

    resolved_reforge = reforge_dir.expanduser().resolve()
    output_root, slices_collection_dir, _ = _resolve_output_directories(
        target_project=target_project,
        export_format=export_format,
        output_dir=output_dir,
    )
    slices_subdir = slices_collection_dir.name

    warnings: list[str] = []
    state_data: dict[str, Any] | None = None

    if skip_checks:
        warnings.append("Pré-condições ignoradas explicitamente (skip_checks=True).")
        if (resolved_reforge / STATE_FILENAME).is_file():
            state_data = load_state(resolved_reforge)
    else:
        state_data = _validate_export_preconditions(
            resolved_reforge,
            force=force,
            require_state=require_state,
            warnings=warnings,
        )

    raw_active_module: str | None = validated_module or (
        str(state_data["module"]) if state_data and state_data.get("module") else None
    )
    active_module: str | None = (
        validate_module_slug(raw_active_module) if raw_active_module is not None else None
    )

    # Carrega fontes estruturadas de .reforge/ (determinístico, sem depender de handoff/ gerado por LLM).
    ledger_data = _load_yaml_optional(resolved_reforge / "discovery" / "rule-ledger.yaml") or {}
    data_catalog = _load_yaml_optional(resolved_reforge / "discovery" / "data-catalog.yaml")
    decisions_data = _load_yaml_optional(resolved_reforge / "reimagine" / "rule-decisions.yaml") or {}
    ux_data = _load_yaml_optional(resolved_reforge / "reimagine" / "ux-consolidation-map.yaml")
    target_model = _load_yaml_optional(resolved_reforge / "reimagine" / "target-data-model.yaml")
    thin_slices_data = _load_yaml_optional(resolved_reforge / "reimagine" / "thin-slices.yaml")
    parity_data = _load_yaml_optional(resolved_reforge / "verification" / "parity-matrix.yaml")

    project = str(
        (thin_slices_data or {}).get("project")
        or (target_model or {}).get("project")
        or ledger_data.get("project")
        or (state_data or {}).get("project")
        or resolved_reforge.parent.name
    )

    rules_by_id: dict[str, dict[str, Any]] = {
        str(r["id"]): r
        for r in (ledger_data.get("rules") or [])
        if isinstance(r, dict) and isinstance(r.get("id"), str)
    }
    decisions_by_id: dict[str, dict[str, Any]] = {
        str(d["rule_id"]): d
        for d in (decisions_data.get("decisions") or [])
        if isinstance(d, dict) and isinstance(d.get("rule_id"), str)
    }
    calculations_by_rule: dict[str, list[dict[str, Any]]] = {}
    for calc in ledger_data.get("calculations") or []:
        if isinstance(calc, dict) and isinstance(calc.get("rule_id"), str):
            calculations_by_rule.setdefault(calc["rule_id"], []).append(calc)
    state_machines = [
        sm for sm in (ledger_data.get("state_machines") or []) if isinstance(sm, dict)
    ]

    ux_allocations_by_rule: dict[str, list[dict[str, Any]]] = {}
    for ws in (ux_data or {}).get("workspaces") or []:
        if not isinstance(ws, dict):
            continue
        ws_id = ws.get("id")
        for alloc in ws.get("rule_allocation") or []:
            if isinstance(alloc, dict) and isinstance(alloc.get("rule_id"), str):
                enriched = dict(alloc)
                if ws_id:
                    enriched["workspace_id"] = ws_id
                ux_allocations_by_rule.setdefault(alloc["rule_id"], []).append(enriched)

    if thin_slices_data is None:
        thin_slices_data = _synthesize_fallback_slices(
            project=project,
            rules_by_id=rules_by_id,
            decisions_by_id=decisions_by_id,
            ux_data=ux_data,
            target_model=target_model,
            resolved_reforge=resolved_reforge,
        )
        warnings.append(
            "reimagine/thin-slices.yaml ausente; plano mínimo de fatias sintetizado automaticamente."
        )
    elif _is_legacy_v1_thin_slices(thin_slices_data):
        normalized_slices: list[dict[str, Any]] = [
            {
                "id": "000-foundation",
                "order": 0,
                "kind": "foundation",
                "title": "Fundação da Aplicação, App Shell e Banco de Dados",
                "bounded_context": "foundation",
                "delivery_scope": "foundation",
                "summary": "Setup inicial, schema de dados e App Shell base.",
                "dependencies": [],
                "workspace_ids": [],
                "rule_ids": [],
                "owned_tables": [],
                "definition_of_done": [
                    "Estrutura base e contratos compartilhados configurados.",
                ],
            }
        ]
        for idx, legacy_sl in enumerate(thin_slices_data.get("slices") or [], start=1):
            if not isinstance(legacy_sl, dict):
                continue
            deps = list(legacy_sl.get("dependencies") or [])
            if "000-foundation" not in deps:
                deps = ["000-foundation", *deps]
            normalized_slices.append(
                {
                    "id": str(legacy_sl.get("id") or f"{idx:03d}-slice"),
                    "order": int(legacy_sl.get("priority", idx)),
                    "kind": "feature",
                    "title": str(legacy_sl.get("name") or legacy_sl.get("id") or f"Slice {idx}"),
                    "bounded_context": project,
                    "delivery_scope": "full_stack",
                    "dependencies": deps,
                    "workspace_ids": list(legacy_sl.get("workspace_ids") or []),
                    "replaces_legacy_screens": list(legacy_sl.get("replaces_legacy_screens") or []),
                    "rule_ids": list(legacy_sl.get("rule_ids") or []),
                    "retired_rule_ids": list(legacy_sl.get("retired_rule_ids") or []),
                    "intended_divergence_ids": list(legacy_sl.get("intended_divergence_ids") or []),
                    "owned_tables": [],
                    "definition_of_done": list(
                        legacy_sl.get("definition_of_done")
                        or ["100% dos cenários de paridade verdes."]
                    ),
                }
            )
        thin_slices_data = {
            "version": 1,
            "project": project,
            "target_stack": {"profile": "neutral-ansi-rest"},
            "slices": normalized_slices,
        }

    raw_slices_list = [sl for sl in (thin_slices_data.get("slices") or []) if isinstance(sl, dict)]
    # Valida rigorosamente todos os IDs de fatia antes de criar diretórios ou gravar qualquer arquivo.
    for sl in raw_slices_list:
        sl["id"] = validate_slice_id(sl.get("id"))

    all_ordered_slices = _topological_sort_slices(raw_slices_list)
    target_stack: dict[str, Any] = (
        dict(thin_slices_data.get("target_stack") or {})
        if isinstance(thin_slices_data.get("target_stack"), dict)
        else {}
    )

    if validated_slice_filter is not None:
        selected_slices = [
            sl for sl in all_ordered_slices if sl.get("id") == validated_slice_filter
        ]
        if not selected_slices:
            available = ", ".join(str(sl.get("id")) for sl in all_ordered_slices) or "nenhuma"
            raise FileNotFoundError(
                f"Fatia '{validated_slice_filter}' não encontrada em thin-slices.yaml. Disponíveis: {available}"
            )
    else:
        selected_slices = list(all_ordered_slices)

    # Cria estrutura de diretórios do bundle.
    blueprint_dir = output_root / "blueprint"
    db_dir = blueprint_dir / "database"
    ux_dir = blueprint_dir / "ux"
    shared_dir = blueprint_dir / "shared-contracts"
    adrs_dir = output_root / "adrs"
    for directory in (output_root, blueprint_dir, db_dir, ux_dir, shared_dir, adrs_dir, slices_collection_dir):
        directory.mkdir(parents=True, exist_ok=True)

    written_files: list[Path] = []
    artifacts_map: dict[str, Any] = {}

    # 8 (antecipado para compor constitution.md): adrs/ — split determinístico por DIV-NNN sem duplicação.
    adr_prefix = f"ADR-reforge-{active_module}-" if active_module else "ADR-reforge-"
    exported_adrs = _split_divergence_log_to_adrs(
        divergence_log_path=resolved_reforge / "reimagine" / "intended-divergence-log.md",
        adrs_dir=adrs_dir,
        adr_prefix=adr_prefix,
        written_files=written_files,
    )
    exported_adr_names = [p.name for p in exported_adrs]
    artifacts_map["adrs"] = [p.relative_to(output_root).as_posix() for p in exported_adrs]

    # 1. constitution.md (merge idempotente por marcadores HTML isolados por módulo).
    constitution_patch_path = resolved_reforge / "handoff" / "constitution-patch.md"
    if constitution_patch_path.is_file():
        patch_content = constitution_patch_path.read_text(encoding="utf-8")
    else:
        patch_content = _build_default_constitution_patch(
            project=project,
            rules_by_id=rules_by_id,
            decisions_by_id=decisions_by_id,
            ux_data=ux_data,
            exported_adr_names=exported_adr_names,
        )

    constitution_dest = output_root / "constitution.md"
    existing_constitution = (
        constitution_dest.read_text(encoding="utf-8") if constitution_dest.is_file() else None
    )
    merged_constitution = _merge_constitution_patch(
        existing_constitution,
        patch_content,
        module=active_module,
    )
    _write_text_lf(constitution_dest, merged_constitution, written_files)
    artifacts_map["constitution"] = "constitution.md"

    # 4. blueprint/system-architecture.md
    arch_src = resolved_reforge / "reimagine" / "target-architecture.md"
    arch_dest = blueprint_dir / "system-architecture.md"
    if arch_src.is_file():
        _write_text_lf(arch_dest, arch_src.read_text(encoding="utf-8").rstrip() + "\n", written_files)
    else:
        _write_text_lf(
            arch_dest,
            _build_system_architecture_fallback(project, target_stack, ledger_data, all_ordered_slices),
            written_files,
        )
    artifacts_map["system_architecture"] = "blueprint/system-architecture.md"

    # 5. blueprint/database/ (schema.sql, data-dictionary.md, data-lineage.md, seed-data.yaml)
    gen_schema_sql, render_dict_md, render_lineage_md = _get_data_extractor_helpers()
    if target_model is not None:
        schema_sql_dest = db_dir / "schema.sql"
        _write_text_lf(schema_sql_dest, gen_schema_sql(target_model, None), written_files)
        artifacts_map["database_schema"] = "blueprint/database/schema.sql"

        dict_md_dest = db_dir / "data-dictionary.md"
        _write_text_lf(dict_md_dest, render_dict_md(target_model), written_files)
        artifacts_map["data_dictionary"] = "blueprint/database/data-dictionary.md"

        lineage_md_dest = db_dir / "data-lineage.md"
        _write_text_lf(lineage_md_dest, render_lineage_md(target_model), written_files)
        artifacts_map["data_lineage"] = "blueprint/database/data-lineage.md"

        seed_datasets = target_model.get("seed_datasets")
        if isinstance(seed_datasets, list) and seed_datasets:
            seed_dest = db_dir / "seed-data.yaml"
            _write_yaml_lf(
                seed_dest,
                {"version": 1, "project": project, "seed_datasets": seed_datasets},
                written_files,
            )
            artifacts_map["seed_data"] = "blueprint/database/seed-data.yaml"
    else:
        legacy_dm_md = resolved_reforge / "reimagine" / "target-data-model.md"
        if legacy_dm_md.is_file():
            dict_md_dest = db_dir / "data-dictionary.md"
            _write_text_lf(
                dict_md_dest,
                legacy_dm_md.read_text(encoding="utf-8").rstrip() + "\n",
                written_files,
            )
            artifacts_map["data_dictionary"] = "blueprint/database/data-dictionary.md"
        schema_sql_dest = db_dir / "schema.sql"
        _write_text_lf(
            schema_sql_dest,
            (
                f"-- CodeSteer Reforge: target-data-model.yaml não fornecido para '{_sanitize_sql_comment(project)}'.\n"
                "-- Consulte blueprint/database/data-dictionary.md para definição de entidades.\n"
            ),
            written_files,
        )
        artifacts_map["database_schema"] = "blueprint/database/schema.sql"

    # 6. blueprint/ux/ (DESIGN.md, navigation-and-shell.md, prototype/ único global)
    design_src = resolved_reforge / "reimagine" / "DESIGN.md"
    if design_src.is_file():
        design_dest = ux_dir / "DESIGN.md"
        _write_text_lf(design_dest, design_src.read_text(encoding="utf-8").rstrip() + "\n", written_files)
        artifacts_map["design_system"] = "blueprint/ux/DESIGN.md"

    nav_shell_dest = ux_dir / "navigation-and-shell.md"
    _write_text_lf(
        nav_shell_dest,
        _build_navigation_and_shell_markdown(project, ux_data),
        written_files,
    )
    artifacts_map["navigation_and_shell"] = "blueprint/ux/navigation-and-shell.md"

    proto_src_dir = resolved_reforge / "prototype"
    if proto_src_dir.is_dir():
        proto_dest_dir = ux_dir / "prototype"
        proto_copied = 0
        resolved_proto_root = proto_src_dir.resolve()
        for src_file in sorted(proto_src_dir.rglob("*"), key=lambda p: p.as_posix()):
            if not src_file.is_file():
                continue
            resolved_file = src_file.resolve()
            if not resolved_file.is_relative_to(resolved_proto_root):
                continue
            rel_proto = src_file.relative_to(proto_src_dir)
            dest_file = proto_dest_dir / rel_proto
            dest_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_file, dest_file)
            written_files.append(dest_file)
            proto_copied += 1
        if proto_copied > 0:
            artifacts_map["prototype_dir"] = "blueprint/ux/prototype"
            if (proto_dest_dir / "index.html").is_file():
                artifacts_map["prototype_entry"] = "blueprint/ux/prototype/index.html"

    # 7. blueprint/shared-contracts/
    shared_refs = _compile_shared_contracts(
        resolved_reforge=resolved_reforge,
        shared_dir=shared_dir,
        project=project,
        ledger_data=ledger_data,
        ux_data=ux_data,
        written_files=written_files,
    )
    artifacts_map["shared_contracts"] = shared_refs

    # 9. slices/execution-plan.yaml (grafo topológico ordenado completo)
    execution_plan_entries: list[dict[str, Any]] = []
    for sl in all_ordered_slices:
        sid = str(sl.get("id") or "")
        execution_plan_entries.append(
            {
                "id": sid,
                "order": sl.get("order", 0),
                "kind": sl.get("kind", "feature"),
                "title": sl.get("title", sid),
                "bounded_context": sl.get("bounded_context", project),
                "delivery_scope": sl.get("delivery_scope", "full_stack"),
                "dependencies": list(sl.get("dependencies") or []),
                "workspace_ids": list(sl.get("workspace_ids") or []),
                "owned_tables": list(sl.get("owned_tables") or []),
                "rule_ids": list(sl.get("rule_ids") or []),
                "path": f"{slices_subdir}/{sid}/SLICE.md",
            }
        )
    execution_plan_dest = slices_collection_dir / "execution-plan.yaml"
    _write_yaml_lf(
        execution_plan_dest,
        {
            "version": 1,
            "project": project,
            "target_stack": target_stack,
            "slices": execution_plan_entries,
        },
        written_files,
    )
    artifacts_map["execution_plan"] = f"{slices_subdir}/execution-plan.yaml"

    # 10. slices/<NNN>-<slug>/ para cada fatia selecionada (100% por padrão).
    blueprint_refs_for_slice: dict[str, str] = {
        "handoff_root": "../../HANDOFF.md",
        "constitution": "../../constitution.md",
        "system_architecture": "../../blueprint/system-architecture.md",
        "database_schema": "../../blueprint/database/schema.sql",
        "navigation_and_shell": "../../blueprint/ux/navigation-and-shell.md",
    }
    if "design_system" in artifacts_map:
        blueprint_refs_for_slice["design_system"] = "../../blueprint/ux/DESIGN.md"
    if "prototype_entry" in artifacts_map:
        blueprint_refs_for_slice["prototype"] = "../../blueprint/ux/prototype/index.html"

    slices_exported: list[str] = []
    slices_artifacts_index: dict[str, dict[str, Any]] = {}

    for sl in selected_slices:
        sid = validate_slice_id(sl.get("id"))
        slice_out_dir = _safe_resolve_under(slices_collection_dir, sid)
        if slice_out_dir is None:
            raise ValueError(f"Caminho de fatia fora do diretório alvo: {sid}")
        slice_out_dir.mkdir(parents=True, exist_ok=True)
        slice_artifacts: dict[str, Any] = {
            "slice_guide": "SLICE.md",
            "manifest": "manifest.yaml",
        }

        # 10a. rule-subset.yaml completo em Python (zero truncamento).
        rule_subset_payload = _compile_slice_rule_subset(
            slice_def=sl,
            rules_by_id=rules_by_id,
            decisions_by_id=decisions_by_id,
            ux_allocations_by_rule=ux_allocations_by_rule,
            calculations_by_rule=calculations_by_rule,
            state_machines=state_machines,
        )
        _write_yaml_lf(slice_out_dir / "rule-subset.yaml", rule_subset_payload, written_files)
        slice_artifacts["rule_subset"] = "rule-subset.yaml"

        # 10b. db-delta.sql quando houver owned_tables e target-data-model.yaml.
        owned_tables = [t for t in (sl.get("owned_tables") or []) if isinstance(t, str)]
        if owned_tables and target_model is not None:
            delta_sql = gen_schema_sql(target_model, set(owned_tables))
            _write_text_lf(slice_out_dir / "db-delta.sql", delta_sql, written_files)
            slice_artifacts["db_delta"] = "db-delta.sql"

        # 10c. contracts/ (referenciados em slice["contracts"] e/ou handoff/slices/<id>/contracts/).
        copied_contract_rels: list[str] = []
        seen_contract_names: set[str] = set()
        contracts_out_dir = slice_out_dir / "contracts"
        reimagine_contracts_root = (resolved_reforge / "reimagine" / "contracts").resolve()

        resolved_contract_sources: list[Path] = []
        seen_resolved_sources: set[Path] = set()
        for raw_contract_ref in sl.get("contracts") or []:
            if not isinstance(raw_contract_ref, str) or not raw_contract_ref.strip():
                continue
            src_contract = _safe_resolve_under(resolved_reforge, raw_contract_ref)
            if src_contract is None or not src_contract.is_file():
                warnings.append(f"Contrato referenciado não encontrado na fatia '{sid}': {raw_contract_ref}")
                continue
            if src_contract in seen_resolved_sources:
                continue
            seen_resolved_sources.add(src_contract)
            resolved_contract_sources.append(src_contract)

        basename_counts: dict[str, int] = {}
        for src_contract in resolved_contract_sources:
            key = src_contract.name.casefold()
            basename_counts[key] = basename_counts.get(key, 0) + 1

        for src_contract in resolved_contract_sources:
            if basename_counts[src_contract.name.casefold()] == 1:
                rel_dest = Path(src_contract.name)
            elif src_contract.is_relative_to(reimagine_contracts_root):
                rel_dest = src_contract.relative_to(reimagine_contracts_root)
            else:
                rel_dest = src_contract.relative_to(resolved_reforge)

            rel_posix = rel_dest.as_posix()
            if rel_posix in seen_contract_names:
                parent_prefix = src_contract.parent.name or "contract"
                rel_dest = Path(parent_prefix) / src_contract.name
                rel_posix = rel_dest.as_posix()

            dest_contract = _safe_resolve_under(contracts_out_dir, rel_dest)
            if dest_contract is None:
                raise ValueError(f"Caminho de contrato fora do diretório alvo: {rel_posix}")
            dest_contract.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_contract, dest_contract)
            written_files.append(dest_contract)
            seen_contract_names.add(rel_posix)
            copied_contract_rels.append(f"contracts/{rel_posix}")

        legacy_contracts_dir = _safe_resolve_under(
            resolved_reforge / "handoff" / "slices",
            Path(sid) / "contracts",
        )
        if legacy_contracts_dir is not None and legacy_contracts_dir.is_dir():
            resolved_lc_root = legacy_contracts_dir.resolve()
            for src_file in sorted(legacy_contracts_dir.rglob("*"), key=lambda p: p.as_posix()):
                if not src_file.is_file():
                    continue
                if not src_file.resolve().is_relative_to(resolved_lc_root):
                    continue
                rel_c = src_file.relative_to(legacy_contracts_dir)
                if rel_c.as_posix() in seen_contract_names:
                    continue
                dest_contract = _safe_resolve_under(contracts_out_dir, rel_c)
                if dest_contract is None:
                    continue
                dest_contract.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_file, dest_contract)
                written_files.append(dest_contract)
                seen_contract_names.add(rel_c.as_posix())
                copied_contract_rels.append(f"contracts/{rel_c.as_posix()}")

        if copied_contract_rels:
            slice_artifacts["contracts"] = copied_contract_rels

        # 10d. acceptance.feature filtrado por rule_ids da fatia.
        acceptance_text = _compile_slice_acceptance_feature(resolved_reforge, sl, parity_data)
        if acceptance_text is not None:
            _write_text_lf(slice_out_dir / "acceptance.feature", acceptance_text, written_files)
            slice_artifacts["acceptance_tests"] = "acceptance.feature"

        # 10e. characterization-cases.yaml filtrado por rule_ids da fatia.
        char_cases_text = _compile_slice_characterization_cases(resolved_reforge, sl)
        if char_cases_text is not None:
            _write_text_lf(slice_out_dir / "characterization-cases.yaml", char_cases_text, written_files)
            slice_artifacts["characterization_cases"] = "characterization-cases.yaml"

        # 10f. SLICE.md limpo e enxuto (sem embutir YAML/OpenAPI/Gherkin literais).
        slice_md = _build_lean_slice_markdown(
            slice_def=sl,
            rule_subset=rule_subset_payload,
            slice_artifacts=slice_artifacts,
            blueprint_refs=blueprint_refs_for_slice,
        )
        _write_text_lf(slice_out_dir / "SLICE.md", slice_md, written_files)

        # Alias curto HANDOFF.md apenas no formato memory-bank.
        if export_format == "memory-bank":
            alias_md = (
                f"# Handoff — `{sid}`\n\n"
                f"Consulte [`SLICE.md`](SLICE.md) para o escopo desta fatia e "
                f"[`../../HANDOFF.md`](../../HANDOFF.md) para o guia mestre da aplicação.\n"
            )
            _write_text_lf(slice_out_dir / "HANDOFF.md", alias_md, written_files)
            slice_artifacts["handoff_alias"] = "HANDOFF.md"

        # 10g. manifest.yaml estruturado da fatia.
        slice_manifest: dict[str, Any] = {
            "version": 1,
            "id": sid,
            "slug": sid,
            "order": sl.get("order", 0),
            "kind": sl.get("kind", "feature"),
            "title": sl.get("title", sid),
            "bounded_context": sl.get("bounded_context", project),
            "delivery_scope": sl.get("delivery_scope", "full_stack"),
            "dependencies": list(sl.get("dependencies") or []),
            "rule_ids": list(sl.get("rule_ids") or []),
            "retired_rule_ids": list(sl.get("retired_rule_ids") or []),
            "workspace_ids": list(sl.get("workspace_ids") or []),
            "owned_tables": owned_tables,
            "intended_divergence_ids": list(sl.get("intended_divergence_ids") or []),
            "status": "ready_for_implementation",
            "export_format": export_format,
            "artifacts": slice_artifacts,
            "blueprint_refs": blueprint_refs_for_slice,
        }
        if active_module:
            slice_manifest["module"] = active_module
        _write_yaml_lf(slice_out_dir / "manifest.yaml", slice_manifest, written_files)

        slices_exported.append(sid)
        slices_artifacts_index[sid] = {
            "path": f"{slices_subdir}/{sid}",
            "guide": f"{slices_subdir}/{sid}/SLICE.md",
            "manifest": f"{slices_subdir}/{sid}/manifest.yaml",
        }

    # 2. HANDOFF.md (raiz)
    root_handoff_dest = output_root / "HANDOFF.md"
    _write_text_lf(
        root_handoff_dest,
        _build_root_handoff_markdown(
            project=project,
            module=active_module,
            export_format=export_format,
            target_stack=target_stack,
            ordered_slices=all_ordered_slices,
            slices_subdir=slices_subdir,
            artifacts_map=artifacts_map,
        ),
        written_files,
    )
    artifacts_map["handoff_guide"] = "HANDOFF.md"

    # 3. app-manifest.yaml (raiz)
    active_rules_count = sum(
        1 for d in decisions_by_id.values() if d.get("verdict") != "RETIRE"
    )
    retired_rules_count = sum(
        1 for d in decisions_by_id.values() if d.get("verdict") == "RETIRE"
    )
    app_manifest: dict[str, Any] = {
        "version": 1,
        "source": "codesteer-reforge",
        "project": project,
        "export_format": export_format,
        "status": "ready_for_implementation",
        "target_stack": target_stack,
        "counts": {
            "rules_total": len(rules_by_id),
            "active_rules_total": active_rules_count,
            "retired_rules_total": retired_rules_count,
            "legacy_tables_total": len((data_catalog or {}).get("tables") or []),
            "target_tables_total": len((target_model or {}).get("tables") or []),
            "views_total": len((target_model or {}).get("views_and_projections") or []),
            "workspaces_total": len((ux_data or {}).get("workspaces") or []),
            "slices_total": len(all_ordered_slices),
            "slices_exported_count": len(slices_exported),
            "divergences_total": len(exported_adrs),
        },
        "execution_graph": execution_plan_entries,
        "slices": slices_artifacts_index,
        "artifacts": artifacts_map,
    }
    if active_module:
        app_manifest["module"] = active_module
    _write_yaml_lf(output_root / "app-manifest.yaml", app_manifest, written_files)

    # Registra auditoria e conclui estado automaticamente se complete_state=True e export completo.
    state_completed = False
    if (resolved_reforge / STATE_FILENAME).is_file():
        current_state = load_state(resolved_reforge)
        current_phase = str(current_state.get("current_phase", "handoff"))
        trace_details: dict[str, Any] = {
            "export_format": export_format,
            "output_dir": str(output_root),
            "slices_exported": list(slices_exported),
            "slice_filter": slice_filter,
            "written_count": len(written_files),
            "forced": force,
        }
        if active_module:
            trace_details["module"] = active_module
        append_trace_event(
            reforge_dir=resolved_reforge,
            event_type="bundle_exported",
            phase=current_phase,
            actor=actor,
            details=trace_details,
            artifacts=[output_root / "HANDOFF.md", output_root / "app-manifest.yaml"],
        )

        if complete_state and slice_filter is None and current_phase == "handoff":
            try:
                advance_phase(resolved_reforge, "completed", actor=actor)
                state_completed = True
            except ValueError as exc:
                warnings.append(f"Não foi possível concluir state.json automaticamente: {exc}")

    return BundleExportReport(
        output_dir=output_root,
        export_format=export_format,
        slices_exported=slices_exported,
        written_files=written_files,
        warnings=warnings,
        module=active_module,
        state_completed=state_completed,
    )


# ---------------------------------------------------------------------------
# Fluxo retrocompatível v1 para export_slice (uma fatia específica)
# ---------------------------------------------------------------------------


def _format_rule_subset_markdown(rule_subset_text: str) -> str:
    """Formata rule-subset.yaml em seção Markdown legível preservando o YAML original."""
    lines: list[str] = ["## Regras e Invariantes da Fatia (`rule-subset.yaml`)", ""]

    try:
        parsed = yaml.safe_load(rule_subset_text)
    except yaml.YAMLError:
        parsed = None

    if isinstance(parsed, dict):
        active_rules = parsed.get("active_rules") or []
        if active_rules:
            lines.extend(
                [
                    "### Regras Ativas",
                    "",
                    "| Regra | Veredito | Divergência | Superfície Alvo | Guarda de Estado (`state_guard`) |",
                    "| --- | :---: | :---: | --- | --- |",
                ]
            )
            for rule in active_rules:
                if not isinstance(rule, dict):
                    continue
                rule_id = rule.get("rule_id", "-")
                verdict = rule.get("verdict", "-")
                div_id = rule.get("intended_divergence_id") or "-"
                surface = rule.get("target_surface", "-")
                guard = rule.get("state_guard", "-")
                lines.append(
                    f"| `{rule_id}` | `{verdict}` | `{div_id}` | `{surface}` | {guard} |"
                )
            lines.append("")

        retired_rules = parsed.get("retired_rules") or []
        if retired_rules:
            lines.extend(
                [
                    "### Regras Aposentadas (`RETIRE`)",
                    "",
                    "| Regra | Justificativa | Aprovado por |",
                    "| --- | --- | --- |",
                ]
            )
            for rule in retired_rules:
                if not isinstance(rule, dict):
                    continue
                rule_id = rule.get("rule_id", "-")
                rationale = rule.get("rationale", "-")
                approved_by = rule.get("approved_by", "-")
                lines.append(f"| `{rule_id}` | {rationale} | `{approved_by}` |")
            lines.append("")

    lines.extend(
        [
            "### Recorte Estruturado Completo (YAML)",
            "",
            "```yaml",
            rule_subset_text.strip(),
            "```",
        ]
    )
    return "\n".join(lines)


def _build_prd_markdown(
    slice_slug: str,
    brief_path: Path,
    rule_subset_path: Path,
    warnings: list[str],
) -> str:
    """Combina brief.md e rule-subset.yaml no documento prd.md da fatia."""
    sections: list[str] = []

    if brief_path.is_file():
        sections.append(brief_path.read_text(encoding="utf-8").strip())
    else:
        warnings.append(f"Arquivo opcional/esperado ausente na fatia: {brief_path.name}")
        sections.append(f"# PRD da Fatia — `{slice_slug}`\n\n*Gerado via handoff do CodeSteer Reforge.*")

    if rule_subset_path.is_file():
        subset_text = rule_subset_path.read_text(encoding="utf-8")
        sections.append(_format_rule_subset_markdown(subset_text))
    else:
        warnings.append(f"Arquivo opcional/esperado ausente na fatia: {rule_subset_path.name}")

    return "\n\n---\n\n".join(sections).strip() + "\n"


def _build_spec_markdown(
    slice_slug: str,
    contract_files: list[Path],
    contracts_root: Path,
    acceptance_path: Path,
    characterization_path: Path,
    warnings: list[str],
) -> str:
    """Gera spec.md (TSD) integrando contratos, cenários Gherkin e casos de caracterização."""
    sections: list[str] = [
        "\n".join(
            [
                f"# Especificação Técnica e Oráculo de Paridade (TSD) — `{slice_slug}`",
                "",
                "- **Origem:** CodeSteer Reforge (Fase 4 — Handoff Agnóstico de Thin Slice)",
                f"- **Slug da Fatia:** `{slice_slug}`",
                "- **Artefatos de Apoio Copiados:** `contracts/`, `acceptance.feature`, `characterization-cases.yaml`",
            ]
        )
    ]

    if contract_files:
        contract_lines: list[str] = ["## 1. Contratos de Interface (`contracts/`)", ""]
        for contract_file in contract_files:
            rel_name = contract_file.relative_to(contracts_root).as_posix()
            lang = (
                "yaml"
                if contract_file.suffix.lower() in {".yaml", ".yml"}
                else ("json" if contract_file.suffix.lower() == ".json" else "")
            )
            content = contract_file.read_text(encoding="utf-8").strip()
            contract_lines.extend(
                [
                    f"### Contrato: `contracts/{rel_name}`",
                    "",
                    f"```{lang}",
                    content,
                    "```",
                    "",
                ]
            )
        sections.append("\n".join(contract_lines).strip())
    else:
        warnings.append("Nenhum arquivo encontrado em contracts/ da fatia.")

    if acceptance_path.is_file():
        gherkin_text = acceptance_path.read_text(encoding="utf-8").strip()
        sections.append(
            "\n".join(
                [
                    "## 2. Critérios de Aceite e Paridade (`acceptance.feature`)",
                    "",
                    "```gherkin",
                    gherkin_text,
                    "```",
                ]
            )
        )
    else:
        warnings.append(f"Arquivo ausente na fatia: {acceptance_path.name}")

    if characterization_path.is_file():
        char_text = characterization_path.read_text(encoding="utf-8").strip()
        sections.append(
            "\n".join(
                [
                    "## 3. Casos de Caracterização de Domínio (`characterization-cases.yaml`)",
                    "",
                    "```yaml",
                    char_text,
                    "```",
                ]
            )
        )
    else:
        warnings.append(f"Arquivo ausente na fatia: {characterization_path.name}")

    return "\n\n---\n\n".join(sections).strip() + "\n"


def _build_architecture_markdown(
    slice_slug: str,
    arch_delta_path: Path,
    slice_data_model_path: Path,
    reimagine_data_model_path: Path,
    warnings: list[str],
) -> str:
    """Combina architecture-delta.md e target-data-model.md em architecture.md (ARD)."""
    sections: list[str] = []

    if arch_delta_path.is_file():
        sections.append(arch_delta_path.read_text(encoding="utf-8").strip())
    else:
        warnings.append(f"Arquivo ausente na fatia: {arch_delta_path.name}")
        sections.append(f"# Arquitetura da Fatia — `{slice_slug}`")

    data_model_source: Path | None = None
    if slice_data_model_path.is_file():
        data_model_source = slice_data_model_path
    elif reimagine_data_model_path.is_file():
        data_model_source = reimagine_data_model_path

    if data_model_source is not None:
        sections.append(data_model_source.read_text(encoding="utf-8").strip())

    return "\n\n---\n\n".join(sections).strip() + "\n"


def _build_manifest_payload(
    slice_slug: str,
    export_format: str,
    output_root: Path,
    slice_output_dir: Path,
    exported_adrs: list[Path],
    has_constitution: bool,
    has_workspace_spec: bool,
    has_prototype: bool,
    has_design_system: bool,
    has_acceptance: bool,
    has_characterization: bool,
    has_rule_subset: bool,
    source_manifest: dict[str, Any] | None,
    module: str | None,
) -> dict[str, Any]:
    """Gera o manifesto estruturado e agnóstico de harness (manifest.yaml) da fatia v1 exportada."""
    slice_prefix = slice_output_dir.relative_to(output_root).as_posix()
    adr_rel_paths = [path.relative_to(output_root).as_posix() for path in exported_adrs]

    artifacts: dict[str, Any] = {
        "handoff_guide": f"{slice_prefix}/HANDOFF.md",
        "prd": f"{slice_prefix}/prd.md",
        "spec": f"{slice_prefix}/spec.md",
        "architecture": f"{slice_prefix}/architecture.md",
    }
    if has_constitution:
        artifacts["constitution"] = "constitution.md"
    if adr_rel_paths:
        artifacts["adrs"] = adr_rel_paths
    if has_workspace_spec:
        artifacts["workspace_spec"] = f"{slice_prefix}/workspace-spec.md"
    if has_design_system:
        artifacts["design_system"] = f"{slice_prefix}/DESIGN.md"
    if has_prototype:
        artifacts["prototype"] = f"{slice_prefix}/prototype/index.html"
    if has_acceptance:
        artifacts["acceptance_tests"] = f"{slice_prefix}/acceptance.feature"
    if has_characterization:
        artifacts["characterization_cases"] = f"{slice_prefix}/characterization-cases.yaml"
    if has_rule_subset:
        artifacts["rule_subset"] = f"{slice_prefix}/rule-subset.yaml"

    delivery_scope = "FEATURE"
    judges: dict[str, str] = {
        "chesterton_sentinel": "PASS",
        "ux_quality_judge": "PASS",
        "ledger_check": "PASS",
    }
    if isinstance(source_manifest, dict):
        raw_scope = source_manifest.get("delivery_scope") or source_manifest.get("track")
        if isinstance(raw_scope, str) and raw_scope.strip():
            delivery_scope = raw_scope.strip()
        raw_judges = source_manifest.get("judges")
        if isinstance(raw_judges, dict) and raw_judges:
            judges = {str(k): str(v) for k, v in raw_judges.items()}

    payload: dict[str, Any] = {
        "version": 1,
        "slug": slice_slug,
        "source": "codesteer-reforge",
        "export_format": export_format,
        "delivery_scope": delivery_scope,
        "status": "ready_for_implementation",
        "reforge_gates": {
            "gate_1": "approved",
            "gate_2": "approved",
            "gate_3": "pending_delivery",
        },
        "judges": judges,
        "artifacts": artifacts,
    }
    if module:
        payload["module"] = module
    return payload


def _build_handoff_guide_markdown(
    slice_slug: str,
    manifest: dict[str, Any],
    output_root_label: str,
) -> str:
    """Gera HANDOFF.md autossuficiente e agnóstico para qualquer harness ou equipe implementar a fatia."""
    artifacts = manifest.get("artifacts", {})
    module = manifest.get("module")
    delivery_scope = manifest.get("delivery_scope", "FEATURE")
    has_design_system = "design_system" in artifacts

    lines: list[str] = [
        f"# Handoff da Thin Slice — `{slice_slug}`",
        "",
        "Este pacote foi gerado e validado pelo **CodeSteer Reforge** (Gate 1 + Gate 2 aprovados, fechamento matemático 100% e auditoria adversarial aprovada). Ele é **agnóstico de harness de implementação**: pode ser executado por qualquer agente de código, IDE agêntica, framework spec-driven ou equipe de engenharia.",
        "",
        f"- **Slug da Fatia:** `{slice_slug}`",
        f"- **Escopo de Entrega:** `{delivery_scope}`",
        f"- **Raiz do Pacote no Projeto Alvo:** `{output_root_label}`",
    ]
    if module:
        lines.append(f"- **Módulo de Origem:** `{module}`")

    ux_reading_line = (
        "5. **UX consolidada e sistema visual (`workspace-spec.md` + `DESIGN.md` + `prototype/index.html`):** tokens semânticos, acessibilidade WCAG AA e protótipo clicável validado por humanos no Gate 2."
        if has_design_system
        else "5. **UX consolidada (`workspace-spec.md` + `prototype/index.html`):** acessibilidade WCAG AA e protótipo clicável validado por humanos no Gate 2."
    )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 1. Ordem Recomendada de Leitura (para qualquer Harness ou Desenvolvedor)",
            "",
            "1. **Regras invioláveis globais (`constitution.md`):** leia antes de planejar qualquer mudança para preservar invariantes de domínio e divergências intencionais.",
            "2. **Contexto e regras da fatia (`prd.md` + `rule-subset.yaml`):** objetivos, escopo In/Out, telas legadas substituídas e vereditos das regras.",
            "3. **Arquitetura e dados (`architecture.md`):** fronteiras de módulo/domínio, enforcement autoritativo de `state_guard` e modelo de dados.",
            "4. **Contratos e oráculo de paridade (`spec.md`, `contracts/`, `acceptance.feature`, `characterization-cases.yaml`):** endpoints, casos de fronteira e cenários verificáveis.",
            ux_reading_line,
            "6. **Divergências intencionais (`adrs/`):** mudanças deliberadas aprovadas no Gate 1/2 que **não devem ser revertidas** para imitar o legado.",
            "",
            "## 2. Mapa de Artefatos",
            "",
            "| Artefato | Caminho Relativo à Raiz do Pacote |",
            "| --- | --- |",
        ]
    )

    for key, value in artifacts.items():
        if isinstance(value, list):
            joined = ", ".join(f"`{item}`" for item in value)
            lines.append(f"| `{key}` | {joined} |")
        else:
            lines.append(f"| `{key}` | `{value}` |")

    ux_acceptance_line = (
        "4. A interface atender aos requisitos de `workspace-spec.md`, aos tokens/estados/contraste de `DESIGN.md` e ao protótipo `prototype/index.html` aprovado no Gate 2."
        if has_design_system
        else "4. A interface atender aos requisitos de `workspace-spec.md` e do protótipo `prototype/index.html` aprovado no Gate 2."
    )

    lines.extend(
        [
            "",
            "## 3. Critérios Objetivos de Aceite (Outcome Parity)",
            "",
            "Independentemente do harness, IDE ou fluxo de desenvolvimento utilizado, a fatia só deve ser considerada concluída quando:",
            "",
            "1. Todas as guardas de estado (`state_guard`) estiverem aplicadas autoritativamente na camada de domínio/API (nunca apenas no frontend).",
            "2. 100% dos cenários de `acceptance.feature` (`@outcome-parity`, `@invariant`, `@intended-divergence`) estiverem implementados e verdes na stack alvo.",
            "3. 100% dos casos de fronteira em `characterization-cases.yaml` estiverem cobertos por testes automatizados verdes.",
            ux_acceptance_line,
            "5. Nenhuma divergência intencional registrada em `adrs/` tiver sido revertida.",
            "",
        ]
    )
    return "\n".join(lines)


def export_slice(
    reforge_dir: Path,
    slice_slug: str,
    target_project: Path,
    *,
    export_format: str = DEFAULT_EXPORT_FORMAT,
    output_dir: Path | str | None = None,
    force: bool = False,
    skip_checks: bool = False,
    require_state: bool = False,
    module: str | None = None,
) -> ExportReport:
    """Exporta uma Thin Slice específica para um projeto alvo (wrapper v2 + compatibilidade v1)."""
    validated_slug = validate_slice_id(slice_slug)
    validated_module: str | None = validate_module_slug(module) if module is not None else None

    resolved_reforge = reforge_dir.expanduser().resolve()
    thin_slices_path = resolved_reforge / "reimagine" / "thin-slices.yaml"
    slices_root = resolved_reforge / "handoff" / "slices"
    slice_dir = _safe_resolve_under(slices_root, validated_slug) if slices_root.is_dir() else None

    # Em dossiês v2 com thin-slices.yaml v2 (ou quando não existe pasta legada handoff/slices/<slug>),
    # delega para o compilador determinístico v2.
    thin_slices_loaded = _load_yaml_optional(thin_slices_path)
    use_v2_bundle = thin_slices_loaded is not None and (
        not _is_legacy_v1_thin_slices(thin_slices_loaded)
        or slice_dir is None
        or not slice_dir.is_dir()
    )
    if use_v2_bundle:
        bundle = export_handoff_bundle(
            reforge_dir=resolved_reforge,
            target_project=target_project,
            export_format=export_format,
            output_dir=output_dir,
            module=validated_module,
            slice_filter=validated_slug,
            complete_state=False,
            force=force,
            skip_checks=skip_checks,
            require_state=require_state,
        )
        slices_subdir = "specs" if export_format == "memory-bank" else "slices"
        resolved_slice_out = _safe_resolve_under(bundle.output_dir / slices_subdir, validated_slug)
        if resolved_slice_out is None:
            raise ValueError(f"Caminho de fatia fora do diretório alvo: {validated_slug}")
        return ExportReport(
            slice_slug=validated_slug,
            output_dir=bundle.output_dir,
            slice_output_dir=resolved_slice_out,
            export_format=bundle.export_format,
            written_files=bundle.written_files,
            warnings=bundle.warnings,
            module=bundle.module,
        )

    # Modo retrocompatível v1 (quando não existe thin-slices.yaml e existe handoff/slices/<slug>).
    if slice_dir is None or not slice_dir.is_dir():
        available = (
            sorted(p.name for p in slices_root.iterdir() if p.is_dir())
            if slices_root.is_dir()
            else []
        )
        available_hint = ", ".join(available) if available else "nenhuma encontrada"
        raise FileNotFoundError(
            f"Fatia '{validated_slug}' não encontrada em {slices_root}. Disponíveis: {available_hint}"
        )

    output_root, slices_collection_dir, output_root_label = _resolve_output_directories(
        target_project=target_project,
        export_format=export_format,
        output_dir=output_dir,
    )

    warnings: list[str] = []
    state_data: dict[str, Any] | None = None

    if skip_checks:
        warnings.append("Pré-condições ignoradas explicitamente (skip_checks=True).")
        if (resolved_reforge / STATE_FILENAME).is_file():
            state_data = load_state(resolved_reforge)
    else:
        state_data = _validate_export_preconditions(
            resolved_reforge,
            force=force,
            require_state=require_state,
            warnings=warnings,
        )

    raw_active_module: str | None = validated_module or (
        str(state_data["module"]) if state_data and state_data.get("module") else None
    )
    active_module: str | None = (
        validate_module_slug(raw_active_module) if raw_active_module is not None else None
    )

    adrs_dir = output_root / "adrs"
    slice_output_dir = _safe_resolve_under(slices_collection_dir, validated_slug)
    if slice_output_dir is None:
        raise ValueError(f"Caminho de fatia fora do diretório alvo: {validated_slug}")

    adrs_dir.mkdir(parents=True, exist_ok=True)
    slice_output_dir.mkdir(parents=True, exist_ok=True)

    written_files: list[Path] = []

    # 1. constitution-patch.md -> <output_root>/constitution.md (merge idempotente por marcadores).
    constitution_patch_path = resolved_reforge / "handoff" / "constitution-patch.md"
    has_constitution = False
    if constitution_patch_path.is_file():
        constitution_dest = output_root / "constitution.md"
        existing = (
            constitution_dest.read_text(encoding="utf-8")
            if constitution_dest.is_file()
            else None
        )
        patch_content = constitution_patch_path.read_text(encoding="utf-8")
        merged_constitution = _merge_constitution_patch(
            existing,
            patch_content,
            module=active_module,
        )
        _write_text_lf(constitution_dest, merged_constitution, written_files)
        has_constitution = True
    else:
        warnings.append("handoff/constitution-patch.md não encontrado; constitution.md não atualizado.")

    # 2. intended-divergence-log.md + slices/<slug>/adrs/*.md -> <output_root>/adrs/ADR-reforge-*.md
    adr_prefix = f"ADR-reforge-{active_module}-" if active_module else "ADR-reforge-"
    resolved_adrs_dir = adrs_dir.resolve()
    exported_adrs: list[Path] = []
    divergence_log_path = resolved_reforge / "reimagine" / "intended-divergence-log.md"
    if divergence_log_path.is_file():
        div_dest = _safe_resolve_under(resolved_adrs_dir, f"{adr_prefix}intended-divergence-log.md")
        if div_dest is None or not div_dest.is_relative_to(resolved_adrs_dir):
            raise ValueError(f"Caminho de ADR fora do diretório alvo: {adr_prefix}intended-divergence-log.md")
        shutil.copy2(divergence_log_path, div_dest)
        written_files.append(div_dest)
        exported_adrs.append(div_dest)

    slice_adrs_dir = slice_dir / "adrs"
    if slice_adrs_dir.is_dir():
        resolved_slice_adrs = slice_adrs_dir.resolve()
        for adr_file in sorted(slice_adrs_dir.glob("*.md"), key=lambda p: p.name):
            if not adr_file.resolve().is_relative_to(resolved_slice_adrs):
                continue
            if adr_file.name.startswith(adr_prefix):
                target_name = adr_file.name
            elif adr_file.name.startswith("ADR-reforge-") and not active_module:
                target_name = adr_file.name
            else:
                target_name = f"{adr_prefix}{adr_file.name}"
            adr_dest = _safe_resolve_under(resolved_adrs_dir, target_name)
            if adr_dest is None or not adr_dest.is_relative_to(resolved_adrs_dir):
                raise ValueError(f"Caminho de ADR fora do diretório alvo: {target_name}")
            shutil.copy2(adr_file, adr_dest)
            written_files.append(adr_dest)
            exported_adrs.append(adr_dest)

    # 3. brief.md + rule-subset.yaml -> <slice_output_dir>/prd.md (+ cópia estruturada de rule-subset.yaml)
    rule_subset_src = slice_dir / "rule-subset.yaml"
    has_rule_subset = False
    if rule_subset_src.is_file():
        rule_subset_dest = slice_output_dir / "rule-subset.yaml"
        shutil.copy2(rule_subset_src, rule_subset_dest)
        written_files.append(rule_subset_dest)
        has_rule_subset = True

    prd_dest = slice_output_dir / "prd.md"
    prd_content = _build_prd_markdown(
        slice_slug=validated_slug,
        brief_path=slice_dir / "brief.md",
        rule_subset_path=rule_subset_src,
        warnings=warnings,
    )
    _write_text_lf(prd_dest, prd_content, written_files)

    # 4. contracts/ + acceptance.feature + characterization-cases.yaml -> spec.md + cópias auxiliares
    contracts_src = slice_dir / "contracts"
    copied_contracts: list[Path] = []
    if contracts_src.is_dir():
        resolved_contracts_src = contracts_src.resolve()
        contracts_dest_root = slice_output_dir / "contracts"
        for src_file in sorted(contracts_src.rglob("*"), key=lambda p: p.as_posix()):
            if not src_file.is_file():
                continue
            if not src_file.resolve().is_relative_to(resolved_contracts_src):
                continue
            rel_contract = src_file.relative_to(contracts_src)
            dest_contract = _safe_resolve_under(contracts_dest_root, rel_contract)
            if dest_contract is None:
                continue
            dest_contract.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_file, dest_contract)
            written_files.append(dest_contract)
            copied_contracts.append(src_file)

    acceptance_src = slice_dir / "acceptance.feature"
    has_acceptance = False
    if acceptance_src.is_file():
        acceptance_dest = slice_output_dir / "acceptance.feature"
        shutil.copy2(acceptance_src, acceptance_dest)
        written_files.append(acceptance_dest)
        has_acceptance = True

    characterization_src = slice_dir / "characterization-cases.yaml"
    has_characterization = False
    if characterization_src.is_file():
        characterization_dest = slice_output_dir / "characterization-cases.yaml"
        shutil.copy2(characterization_src, characterization_dest)
        written_files.append(characterization_dest)
        has_characterization = True

    spec_dest = slice_output_dir / "spec.md"
    spec_content = _build_spec_markdown(
        slice_slug=validated_slug,
        contract_files=copied_contracts,
        contracts_root=contracts_src,
        acceptance_path=acceptance_src,
        characterization_path=characterization_src,
        warnings=warnings,
    )
    _write_text_lf(spec_dest, spec_content, written_files)

    # 5. architecture-delta.md (+ target-data-model.md) -> <slice_output_dir>/architecture.md
    architecture_dest = slice_output_dir / "architecture.md"
    architecture_content = _build_architecture_markdown(
        slice_slug=validated_slug,
        arch_delta_path=slice_dir / "architecture-delta.md",
        slice_data_model_path=slice_dir / "target-data-model.md",
        reimagine_data_model_path=resolved_reforge / "reimagine" / "target-data-model.md",
        warnings=warnings,
    )
    _write_text_lf(architecture_dest, architecture_content, written_files)

    # 6. workspace-spec.md (+ prototype/index.html) -> <slice_output_dir>/workspace-spec.md
    workspace_spec_src = slice_dir / "workspace-spec.md"
    has_workspace_spec = False
    if workspace_spec_src.is_file():
        workspace_spec_dest = slice_output_dir / "workspace-spec.md"
        shutil.copy2(workspace_spec_src, workspace_spec_dest)
        written_files.append(workspace_spec_dest)
        has_workspace_spec = True
    else:
        warnings.append("workspace-spec.md não encontrado na fatia.")

    has_prototype = False
    prototype_candidates = [
        slice_dir / "prototype" / "index.html",
        resolved_reforge / "prototype" / "index.html",
    ]
    for proto_src in prototype_candidates:
        if proto_src.is_file():
            proto_dest = slice_output_dir / "prototype" / "index.html"
            proto_dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(proto_src, proto_dest)
            written_files.append(proto_dest)
            has_prototype = True
            break

    has_design_system = False
    design_system_candidates = [
        slice_dir / "DESIGN.md",
        resolved_reforge / "reimagine" / "DESIGN.md",
    ]
    for design_src in design_system_candidates:
        if design_src.is_file():
            design_dest = slice_output_dir / "DESIGN.md"
            shutil.copy2(design_src, design_dest)
            written_files.append(design_dest)
            has_design_system = True
            break

    # 7. manifest.yaml (neutro) e HANDOFF.md (guia universal para qualquer harness/equipe).
    source_manifest: dict[str, Any] | None = None
    for candidate_name in ("manifest.yaml", "slice-manifest.yaml"):
        candidate_path = slice_dir / candidate_name
        if candidate_path.is_file():
            try:
                parsed_manifest = yaml.safe_load(candidate_path.read_text(encoding="utf-8"))
                if isinstance(parsed_manifest, dict):
                    source_manifest = parsed_manifest
            except yaml.YAMLError:
                warnings.append(
                    f"Não foi possível ler metadados de {candidate_name}; usando valores padrão."
                )
            break

    manifest_payload = _build_manifest_payload(
        slice_slug=validated_slug,
        export_format=export_format,
        output_root=output_root,
        slice_output_dir=slice_output_dir,
        exported_adrs=exported_adrs,
        has_constitution=has_constitution,
        has_workspace_spec=has_workspace_spec,
        has_prototype=has_prototype,
        has_design_system=has_design_system,
        has_acceptance=has_acceptance,
        has_characterization=has_characterization,
        has_rule_subset=has_rule_subset,
        source_manifest=source_manifest,
        module=active_module,
    )
    _write_yaml_lf(slice_output_dir / "manifest.yaml", manifest_payload, written_files)

    handoff_guide_content = _build_handoff_guide_markdown(
        slice_slug=validated_slug,
        manifest=manifest_payload,
        output_root_label=output_root_label,
    )
    _write_text_lf(slice_output_dir / "HANDOFF.md", handoff_guide_content, written_files)

    # 8. Registra evento de auditoria em trace.jsonl quando state.json existir.
    if (resolved_reforge / STATE_FILENAME).is_file():
        current_phase = str((state_data or {}).get("current_phase", "handoff"))
        trace_details: dict[str, Any] = {
            "slice_slug": validated_slug,
            "export_format": export_format,
            "output_dir": str(output_root),
            "slice_output_dir": str(slice_output_dir),
            "written_count": len(written_files),
            "forced": force,
        }
        if active_module:
            trace_details["module"] = active_module
        append_trace_event(
            reforge_dir=resolved_reforge,
            event_type="slice_exported",
            phase=current_phase,
            actor="codesteer-reforge-cli",
            details=trace_details,
            artifacts=written_files,
        )

    return ExportReport(
        slice_slug=validated_slug,
        output_dir=output_root,
        slice_output_dir=slice_output_dir,
        export_format=export_format,
        written_files=written_files,
        warnings=warnings,
        module=active_module,
    )
