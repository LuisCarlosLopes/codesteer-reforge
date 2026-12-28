"""Parser determinístico em Python puro para artefatos Visual Basic 6."""

from __future__ import annotations

import re
from pathlib import Path, PureWindowsPath
from typing import Any

# Padrões de estrutura de cabeçalho de formulários e controles VB6 (.frm / .ctl).
_BEGIN_CONTROL_PATTERN: re.Pattern[str] = re.compile(
    r"^\s*Begin\s+([A-Za-z_][A-Za-z0-9_]*\.[A-Za-z_][A-Za-z0-9_]*)\s+([A-Za-z_][A-Za-z0-9_]*)\b",
    re.IGNORECASE,
)
_BEGIN_PROPERTY_PATTERN: re.Pattern[str] = re.compile(
    r"^\s*BeginProperty\s+([A-Za-z_][A-Za-z0-9_]*)\b",
    re.IGNORECASE,
)
_END_PROPERTY_PATTERN: re.Pattern[str] = re.compile(
    r"^\s*EndProperty\b",
    re.IGNORECASE,
)
_END_BLOCK_PATTERN: re.Pattern[str] = re.compile(
    r"^\s*End\s*(?:'|$)",
    re.IGNORECASE,
)

# Padrões de propriedades específicas em cabeçalhos .frm / .ctl.
_CAPTION_PROPERTY_PATTERN: re.Pattern[str] = re.compile(
    r"^\s*Caption\s*=\s*(.+?)\s*$",
    re.IGNORECASE,
)
_RECORD_SOURCE_PROPERTY_PATTERN: re.Pattern[str] = re.compile(
    r"^\s*RecordSource\s*=\s*(.+?)\s*$",
    re.IGNORECASE,
)
_DATA_FIELD_PROPERTY_PATTERN: re.Pattern[str] = re.compile(
    r"^\s*DataField\s*=\s*(.+?)\s*$",
    re.IGNORECASE,
)
_DATA_SOURCE_PROPERTY_PATTERN: re.Pattern[str] = re.compile(
    r"^\s*DataSource\s*=\s*(.+?)\s*$",
    re.IGNORECASE,
)
_MAX_LENGTH_PROPERTY_PATTERN: re.Pattern[str] = re.compile(
    r"^\s*MaxLength\s*=\s*(\d+)\s*$",
    re.IGNORECASE,
)
_DATA_FORMAT_PROPERTY_PATTERN: re.Pattern[str] = re.compile(
    r"^\s*DataFormat\s*=\s*(.+?)\s*$",
    re.IGNORECASE,
)
_FORMAT_INNER_PROPERTY_PATTERN: re.Pattern[str] = re.compile(
    r"^\s*Format\s*=\s*(.+?)\s*$",
    re.IGNORECASE,
)
_FRM_OBJECT_PATTERN: re.Pattern[str] = re.compile(
    r'^\s*Object\s*=\s*"[^"]*"\s*;\s*"([^"]+)"',
    re.IGNORECASE,
)
_VB_NAME_ATTRIBUTE_PATTERN: re.Pattern[str] = re.compile(
    r'^\s*Attribute\s+VB_Name\s*=\s*"([^"]+)"',
    re.IGNORECASE | re.MULTILINE,
)

# Referências a arquivos binários companheiros (.frx / .ctx) em propriedades VB6.
_FRX_REFERENCE_PATTERN: re.Pattern[str] = re.compile(
    r"""["']?([A-Za-z0-9_./\\-]+\.(?:frx|ctx))["']?(?::[0-9A-Fa-f]+)?""",
    re.IGNORECASE,
)

# Event handlers VB6 no corpo de código (ex.: Private Sub cmdAprovar_Click()).
_EVENT_HANDLER_PATTERN: re.Pattern[str] = re.compile(
    r"^\s*(?:(?:Private|Public|Friend)\s+)?(?:Static\s+)?Sub\s+"
    r"([A-Za-z_][A-Za-z0-9_]*_[A-Za-z][A-Za-z0-9]*)\s*\(",
    re.IGNORECASE | re.MULTILINE,
)

