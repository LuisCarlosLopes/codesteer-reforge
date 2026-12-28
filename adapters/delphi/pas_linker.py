"""Parser determinístico de units .pas e vinculador TForm (.dfm/.fmx) <-> .pas."""

from __future__ import annotations

import re
from typing import Any

from adapters.delphi.dfm_parser import (
    DfmObject,
    decode_delphi_string_literal,
    extract_sql_tables,
)

# Expressões regulares para estrutura de units Pascal/Delphi após remoção de comentários.
_UNIT_NAME_RE: re.Pattern[str] = re.compile(
    r"\b(?:unit|program|library|package)\s+([A-Za-z_][A-Za-z0-9_.]*)\s*;",
    re.IGNORECASE,
)
_CLASS_DECL_RE: re.Pattern[str] = re.compile(
    r"\b([A-Za-z_][A-Za-z0-9_]*)\s*=\s*class\s*(?:\(\s*([^)]+?)\s*\))?",
    re.IGNORECASE,
)
_CLASS_METHOD_DECL_RE: re.Pattern[str] = re.compile(
    r"\b(procedure|function|constructor|destructor)\s+([A-Za-z_][A-Za-z0-9_]*)\s*"
    r"(?:\([^;]*\))?\s*(?::\s*[A-Za-z0-9_.<>]+)?\s*;",
    re.IGNORECASE,
)
_IMPL_METHOD_RE: re.Pattern[str] = re.compile(
    r"\b(procedure|function|constructor|destructor)\s+"
    r"([A-Za-z_][A-Za-z0-9_]*)\.([A-Za-z_][A-Za-z0-9_]*)\s*"
    r"(\([^;]*\))?\s*(?::\s*([A-Za-z0-9_.<>]+))?\s*;",
    re.IGNORECASE,
)
_SQL_ADD_CALL_RE: re.Pattern[str] = re.compile(
    r"\.\s*(?:Add|Append)\s*\(\s*((?:(?:'(?:''|[^'])*'|#\$[0-9A-Fa-f]+|#[0-9]+)(?:\s*\+\s*)?)+)\s*\)",
    re.IGNORECASE,
)
_CONCAT_STRING_EXPR_RE: re.Pattern[str] = re.compile(
    r"(?:'(?:''|[^'])*'|#\$[0-9A-Fa-f]+|#[0-9]+)"
    r"(?:\s*\+\s*(?:'(?:''|[^'])*'|#\$[0-9A-Fa-f]+|#[0-9]+))*",
    re.DOTALL,
)

# Sufixos típicos de handlers de evento Delphi atribuídos dinamicamente em código .pas.
_DYNAMIC_HANDLER_SUFFIXES: tuple[str, ...] = (
    "click",
    "dblclick",
    "exit",
    "enter",
    "change",
    "keydown",
    "keypress",
    "keyup",
    "create",
    "destroy",
    "show",
    "close",
    "closequery",
    "activate",
    "beforepost",
    "afterpost",
    "beforedelete",
    "afterdelete",
    "beforeopen",
    "afteropen",
    "beforeinsert",
    "afterinsert",
    "beforeedit",
    "afteredit",
    "afterscroll",
    "validate",
    "execute",
)


def _strip_pascal_comments(source: str) -> str:
    """Remove comentários Pascal (//, { }, (* *)) sem corromper literais de string '...'."""
    out: list[str] = []
    n = len(source)
    i = 0
    in_string = False

    while i < n:
        ch = source[i]
        nxt = source[i + 1] if i + 1 < n else ""

        if in_string:
            out.append(ch)
            if ch == "'":
                if nxt == "'":
                    out.append(nxt)
                    i += 2
                    continue
                in_string = False
            i += 1
            continue

        if ch == "'":
            in_string = True
            out.append(ch)
            i += 1
            continue

        # Comentário de linha: // ...
        if ch == "/" and nxt == "/":
            i += 2
            while i < n and source[i] not in ("\r", "\n"):
                i += 1
            continue

        # Comentário de bloco em chaves: { ... }
        if ch == "{":
            i += 1
            while i < n and source[i] != "}":
                if source[i] == "\n":
                    out.append("\n")
                i += 1
            if i < n:
                i += 1
            out.append(" ")
            continue

        # Comentário de bloco clássico: (* ... *)
        if ch == "(" and nxt == "*":
            i += 2
            while i < n - 1 and not (source[i] == "*" and source[i + 1] == ")"):
                if source[i] == "\n":
                    out.append("\n")
                i += 1
            if i < n - 1:
                i += 2
            out.append(" ")
            continue

        out.append(ch)
        i += 1

    return "".join(out)