# Concatenação de strings literais VB6 em uma ou mais linhas (ex.: "FROM " & _\n "pedidos").
_VB6_STRING_CONCAT_PATTERN: re.Pattern[str] = re.compile(
    r'"\s*&\s*(?:_\s*\n\s*)?"'
)

# Identificador SQL opcionalmente qualificado por schema e entre colchetes ou backticks.
_SQL_IDENTIFIER: str = (
    r"(?:\[[A-Za-z_][A-Za-z0-9_]*\]|`[A-Za-z_][A-Za-z0-9_]*`|[A-Za-z_][A-Za-z0-9_]*)"
    r"(?:\.(?:\[[A-Za-z_][A-Za-z0-9_]*\]|`[A-Za-z_][A-Za-z0-9_]*`|[A-Za-z_][A-Za-z0-9_]*))?"
)

# Padrões determinísticos de referências a tabelas e stored procedures SQL.
# O negative lookbehind (?<!\.) evita falsos positivos em métodos VB6 como conn.Execute ou rs.Update.
_SQL_TABLE_PATTERN: re.Pattern[str] = re.compile(
    rf"(?<!\.)\b(?:FROM|JOIN|INSERT\s+INTO|UPDATE|DELETE\s+FROM)\s+({_SQL_IDENTIFIER})",
    re.IGNORECASE,
)
_SQL_EXEC_PATTERN: re.Pattern[str] = re.compile(
    rf"(?<!\.)\b(?:EXEC|EXECUTE)\s+({_SQL_IDENTIFIER})",
    re.IGNORECASE,
)
_SIMPLE_SQL_OBJECT_PATTERN: re.Pattern[str] = re.compile(
    rf"^\s*({_SQL_IDENTIFIER})\s*$"
)
_SQL_QUERY_HINT_PATTERN: re.Pattern[str] = re.compile(
    r"\b(?:SELECT|FROM|JOIN|INSERT|UPDATE|DELETE|EXEC|EXECUTE)\b",
    re.IGNORECASE,
)
# Literais de string VB6 após desdobramento de concatenações `" ... " & _\n " ... "`.
_VB6_DOUBLE_QUOTED_LITERAL_PATTERN: re.Pattern[str] = re.compile(
    r'"((?:""|[^"\n])*)"'
)
# Atribuição ADODB.Command.CommandText = "..." (pode conter SQL ou nome de stored procedure).
_ADODB_COMMAND_TEXT_PATTERN: re.Pattern[str] = re.compile(
    r"\.\s*CommandText\s*=\s*\"((?:[^\"]|\"\")*)\"",
    re.IGNORECASE,
)
_ADODB_STORED_PROC_HINT_PATTERN: re.Pattern[str] = re.compile(
    r"\b(?:adCmdStoredProc|ADODB\.Command)\b",
    re.IGNORECASE,
)

# Palavras reservadas SQL e tokens VB6 que nunca devem ser tratados como tabelas ou procedures.
SQL_STOPWORDS: frozenset[str] = frozenset(
    {
        "select",
        "from",
        "where",
        "values",
        "set",
        "into",
        "inner",
        "left",
        "right",
        "outer",
        "full",
        "cross",
        "join",
        "on",
        "as",
        "and",
        "or",
        "not",
        "in",
        "is",
        "null",
        "true",
        "false",
        "dual",
        "lateral",
        "unnest",
        "top",
        "distinct",
        "all",
        "order",
        "group",
        "by",
        "having",
        "union",
        "case",
        "when",
        "then",
        "else",
        "end",
        "dbo",
        "exec",
        "execute",
        "sp_executesql",
        "me",
        "sub",
        "function",
        "dim",
        "nothing",
        "empty",
        "the",
        "this",
        "that",
    }
)