def _split_interface_and_implementation(cleaned_code: str) -> tuple[str, str]:
    """Separa a seção interface da seção implementation em uma unit Delphi."""
    impl_match = re.search(r"\bimplementation\b", cleaned_code, re.IGNORECASE)
    if impl_match is None:
        return cleaned_code, ""
    return cleaned_code[: impl_match.start()], cleaned_code[impl_match.end() :]


def _extract_class_declarations(interface_section: str) -> list[dict[str, Any]]:
    """Extrai classes declaradas na seção interface e os métodos declarados dentro delas."""
    classes: list[dict[str, Any]] = []
    matches = list(_CLASS_DECL_RE.finditer(interface_section))

    for idx, match in enumerate(matches):
        class_name = match.group(1)
        parent_raw = (match.group(2) or "").strip()
        # Ignora forward declarations como 'TfrmPedidos = class;' sem corpo.
        after_header = interface_section[match.end() :].lstrip()
        if after_header.startswith(";"):
            continue

        # Delimita o corpo até o 'end;' correspondente ou início da próxima classe.
        next_start = matches[idx + 1].start() if idx + 1 < len(matches) else len(interface_section)
        segment = interface_section[match.end() : next_start]
        end_match = re.search(r"\bend\s*;", segment, re.IGNORECASE)
        body = segment[: end_match.start()] if end_match else segment

        declared_methods: list[dict[str, str]] = []
        seen_lower: set[str] = set()
        for m_match in _CLASS_METHOD_DECL_RE.finditer(body):
            kind = m_match.group(1).lower()
            method_name = m_match.group(2)
            if method_name.lower() not in seen_lower:
                seen_lower.add(method_name.lower())
                declared_methods.append(
                    {
                        "name": method_name,
                        "kind": kind,
                        "signature": " ".join(m_match.group(0).split()),
                    }
                )

        parent_class = parent_raw.split(",")[0].strip() if parent_raw else ""
        classes.append(
            {
                "name": class_name,
                "parent": parent_class,
                "declared_methods": declared_methods,
            }
        )

    return classes


_SQL_STATEMENT_HINT_RE: re.Pattern[str] = re.compile(
    r"\b(?:SELECT|INSERT\s+INTO|UPDATE\s+\w+\s+SET|DELETE\s+FROM|EXEC(?:UTE)?)\b",
    re.IGNORECASE,
)


def _extract_pas_sql_fragments(cleaned_code: str) -> list[dict[str, Any]]:
    """Extrai fragmentos SQL completos (com linha e tabelas) de literais e blocos SQL.Add no .pas."""
    fragments: list[dict[str, Any]] = []
    seen: set[str] = set()

    # 1. Blocos contíguos de chamadas `.Add('...')` / `.Append('...')`.
    lines = cleaned_code.splitlines()
    block_lines: list[str] = []
    block_start_line = 0

    def _flush_add_block() -> None:
        nonlocal block_lines, block_start_line
        if not block_lines:
            return
        combined = " ".join(" ".join(block_lines).split())
        tables = extract_sql_tables(combined)
        if tables and _SQL_STATEMENT_HINT_RE.search(combined):
            key = combined.lower()
            if key not in seen:
                seen.add(key)
                fragments.append(
                    {
                        "line": block_start_line,
                        "sql": combined,
                        "tables": tables,
                    }
                )
        block_lines = []
        block_start_line = 0

    for idx, line in enumerate(lines, start=1):
        add_match = _SQL_ADD_CALL_RE.search(line)
        if add_match:
            decoded = decode_delphi_string_literal(add_match.group(1)).strip()
            if decoded:
                if not block_lines:
                    block_start_line = idx
                block_lines.append(decoded)
        else:
            _flush_add_block()
    _flush_add_block()

    # 2. Expressões literais simples ou concatenadas (`'SELECT ...' + 'FROM ...'`).
    for expr_match in _CONCAT_STRING_EXPR_RE.finditer(cleaned_code):
        decoded = decode_delphi_string_literal(expr_match.group(0)).strip()
        if not decoded or not _SQL_STATEMENT_HINT_RE.search(decoded):
            continue
        snippet = " ".join(decoded.split())
        tables = extract_sql_tables(snippet)
        if not tables:
            continue
        key = snippet.lower()
        # Evita duplicar uma linha já incorporada em um bloco `.SQL.Add(...)` maior.
        if key in seen or any(key in existing for existing in seen):
            continue
        seen.add(key)
        line_no = cleaned_code[: expr_match.start()].count("\n") + 1
        fragments.append(
            {
                "line": line_no,
                "sql": snippet,
                "tables": tables,
            }
        )

    return fragments


def _extract_pas_sql_tables(cleaned_code: str) -> list[str]:
    """Extrai referências a tabelas e procedures SQL em literais de string do .pas."""
    tables: set[str] = set()

    # 1. Expressões literais completas (incluindo concatenações 'SELECT ...' + 'FROM ...').
    all_literals: list[str] = []
    for expr_match in _CONCAT_STRING_EXPR_RE.finditer(cleaned_code):
        decoded = decode_delphi_string_literal(expr_match.group(0))
        if decoded:
            all_literals.append(decoded)
            tables.update(extract_sql_tables(decoded))

    # 2. Chamadas consecutivas SQL.Add('...') frequentemente quebram FROM e nome da tabela em linhas distintas.
    add_lines: list[str] = []
    for add_match in _SQL_ADD_CALL_RE.finditer(cleaned_code):
        decoded = decode_delphi_string_literal(add_match.group(1))
        if decoded:
            add_lines.append(decoded)
    if add_lines:
        tables.update(extract_sql_tables("\n".join(add_lines)))

    return sorted(tables)


def parse_pas_unit(content: str) -> dict[str, Any]:
    """Analisa deterministicamente um arquivo .pas Delphi extraindo unit, classes, métodos e tabelas SQL."""
    cleaned = _strip_pascal_comments(content.lstrip("\ufeff"))
    unit_match = _UNIT_NAME_RE.search(cleaned)
    unit_name = unit_match.group(1) if unit_match else None

    interface_sec, impl_sec = _split_interface_and_implementation(cleaned)
    classes = _extract_class_declarations(interface_sec)

    # Analisa métodos implementados na seção implementation (ou no arquivo todo se não houver implementation).
    search_impl = impl_sec if impl_sec else cleaned
    implemented_methods: list[dict[str, str]] = []
    methods_by_class: dict[str, list[str]] = {}

    for cls in classes:
        cls_name = cls["name"]
        methods_by_class.setdefault(cls_name, [])
        for decl in cls["declared_methods"]:
            if decl["name"] not in methods_by_class[cls_name]:
                methods_by_class[cls_name].append(decl["name"])

    for match in _IMPL_METHOD_RE.finditer(search_impl):
        kind = match.group(1).lower()
        class_name = match.group(2)
        method_name = match.group(3)
        signature = " ".join(match.group(0).split())
        implemented_methods.append(
            {
                "class_name": class_name,
                "name": method_name,
                "kind": kind,
                "signature": signature,
            }
        )
        # Reaproveita o nome canônico da classe ignorando diferença de maiúsculas/minúsculas.
        canonical_cls = next(
            (existing for existing in methods_by_class if existing.lower() == class_name.lower()),
            class_name,
        )
        methods_by_class.setdefault(canonical_cls, [])
        if not any(m.lower() == method_name.lower() for m in methods_by_class[canonical_cls]):
            methods_by_class[canonical_cls].append(method_name)

    referenced_tables = _extract_pas_sql_tables(cleaned)
    sql_fragments = _extract_pas_sql_fragments(cleaned)

    return {
        "unit_name": unit_name,
        "classes": classes,
        "implemented_methods": implemented_methods,
        "methods_by_class": methods_by_class,
        "referenced_tables": referenced_tables,
        "sql_fragments": sql_fragments,
    }