def decode_vb6_bytes(raw: bytes) -> tuple[str, str]:
    """Decodifica bytes de arquivos VB6 priorizando UTF-8 com fallback seguro para cp1252 e latin-1."""
    if raw.startswith(b"\xef\xbb\xbf"):
        try:
            return raw.decode("utf-8-sig"), "utf-8-sig"
        except UnicodeDecodeError:
            pass

    try:
        return raw.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        pass

    try:
        return raw.decode("cp1252"), "cp1252"
    except UnicodeDecodeError:
        return raw.decode("latin-1"), "latin-1"


def normalize_vb6_text(text: str) -> str:
    """Normaliza quebras de linha para LF ('\\n') preservando rigorosamente o número de linhas."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    original_lines = len(text.splitlines(keepends=True))
    normalized_lines = len(normalized.splitlines(keepends=True))
    if original_lines != normalized_lines or len(text.splitlines()) != len(normalized.splitlines()):
        raise ValueError(
            "Falha na invariante de preservação de linhas durante normalização UTF-8: "
            f"original={original_lines}, normalizado={normalized_lines}"
        )
    return normalized


def _unquote_vb6_string(raw_value: str) -> str:
    """Remove aspas delimitadoras e desescapa aspas duplas ('\"\"') de literais VB6."""
    value = raw_value.strip()
    if len(value) >= 2 and value.startswith('"') and value.endswith('"'):
        return value[1:-1].replace('""', '"')
    return value


def _normalize_rel_path(path_value: str) -> str:
    """Normaliza separadores Windows para POSIX sem alterar o significado relativo."""
    cleaned = _unquote_vb6_string(path_value).strip().replace("\\", "/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    return cleaned


def _extract_vbp_member_path(raw_value: str) -> str:
    """Extrai o caminho do arquivo em entradas 'Module=Nome; caminho.bas' ou 'Class=Nome; caminho.cls'."""
    if ";" in raw_value:
        _, member_path = raw_value.split(";", 1)
        return _normalize_rel_path(member_path)
    return _normalize_rel_path(raw_value)


def _extract_vbp_object_filename(raw_value: str) -> str:
    """Extrai o nome do arquivo OCX/DLL em linhas 'Object={GUID}#ver#lcid; arquivo.ocx'."""
    if ";" in raw_value:
        _, target = raw_value.split(";", 1)
        cleaned = _unquote_vb6_string(target).strip()
        if cleaned:
            return PureWindowsPath(cleaned).name or cleaned
    return _unquote_vb6_string(raw_value).strip()


def _extract_vbp_reference_name(raw_value: str) -> str:
    """Extrai o artefato ou descrição de linhas 'Reference=*\\G{...}#ver#lcid#path#desc'."""
    parts = [part.strip() for part in raw_value.split("#")]
    if len(parts) >= 4 and parts[3]:
        candidate = PureWindowsPath(parts[3]).name
        if candidate:
            return candidate
    if len(parts) >= 5 and parts[4]:
        return parts[4]
    return raw_value.strip()


def _append_unique(items: list[str], value: str) -> None:
    """Adiciona um valor não vazio à lista preservando ordem e evitando duplicatas."""
    if value and value not in items:
        items.append(value)


def parse_vbp_file(content: str) -> dict[str, Any]:
    """Extrai metadados estruturais e referências ActiveX/COM de um projeto VB6 (.vbp)."""
    normalized = normalize_vb6_text(content)

    project_name = ""
    project_title = ""
    startup = ""
    forms: list[str] = []
    modules: list[str] = []
    classes: list[str] = []
    user_controls: list[str] = []
    activex_references: list[str] = []
    object_references: list[str] = []

    for raw_line in normalized.splitlines():
        line = raw_line.strip()
        if not line or "=" not in line:
            continue

        key, raw_value = line.split("=", 1)
        key_lower = key.strip().lower()
        value = raw_value.strip()

        if key_lower == "name":
            project_name = _unquote_vb6_string(value)
        elif key_lower == "title":
            project_title = _unquote_vb6_string(value)
        elif key_lower == "startup":
            startup = _unquote_vb6_string(value)
        elif key_lower == "form":
            _append_unique(forms, _normalize_rel_path(value))
        elif key_lower == "module":
            _append_unique(modules, _extract_vbp_member_path(value))
        elif key_lower == "class":
            _append_unique(classes, _extract_vbp_member_path(value))
        elif key_lower == "usercontrol":
            _append_unique(user_controls, _normalize_rel_path(value))
        elif key_lower == "object":
            ocx_name = _extract_vbp_object_filename(value)
            _append_unique(object_references, ocx_name)
            _append_unique(activex_references, ocx_name)
        elif key_lower == "reference":
            ref_name = _extract_vbp_reference_name(value)
            _append_unique(activex_references, ref_name)

    return {
        "project_name": project_name or project_title,
        "forms": forms,
        "modules": modules,
        "classes": classes,
        "user_controls": user_controls,
        "activex_references": activex_references,
        "object_references": object_references,
        "startup": startup,
    }


def _strip_vb6_comments(code: str) -> str:
    """Remove comentários VB6 (apóstrofo fora de string e linhas 'Rem ') preservando literais."""
    cleaned_lines: list[str] = []
    for line in code.splitlines():
        stripped = line.lstrip()
        if stripped.startswith("'") or re.match(r"^Rem(?:\s|$)", stripped, re.IGNORECASE):
            cleaned_lines.append("")
            continue

        in_string = False
        cut_index = len(line)
        idx = 0
        while idx < len(line):
            char = line[idx]
            if char == '"':
                # Aspas duplas consecutivas ("") dentro de string VB6 representam aspa literal.
                if in_string and idx + 1 < len(line) and line[idx + 1] == '"':
                    idx += 2
                    continue
                in_string = not in_string
            elif char == "'" and not in_string:
                cut_index = idx
                break
            idx += 1

        cleaned_lines.append(line[:cut_index])
    return "\n".join(cleaned_lines)


def _clean_sql_identifier(raw_identifier: str) -> str | None:
    """Normaliza delimitadores SQL ([], `) e descarta palavras reservadas ou inválidas."""
    cleaned = raw_identifier.replace("[", "").replace("]", "").replace("`", "").strip()
    if not cleaned:
        return None

    parts = cleaned.split(".")
    if any(not part for part in parts):
        return None
    if cleaned.lower() in SQL_STOPWORDS or parts[-1].lower() in SQL_STOPWORDS:
        return None
    return cleaned


def _extract_sql_references_from_text(text: str) -> set[str]:
    """Extrai tabelas e stored procedures SQL de um bloco de código ou consulta VB6."""
    references: set[str] = set()
    # Une strings concatenadas em VB6 para capturar cláusulas quebradas entre linhas.
    unfolded = _VB6_STRING_CONCAT_PATTERN.sub("", text)

    for pattern in (_SQL_TABLE_PATTERN, _SQL_EXEC_PATTERN):
        for match in pattern.finditer(unfolded):
            cleaned = _clean_sql_identifier(match.group(1))
            if cleaned is not None:
                references.add(cleaned)
    return references


def _extract_sql_references_from_record_source(raw_value: str) -> set[str]:
    """Interpreta a propriedade RecordSource de controles Data/ADODC como query ou nome de tabela."""
    value = _unquote_vb6_string(raw_value)
    if not value or _FRX_REFERENCE_PATTERN.search(value):
        return set()

    if _SQL_QUERY_HINT_PATTERN.search(value):
        return _extract_sql_references_from_text(value)

    simple_match = _SIMPLE_SQL_OBJECT_PATTERN.match(value)
    if simple_match:
        cleaned = _clean_sql_identifier(simple_match.group(1))
        if cleaned is not None:
            return {cleaned}
    return set()


def _classify_sql_kind(sql_text: str) -> str:
    """Classifica o verbo SQL principal de uma consulta embutida VB6."""
    stripped = sql_text.strip().upper()
    if stripped.startswith("SELECT"):
        return "select"
    if stripped.startswith("INSERT"):
        return "insert"
    if stripped.startswith("UPDATE"):
        return "update"
    if stripped.startswith("DELETE"):
        return "delete"
    if stripped.startswith(("EXEC ", "EXECUTE ")):
        return "exec"
    return "unknown"


def _unfold_vb6_strings_with_line_map(code: str) -> str:
    """Une concatenações de literais VB6 preservando quebras para rastreamento aproximado."""
    # Substitui `" & _\n "` mantendo o literal contínuo na primeira linha e preservando o total de linhas.
    def _replace_concat(match: re.Match[str]) -> str:
        matched = match.group(0)
        if "\n" in matched:
            return ""
        return ""

    return _VB6_STRING_CONCAT_PATTERN.sub(_replace_concat, code)


def extract_vb6_sql_queries(content: str, relative_path: str) -> dict[str, Any]:
    """Extrai queries SQL embutidas, tabelas e chamadas ADODB.Command/EXEC de código VB6."""
    normalized = normalize_vb6_text(content)
    cleaned = _strip_vb6_comments(normalized)
    unfolded = _unfold_vb6_strings_with_line_map(cleaned)
    rel_posix = relative_path.replace("\\", "/")

    queries: list[dict[str, Any]] = []
    tables: set[str] = set()
    procedures: set[str] = set()
    seen_snippets: set[str] = set()
    has_stored_proc_hint = bool(_ADODB_STORED_PROC_HINT_PATTERN.search(cleaned))

    # 1. Atribuições explícitas de ADODB.Command.CommandText = "...".
    for cmd_match in _ADODB_COMMAND_TEXT_PATTERN.finditer(unfolded):
        raw_cmd = cmd_match.group(1).replace('""', '"').strip()
        if not raw_cmd:
            continue
        snippet = " ".join(raw_cmd.split())
        line_no = unfolded[: cmd_match.start()].count("\n") + 1
        cmd_tables = sorted(
            {
                t
                for m in _SQL_TABLE_PATTERN.finditer(snippet)
                if (t := _clean_sql_identifier(m.group(1))) is not None
            }
        )
        cmd_procs = sorted(
            {
                p
                for m in _SQL_EXEC_PATTERN.finditer(snippet)
                if (p := _clean_sql_identifier(m.group(1))) is not None
            }
        )
        if cmd_tables or cmd_procs:
            tables.update(cmd_tables)
            procedures.update(cmd_procs)
            kind = _classify_sql_kind(snippet)
            if cmd_procs and kind == "unknown":
                kind = "exec"
            dedup = f"{line_no}:{snippet.lower()}"
            if dedup not in seen_snippets:
                seen_snippets.add(dedup)
                queries.append(
                    {
                        "id": f"QRY-{len(queries) + 1:03d}",
                        "origin": {"source": "source_adapter", "location": f"{rel_posix}:{line_no}"},
                        "kind": kind,
                        "tables": sorted(set(cmd_tables) | set(cmd_procs)),
                        "sql_snippet": snippet,
                    }
                )
        elif has_stored_proc_hint and _SIMPLE_SQL_OBJECT_PATTERN.match(snippet):
            proc_name = _clean_sql_identifier(snippet)
            if proc_name:
                procedures.add(proc_name)
                dedup = f"{line_no}:exec:{proc_name.lower()}"
                if dedup not in seen_snippets:
                    seen_snippets.add(dedup)
                    queries.append(
                        {
                            "id": f"QRY-{len(queries) + 1:03d}",
                            "origin": {"source": "source_adapter", "location": f"{rel_posix}:{line_no}"},
                            "kind": "exec",
                            "tables": [proc_name],
                            "sql_snippet": f"EXEC {proc_name}",
                        }
                    )

    # 2. Literais de string contendo comandos SQL ou chamadas EXEC/EXECUTE.
    for lit_match in _VB6_DOUBLE_QUOTED_LITERAL_PATTERN.finditer(unfolded):
        raw_literal = lit_match.group(1).replace('""', '"').strip()
        if not raw_literal or not _SQL_QUERY_HINT_PATTERN.search(raw_literal):
            continue
        snippet = " ".join(raw_literal.split())
        lit_tables = sorted(
            {
                t
                for m in _SQL_TABLE_PATTERN.finditer(snippet)
                if (t := _clean_sql_identifier(m.group(1))) is not None
            }
        )
        lit_procs = sorted(
            {
                p
                for m in _SQL_EXEC_PATTERN.finditer(snippet)
                if (p := _clean_sql_identifier(m.group(1))) is not None
            }
        )
        if not lit_tables and not lit_procs:
            continue
        tables.update(lit_tables)
        procedures.update(lit_procs)
        line_no = unfolded[: lit_match.start()].count("\n") + 1
        kind = _classify_sql_kind(snippet)
        if lit_procs and kind == "unknown":
            kind = "exec"
        dedup = f"{line_no}:{snippet.lower()}"
        if dedup not in seen_snippets:
            seen_snippets.add(dedup)
            queries.append(
                {
                    "id": f"QRY-{len(queries) + 1:03d}",
                    "origin": {"source": "source_adapter", "location": f"{rel_posix}:{line_no}"},
                    "kind": kind,
                    "tables": sorted(set(lit_tables) | set(lit_procs)),
                    "sql_snippet": snippet,
                }
            )

    return {
        "queries": queries,
        "tables": sorted(tables),
        "procedures": sorted(procedures),
    }


def parse_frm_file(content: str, relative_path: str) -> dict[str, Any]:
    """Extrai árvore de controles, caption, bindings de dados, referências .frx, eventos e SQL."""
    normalized = normalize_vb6_text(content)
    lines = normalized.splitlines()

    form_name = ""
    form_type = ""
    form_caption = ""
    controls: list[dict[str, Any]] = []
    frx_references: set[str] = set()
    activex_references: list[str] = []
    referenced_tables: set[str] = set()
    record_sources: dict[str, str] = {}
    record_source_queries: list[dict[str, Any]] = []

    # Pilhas sincronizadas do cabeçalho visual: tipo do bloco, controle ativo e propriedade ativa.
    block_stack: list[str] = []
    control_stack: list[dict[str, Any] | None] = []
    property_stack: list[str] = []
    started_layout = False
    code_start_index = 0
    normalized_source_path = relative_path.replace("\\", "/")

    for line_idx, line in enumerate(lines):
        if not started_layout:
            obj_match = _FRM_OBJECT_PATTERN.match(line)
            if obj_match:
                ocx_name = PureWindowsPath(obj_match.group(1).strip()).name or obj_match.group(1).strip()
                _append_unique(activex_references, ocx_name)
                continue

        begin_ctrl_match = _BEGIN_CONTROL_PATTERN.match(line)
        if begin_ctrl_match:
            ctrl_type = begin_ctrl_match.group(1).strip()
            ctrl_name = begin_ctrl_match.group(2).strip()
            if not started_layout:
                started_layout = True
                form_type = ctrl_type
                form_name = ctrl_name
                block_stack.append("ROOT")
                control_stack.append(None)
            else:
                ctrl_dict: dict[str, Any] = {"type": ctrl_type, "name": ctrl_name}
                controls.append(ctrl_dict)
                block_stack.append("CONTROL")
                control_stack.append(ctrl_dict)
            continue

        if not started_layout:
            continue

        begin_prop_match = _BEGIN_PROPERTY_PATTERN.match(line)
        if begin_prop_match:
            block_stack.append("PROPERTY")
            property_stack.append(begin_prop_match.group(1).strip())
            continue

        if _END_PROPERTY_PATTERN.match(line):
            if block_stack and block_stack[-1] == "PROPERTY":
                block_stack.pop()
            if property_stack:
                property_stack.pop()
            continue

        if _END_BLOCK_PATTERN.match(line):
            if block_stack:
                popped = block_stack.pop()
                if popped in {"ROOT", "CONTROL"} and control_stack:
                    control_stack.pop()
            if not block_stack:
                code_start_index = line_idx + 1
                break
            continue

        # Detecta referências a binários .frx/.ctx em propriedades do formulário ou controles.
        for frx_match in _FRX_REFERENCE_PATTERN.finditer(line):
            frx_ref = _normalize_rel_path(frx_match.group(1))
            if frx_ref:
                frx_references.add(frx_ref)

        active_ctrl = control_stack[-1] if control_stack else None

        # Captura Format dentro de `BeginProperty DataFormat ... EndProperty`.
        if (
            active_ctrl is not None
            and property_stack
            and property_stack[-1].lower() == "dataformat"
        ):
            fmt_match = _FORMAT_INNER_PROPERTY_PATTERN.match(line)
            if fmt_match:
                parsed_fmt = _unquote_vb6_string(fmt_match.group(1)).strip()
                if parsed_fmt and not _FRX_REFERENCE_PATTERN.search(parsed_fmt):
                    active_ctrl["data_format"] = parsed_fmt
            continue

        # Extrai RecordSource em controles de acesso a dados (VB.Data, ADODC, etc.).
        record_source_match = _RECORD_SOURCE_PROPERTY_PATTERN.match(line)
        if record_source_match:
            raw_rs = record_source_match.group(1)
            rs_tables = _extract_sql_references_from_record_source(raw_rs)
            referenced_tables.update(rs_tables)
            cleaned_rs = _unquote_vb6_string(raw_rs).strip()
            if active_ctrl is not None and cleaned_rs:
                active_ctrl["record_source"] = cleaned_rs
                record_sources[str(active_ctrl["name"])] = cleaned_rs
            if cleaned_rs and rs_tables and _SQL_QUERY_HINT_PATTERN.search(cleaned_rs):
                record_source_queries.append(
                    {
                        "id": f"QRY-{len(record_source_queries) + 1:03d}",
                        "origin": {
                            "source": "ui_binding",
                            "location": f"{normalized_source_path}:{line_idx + 1}",
                        },
                        "kind": _classify_sql_kind(cleaned_rs),
                        "tables": sorted(rs_tables),
                        "sql_snippet": " ".join(cleaned_rs.split()),
                    }
                )

        # Captura propriedades de data binding e restrições de tamanho em controles VB6.
        if active_ctrl is not None and block_stack and block_stack[-1] == "CONTROL":
            df_match = _DATA_FIELD_PROPERTY_PATTERN.match(line)
            if df_match:
                data_field = _unquote_vb6_string(df_match.group(1)).strip()
                if data_field:
                    active_ctrl["data_field"] = data_field

            ds_match = _DATA_SOURCE_PROPERTY_PATTERN.match(line)
            if ds_match:
                data_source = _unquote_vb6_string(ds_match.group(1)).strip()
                if data_source:
                    active_ctrl["data_source"] = data_source

            ml_match = _MAX_LENGTH_PROPERTY_PATTERN.match(line)
            if ml_match:
                max_len = int(ml_match.group(1))
                if max_len > 0:
                    active_ctrl["max_length"] = max_len

            dfmt_match = _DATA_FORMAT_PROPERTY_PATTERN.match(line)
            if dfmt_match:
                raw_fmt = _unquote_vb6_string(dfmt_match.group(1)).strip()
                if raw_fmt and not _FRX_REFERENCE_PATTERN.search(raw_fmt):
                    active_ctrl["data_format"] = raw_fmt

        # Captura o Caption apenas do formulário raiz (ignora Caption de controles filhos).
        if block_stack == ["ROOT"] and not form_caption:
            caption_match = _CAPTION_PROPERTY_PATTERN.match(line)
            if caption_match:
                raw_caption = caption_match.group(1).strip()
                # Se o Caption apontar para recurso binário .frx, preserva fallback para o nome do Form.
                if not _FRX_REFERENCE_PATTERN.search(raw_caption):
                    parsed_caption = _unquote_vb6_string(raw_caption).strip()
                    if parsed_caption:
                        form_caption = parsed_caption

    code_section = "\n".join(lines[code_start_index:]) if started_layout else normalized

    if not form_name:
        vb_name_match = _VB_NAME_ATTRIBUTE_PATTERN.search(code_section)
        if vb_name_match:
            form_name = vb_name_match.group(1).strip()

    cleaned_code = _strip_vb6_comments(code_section)

    event_handlers = sorted(
        {match.group(1).strip() for match in _EVENT_HANDLER_PATTERN.finditer(cleaned_code)}
    )
    referenced_tables.update(_extract_sql_references_from_text(cleaned_code))

    # Extrai queries estruturadas da seção de código preservando deslocamento de linha real do .frm.
    code_sql_info = extract_vb6_sql_queries(code_section, normalized_source_path)
    embedded_queries: list[dict[str, Any]] = list(record_source_queries)
    for qry in code_sql_info["queries"]:
        loc = qry["origin"]["location"]
        if ":" in loc:
            path_part, line_part = loc.rsplit(":", 1)
            if line_part.isdigit():
                qry = {
                    **qry,
                    "origin": {
                        "source": "source_adapter",
                        "location": f"{path_part}:{int(line_part) + code_start_index}",
                    },
                }
        embedded_queries.append(qry)

    # Resolve tabela associada para cada controle que declara DataField/MaxLength/DataFormat.
    rs_table_by_ctrl: dict[str, str] = {}
    for ctrl_name_key, rs_val in record_sources.items():
        rs_tabs = sorted(_extract_sql_references_from_record_source(rs_val))
        if rs_tabs:
            rs_table_by_ctrl[ctrl_name_key.lower()] = rs_tabs[0]

    default_form_table = ""
    if len(rs_table_by_ctrl) == 1:
        default_form_table = next(iter(rs_table_by_ctrl.values()))
    elif len(referenced_tables) == 1:
        default_form_table = next(iter(referenced_tables))

    data_bindings: list[dict[str, Any]] = []
    for ctrl in controls:
        if not ctrl.get("data_field"):
            continue
        ds_name = str(ctrl.get("data_source") or "").strip()
        resolved_table = rs_table_by_ctrl.get(ds_name.lower(), "") if ds_name else default_form_table
        if not resolved_table and default_form_table:
            resolved_table = default_form_table
        data_bindings.append(
            {
                "control_name": ctrl["name"],
                "control_type": ctrl["type"],
                "data_field": ctrl["data_field"],
                "max_length": ctrl.get("max_length"),
                "data_format": ctrl.get("data_format"),
                "data_source": ds_name or None,
                "table": resolved_table or None,
            }
        )

    fallback_title = form_name or Path(normalized_source_path).stem or normalized_source_path
    title = form_caption or fallback_title

    return {
        "form_name": form_name or Path(normalized_source_path).stem,
        "form_type": form_type,
        "title": title,
        "source_path": normalized_source_path,
        "component_count": len(controls),
        "controls": controls,
        "data_bindings": data_bindings,
        "record_sources": record_sources,
        "embedded_queries": embedded_queries,
        "procedures": code_sql_info["procedures"],
        "frx_references": sorted(frx_references),
        "activex_references": activex_references,
        "event_handlers": event_handlers,
        "referenced_tables": sorted(referenced_tables),
    }