def _build_pas_method_index(
    pas_info: dict[str, Any] | None,
    target_class: str,
) -> tuple[dict[str, dict[str, str]], dict[str, dict[str, str]]]:
    """Constrói índices case-insensitive dos métodos da classe alvo e de todas as classes do .pas."""
    target_index: dict[str, dict[str, str]] = {}
    global_index: dict[str, dict[str, str]] = {}

    if not pas_info:
        return target_index, global_index

    target_lower = target_class.lower()

    # Primeiro indexa declarações na interface (assinaturas de fallback).
    for cls in pas_info.get("classes", []):
        cls_name = cls.get("name", "")
        is_target = cls_name.lower() == target_lower
        for decl in cls.get("declared_methods", []):
            entry = {
                "class_name": cls_name,
                "name": decl["name"],
                "kind": decl.get("kind", "procedure"),
                "signature": decl.get("signature", ""),
            }
            key = decl["name"].lower()
            global_index.setdefault(key, entry)
            if is_target:
                target_index.setdefault(key, entry)

    # Sobrescreve com métodos efetivamente implementados (contêm assinatura qualificada completa).
    for impl in pas_info.get("implemented_methods", []):
        key = impl["name"].lower()
        global_index[key] = impl
        if impl["class_name"].lower() == target_lower:
            target_index[key] = impl

    return target_index, global_index


def link_dfm_and_pas(
    dfm_obj: DfmObject,
    pas_info: dict[str, Any] | None,
) -> dict[str, Any]:
    """Combina a árvore de componentes do .dfm/.fmx com os métodos e SQL extraídos do .pas."""
    target_index, global_index = _build_pas_method_index(pas_info, dfm_obj.class_name)

    dfm_handlers = dfm_obj.extract_event_handlers()
    linked_handlers: list[dict[str, Any]] = []
    unresolved_handlers: list[str] = []
    event_handler_labels: set[str] = set()
    referenced_handler_names_lower: set[str] = set()

    for component_name, event_prop, handler_name in dfm_handlers:
        handler_lower = handler_name.lower()
        referenced_handler_names_lower.add(handler_lower)

        matched_method = target_index.get(handler_lower) or global_index.get(handler_lower)
        resolved = matched_method is not None
        canonical_handler = matched_method["name"] if matched_method else handler_name

        linked_handlers.append(
            {
                "component": component_name,
                "event": event_prop,
                "handler": canonical_handler,
                "resolved_in_pas": resolved,
                "method_kind": matched_method["kind"] if matched_method else None,
                "signature": matched_method["signature"] if matched_method else None,
            }
        )
        event_handler_labels.add(f"{component_name}.{event_prop} -> {canonical_handler}")

        if not resolved and handler_name not in unresolved_handlers:
            unresolved_handlers.append(handler_name)

    # Captura handlers de evento implementados na classe do form no .pas (ex.: ligados dinamicamente).
    for method_lower, method_info in target_index.items():
        if method_lower in referenced_handler_names_lower:
            continue
        if any(method_lower.endswith(suffix) for suffix in _DYNAMIC_HANDLER_SUFFIXES):
            event_handler_labels.add(f"{method_info['class_name']}.{method_info['name']}")

    # Une tabelas SQL do .dfm e do .pas sem duplicatas (deduplicação determinística).
    merged_tables: dict[str, str] = {}
    for table in dfm_obj.extract_referenced_tables():
        merged_tables.setdefault(table.lower(), table)
    if pas_info:
        for table in pas_info.get("referenced_tables", []):
            merged_tables.setdefault(table.lower(), table)

    # Ativa extract_sql_fragments() do DFM e mescla com fragmentos SQL da unit .pas.
    sql_fragments: list[str] = list(dfm_obj.extract_sql_fragments())
    if pas_info:
        for frag in pas_info.get("sql_fragments", []):
            sql_text = str(frag.get("sql") or "").strip()
            if sql_text and sql_text not in sql_fragments:
                sql_fragments.append(sql_text)

    persistent_fields = dfm_obj.extract_persistent_fields()
    title = dfm_obj.caption.strip() or dfm_obj.name.strip() or dfm_obj.class_name.strip()

    return {
        "form_name": dfm_obj.name,
        "form_class": dfm_obj.class_name,
        "unit_name": pas_info.get("unit_name") if pas_info else None,
        "title": title,
        "component_count": dfm_obj.component_count,
        "linked_handlers": linked_handlers,
        "unresolved_handlers": sorted(unresolved_handlers),
        "event_handlers": sorted(event_handler_labels),
        "referenced_tables": sorted(merged_tables.values()),
        "sql_fragments": sql_fragments,
        "persistent_fields": persistent_fields,
    }
