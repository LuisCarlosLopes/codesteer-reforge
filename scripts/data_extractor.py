"""Extrator determinístico de banco de dados legado (As-Is) e gerador DDL/docs alvo (To-Be).

Opera 100% em Python puro (Linux, Windows e macOS), em modo estritamente read-only sobre
o repositório legado, sem dependências externas fora da biblioteca padrão do Python.
"""

from __future__ import annotations

import argparse
import heapq
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

# Permite execução direta via `python scripts/data_extractor.py` sem alterar PYTHONPATH.
if __package__ in {None, ""}:
    _ROOT_DIR = Path(__file__).resolve().parent.parent
    if str(_ROOT_DIR) not in sys.path:
        sys.path.insert(0, str(_ROOT_DIR))

from scripts._platform import configure_utf8_stdio, resolve_user_path

# Limite máximo de tamanho de arquivo-fonte inspecionado (10 MiB) e amostra inicial anti-binário.
MAX_SOURCE_FILE_BYTES: int = 10 * 1024 * 1024
_BINARY_SNIFF_BYTES: int = 4096

# Diretórios ignorados durante a varredura estritamente read-only do repositório.
IGNORED_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        ".venv",
        "venv",
        "node_modules",
        ".reforge",
        ".code-index",
        "dist",
        "build",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".next",
        ".nuxt",
        "coverage",
    }
)

# Palavras reservadas SQL que nunca devem ser interpretadas como nomes de tabelas.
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
        "except",
        "intersect",
        "case",
        "when",
        "then",
        "else",
        "end",
        "begin",
        "declare",
        "return",
        "returns",
        "table",
        "view",
        "index",
        "procedure",
        "function",
        "trigger",
        "exists",
        "only",
        "using",
        "with",
        "recursive",
        "if",
        "for",
        "each",
        "row",
        "execute",
        "exec",
        "commit",
        "rollback",
        "constraint",
        "primary",
        "foreign",
        "unique",
        "check",
        "default",
        "references",
        "sp_executesql",
    }
)

# Identificador SQL opcionalmente delimitado por aspas duplas, backticks ou colchetes.
_IDENT_PART: str = r'(?:"[^"]+"|`[^`]+`|\[[^\]]+\]|[A-Za-z_][A-Za-z0-9_$]*)'
_QUALIFIED_IDENT: str = rf"(?:{_IDENT_PART}\.)?{_IDENT_PART}"

# Expressões regulares para detecção de instruções DDL SQL.
_CREATE_TABLE_RE: re.Pattern[str] = re.compile(
    rf"^\s*CREATE\s+(?:OR\s+REPLACE\s+)?(?:(?:GLOBAL|LOCAL)\s+)?"
    rf"(?:TEMP(?:ORARY)?\s+|UNLOGGED\s+)?TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?"
    rf"(?P<target>{_QUALIFIED_IDENT})\s*\(",
    re.IGNORECASE,
)
_ALTER_TABLE_RE: re.Pattern[str] = re.compile(
    rf"^\s*ALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:ONLY\s+)?(?P<target>{_QUALIFIED_IDENT})\s+(?P<body>.+)$",
    re.IGNORECASE | re.DOTALL,
)
_CREATE_INDEX_RE: re.Pattern[str] = re.compile(
    rf"^\s*CREATE\s+(?P<unique>UNIQUE\s+)?INDEX\s+(?:CONCURRENTLY\s+)?(?:IF\s+NOT\s+EXISTS\s+)?"
    rf"(?P<name>{_IDENT_PART})\s+ON\s+(?:ONLY\s+)?(?P<target>{_QUALIFIED_IDENT})"
    rf"(?:\s+USING\s+[A-Za-z_][A-Za-z0-9_]*)?\s*\((?P<cols>[^)]+)\)"
    rf"(?:\s+WHERE\s+(?P<where>.+))?\s*$",
    re.IGNORECASE | re.DOTALL,
)
_CREATE_VIEW_RE: re.Pattern[str] = re.compile(
    rf"^\s*CREATE\s+(?:OR\s+REPLACE\s+)?(?:TEMP(?:ORARY)?\s+)?(?P<mat>MATERIALIZED\s+)?VIEW\s+"
    rf"(?:IF\s+NOT\s+EXISTS\s+)?(?P<name>{_QUALIFIED_IDENT})"
    rf"(?:\s*\([^)]*\))?\s+AS\s+(?P<body>.+)$",
    re.IGNORECASE | re.DOTALL,
)
_CREATE_PROC_FUNC_RE: re.Pattern[str] = re.compile(
    rf"^\s*CREATE\s+(?:OR\s+REPLACE\s+)?(?:DEFINER\s*=\s*\S+\s+)?"
    rf"(?P<kind>PROCEDURE|PROC|FUNCTION)\s+(?:IF\s+NOT\s+EXISTS\s+)?"
    rf"(?P<name>{_QUALIFIED_IDENT})\s*(?P<rest>.*)$",
    re.IGNORECASE | re.DOTALL,
)
_CREATE_TRIGGER_RE: re.Pattern[str] = re.compile(
    rf"^\s*CREATE\s+(?:OR\s+REPLACE\s+)?(?:CONSTRAINT\s+)?TRIGGER\s+(?:IF\s+NOT\s+EXISTS\s+)?"
    rf"(?P<name>{_QUALIFIED_IDENT})\b(?P<rest>.*)$",
    re.IGNORECASE | re.DOTALL,
)
_TRIGGER_ON_TABLE_RE: re.Pattern[str] = re.compile(
    rf"\bON\s+(?P<target>{_QUALIFIED_IDENT})\b",
    re.IGNORECASE,
)

# Extração de tabelas lidas e escritas em queries e programáveis SQL.
_SQL_READ_TABLE_RE: re.Pattern[str] = re.compile(
    rf"\b(?:FROM|JOIN)\s+(?P<target>{_QUALIFIED_IDENT})",
    re.IGNORECASE,
)
_SQL_WRITE_TABLE_RE: re.Pattern[str] = re.compile(
    rf"\b(?:INSERT\s+(?:INTO\s+)?|UPDATE\s+(?:ONLY\s+)?|DELETE\s+FROM\s+|MERGE\s+INTO\s+)"
    rf"(?P<target>{_QUALIFIED_IDENT})",
    re.IGNORECASE,
)

# Expressões regulares para constraints inline e de nível de tabela.
_TABLE_CONSTRAINT_PREFIX_RE: re.Pattern[str] = re.compile(
    rf"^(?:CONSTRAINT\s+(?P<name>{_IDENT_PART})\s+)?"
    rf"(?P<kind>PRIMARY\s+KEY|FOREIGN\s+KEY|UNIQUE|CHECK|INDEX|KEY)\b(?P<rest>.*)$",
    re.IGNORECASE | re.DOTALL,
)
_FK_REFERENCES_RE: re.Pattern[str] = re.compile(
    rf"\bREFERENCES\s+(?P<ref_table>{_QUALIFIED_IDENT})"
    rf"(?:\s*\((?P<ref_cols>[^)]+)\))?"
    rf"(?P<actions>.*)",
    re.IGNORECASE | re.DOTALL,
)
_ON_DELETE_RE: re.Pattern[str] = re.compile(
    r"\bON\s+DELETE\s+(NO\s+ACTION|RESTRICT|CASCADE|SET\s+NULL|SET\s+DEFAULT)\b",
    re.IGNORECASE,
)
_ON_UPDATE_RE: re.Pattern[str] = re.compile(
    r"\bON\s+UPDATE\s+(NO\s+ACTION|RESTRICT|CASCADE|SET\s+NULL|SET\s+DEFAULT)\b",
    re.IGNORECASE,
)

# Expressões regulares para schemas Prisma.
_PRISMA_ENUM_RE: re.Pattern[str] = re.compile(
    r"^\s*enum\s+([A-Za-z_][A-Za-z0-9_]*)\s*\{([^}]*)\}",
    re.MULTILINE | re.DOTALL,
)
_PRISMA_MODEL_RE: re.Pattern[str] = re.compile(
    r"^\s*model\s+([A-Za-z_][A-Za-z0-9_]*)\s*\{([^}]*)\}",
    re.MULTILINE | re.DOTALL,
)
_PRISMA_FIELD_RE: re.Pattern[str] = re.compile(
    r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s+([A-Za-z_][A-Za-z0-9_]*)(\[\])?(\?)?(.*)$"
)

# Tipos escalares suportados nativamente pelo Prisma.
_PRISMA_SCALAR_MAP: dict[str, tuple[str, str]] = {
    "String": ("string", "VARCHAR"),
    "Int": ("integer", "INTEGER"),
    "BigInt": ("bigint", "BIGINT"),
    "Float": ("float", "DOUBLE PRECISION"),
    "Decimal": ("decimal", "DECIMAL"),
    "Boolean": ("boolean", "BOOLEAN"),
    "DateTime": ("timestamp", "TIMESTAMP"),
    "Json": ("json", "JSONB"),
    "Bytes": ("binary", "BYTEA"),
}

# Expressões regulares leves para ORMs Python (SQLAlchemy/Django) e TypeScript (TypeORM).
_SQLALCHEMY_CLASS_RE: re.Pattern[str] = re.compile(
    r"class\s+([A-Za-z_][A-Za-z0-9_]*)\s*\([^)]*\)\s*:\s*(?P<body>.*?)(?=\nclass\s|\Z)",
    re.DOTALL,
)
_SQLALCHEMY_TABLENAME_RE: re.Pattern[str] = re.compile(
    r"""__tablename__\s*=\s*['"]([A-Za-z_][A-Za-z0-9_.-]*)['"]"""
)
_SQLALCHEMY_COL_RE: re.Pattern[str] = re.compile(
    r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*(?::[^=]+)?=\s*(?:db\.)?(?:Column|mapped_column)\s*\(([^)\n]+(?:\([^)]*\)[^)\n]*)*)\)",
    re.MULTILINE,
)
_DJANGO_MODEL_RE: re.Pattern[str] = re.compile(
    r"class\s+([A-Za-z_][A-Za-z0-9_]*)\s*\([^)]*models\.Model[^)]*\)\s*:\s*(?P<body>.*?)(?=\nclass\s|\Z)",
    re.DOTALL,
)
_DJANGO_FIELD_RE: re.Pattern[str] = re.compile(
    r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*models\.([A-Za-z_][A-Za-z0-9_]*)\s*\(([^)\n]*)\)",
    re.MULTILINE,
)
_TYPEORM_ENTITY_RE: re.Pattern[str] = re.compile(
    r"@Entity\s*\(([^)]*)\)\s*(?:export\s+)?class\s+([A-Za-z_][A-Za-z0-9_]*)[^{]*\{(?P<body>.*?)\n\}",
    re.DOTALL,
)
_TYPEORM_COL_RE: re.Pattern[str] = re.compile(
    r"@(PrimaryGeneratedColumn|PrimaryColumn|Column)\s*\(([^)]*)\)\s*(?:public\s+|private\s+|readonly\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*[!?]?\s*:\s*([A-Za-z0-9_| \[\]]+)",
)

# Expressões regulares pré-compiladas para varredura linear O(N) em scripts SQL.
_DOLLAR_TAG_RE: re.Pattern[str] = re.compile(r"\$[A-Za-z_0-9]*\$")
_GO_BATCH_RE: re.Pattern[str] = re.compile(r"[ \t]*GO[ \t]*(?:\r?\n|$)", re.IGNORECASE)
_SQL_WORD_RE: re.Pattern[str] = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_SQL_WS_RE: re.Pattern[str] = re.compile(r"\s+")
_SQL_NEXT_SPECIAL_RE: re.Pattern[str] = re.compile(
    r"['\"$;\n]|\b(?:BEGIN|CASE|END)\b",
    re.IGNORECASE,
)
_SQL_COMMENT_OR_QUOTE_RE: re.Pattern[str] = re.compile(
    r"'(?:''|[^'])*'|\"(?:\"\"|[^\"])*\"|--[^\n]*|/\*[\s\S]*?(?:\*/|\Z)"
)
_TYPE_ARGS_RE: re.Pattern[str] = re.compile(r"\(([^)]+)\)")
_TYPE_PARENS_RE: re.Pattern[str] = re.compile(r"\([^)]*\)")
_TYPE_MODIFIER_RE: re.Pattern[str] = re.compile(r"\s+(?:unsigned|zerofill)\b")
_LEADING_INT_RE: re.Pattern[str] = re.compile(r"^(\d+)")
_INT_LITERAL_RE: re.Pattern[str] = re.compile(r"[+-]?\d+")
_FLOAT_LITERAL_RE: re.Pattern[str] = re.compile(r"[+-]?\d+\.\d+")
_DEFAULT_KW_RE: re.Pattern[str] = re.compile(r"\bDEFAULT\s+", re.IGNORECASE)
_CHECK_KW_RE: re.Pattern[str] = re.compile(r"\bCHECK\s*\(", re.IGNORECASE)
_COL_DEF_NAME_RE: re.Pattern[str] = re.compile(
    rf"^(?P<name>{_IDENT_PART})\s+(?P<after>.+)$",
    re.DOTALL,
)
_PRIMARY_KEY_KW_RE: re.Pattern[str] = re.compile(r"\bPRIMARY\s+KEY\b", re.IGNORECASE)
_NOT_NULL_KW_RE: re.Pattern[str] = re.compile(r"\bNOT\s+NULL\b", re.IGNORECASE)
_UNIQUE_KW_RE: re.Pattern[str] = re.compile(r"\bUNIQUE\b", re.IGNORECASE)
_REFERENCES_KW_RE: re.Pattern[str] = re.compile(r"\bREFERENCES\b", re.IGNORECASE)

# Tokens proibidos em expressões SQL brutas de cláusulas DEFAULT (evita injeção DDL).
_SQL_DEFAULT_FORBIDDEN_TOKENS: tuple[str, ...] = (";", "--", "/*", "*/", "\n", "\r")

# Constantes e literais numéricos SQL seguros que não recebem aspas simples em DEFAULT.
_SQL_DEFAULT_SIMPLE_RE: re.Pattern[str] = re.compile(
    r"^(?:CURRENT_TIMESTAMP|CURRENT_DATE|CURRENT_TIME|LOCALTIMESTAMP|"
    r"SYSDATE|NULL|TRUE|FALSE|[+-]?\d+(?:\.\d+)?)\Z",
    re.IGNORECASE,
)
_SQL_DEFAULT_FUNC_NAME_RE: re.Pattern[str] = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*\Z")
_SQL_DEFAULT_ARG_ALLOWED_CHARS: frozenset[str] = frozenset(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_., +*/-"
)

# Diretórios/nomes de arquivo que caracterizam migrations de banco de dados.
_MIGRATION_HINT_RE: re.Pattern[str] = re.compile(
    r"(?:^|/)(?:migrations?|alembic|flyway|liquibase|migrate)(?:/|$)|"
    r"(?:^|/)(?:V\d+__|\d{3,14}_)[^/]+\.sql$",
    re.IGNORECASE,
)

# Palavras-chave que encerram a declaração de tipo de coluna em CREATE/ALTER TABLE.
_COL_CONSTRAINT_STARTERS: frozenset[str] = frozenset(
    {
        "NOT",
        "NULL",
        "PRIMARY",
        "UNIQUE",
        "DEFAULT",
        "CHECK",
        "REFERENCES",
        "CONSTRAINT",
        "GENERATED",
        "IDENTITY",
        "AUTO_INCREMENT",
        "AUTOINCREMENT",
        "COLLATE",
        "COMMENT",
        "ON",
        "DEFERRABLE",
        "INITIALLY",
    }
)


def _read_source_text_safe(file_path: Path) -> str | None:
    """Lê arquivo-fonte texto respeitando limite de 10 MiB e rejeitando arquivos binários (`\\x00`)."""
    try:
        file_size = file_path.stat().st_size
        if file_size > MAX_SOURCE_FILE_BYTES:
            return None
        with file_path.open("rb") as handle:
            prefix = handle.read(_BINARY_SNIFF_BYTES)
            if b"\x00" in prefix:
                return None
            remaining_limit = MAX_SOURCE_FILE_BYTES - len(prefix) + 1
            rest = handle.read(remaining_limit)
            if len(prefix) + len(rest) > MAX_SOURCE_FILE_BYTES or b"\x00" in rest:
                return None
            raw_bytes = prefix + rest
    except OSError:
        return None

    try:
        return raw_bytes.decode("utf-8")
    except UnicodeDecodeError:
        return raw_bytes.decode("latin-1")


def _sanitize_sql_comment(text: Any) -> str:
    """Normaliza texto para comentário SQL de linha única (`-- ...`) sem quebras de linha."""
    return " ".join(str(text).replace("\r", " ").replace("\n", " ").split())


def _unquote_ident(raw: str) -> str:
    """Remove delimitadores SQL de identificadores (aspas duplas, backticks, colchetes)."""
    cleaned = raw.strip()
    if len(cleaned) >= 2 and (
        (cleaned[0] == '"' and cleaned[-1] == '"')
        or (cleaned[0] == "`" and cleaned[-1] == "`")
        or (cleaned[0] == "[" and cleaned[-1] == "]")
    ):
        return cleaned[1:-1].strip()
    return cleaned


def _split_qualified_name(raw: str) -> tuple[str | None, str]:
    """Separa opcionalmente `schema.objeto` em `(schema, objeto)` sem delimitadores."""
    parts = [part.strip() for part in raw.strip().split(".") if part.strip()]
    if len(parts) >= 2:
        return _unquote_ident(parts[-2]), _unquote_ident(parts[-1])
    if parts:
        return None, _unquote_ident(parts[0])
    return None, ""


def _clean_table_ref(raw: str) -> str | None:
    """Normaliza nome de tabela/view removendo delimitadores e descartando stopwords SQL."""
    schema, name = _split_qualified_name(raw)
    if not name or name.lower() in SQL_STOPWORDS:
        return None
    if schema and schema.lower() in SQL_STOPWORDS:
        schema = None
    return name


def _strip_sql_comments_preserve_lines(sql: str) -> str:
    """Remove comentários SQL (`--` e `/* */`) preservando literais e números de linha."""
    if "--" not in sql and "/*" not in sql:
        return sql

    def _replace(match: re.Match[str]) -> str:
        token = match.group(0)
        if token[0] in ("'", '"'):
            return token
        if token.startswith("--"):
            return " " * len(token)
        return "".join("\n" if ch == "\n" else " " for ch in token)

    return _SQL_COMMENT_OR_QUOTE_RE.sub(_replace, sql)


def _split_sql_statements(cleaned_sql: str) -> list[tuple[int, str]]:
    """Divide um script SQL em statements respeitando strings, `$$` e blocos `BEGIN...END`."""
    statements: list[tuple[int, str]] = []
    n = len(cleaned_sql)
    i = 0
    line_no = 1
    stmt_start_line = 1
    buf: list[str] = []
    begin_depth = 0

    def _flush() -> None:
        nonlocal buf
        text = "".join(buf).strip()
        if text:
            statements.append((stmt_start_line, text))
        buf = []

    while i < n:
        # Atualiza início real do statement pulando espaços em bloco (O(N)).
        if not buf:
            ws_match = _SQL_WS_RE.match(cleaned_sql, i)
            if ws_match:
                ws_text = ws_match.group(0)
                line_no += ws_text.count("\n")
                i = ws_match.end()
                if i >= n:
                    break
            stmt_start_line = line_no

        # Detecta delimitador de lote `GO` em linha isolada (SQL Server).
        if (
            begin_depth == 0
            and buf
            and (i == 0 or cleaned_sql[i - 1] == "\n")
            and cleaned_sql[i] in "Gg \t"
        ):
            go_match = _GO_BATCH_RE.match(cleaned_sql, i)
            if go_match:
                _flush()
                matched_text = go_match.group(0)
                line_no += matched_text.count("\n")
                i = go_match.end()
                continue

        special_match = _SQL_NEXT_SPECIAL_RE.search(cleaned_sql, i)
        if special_match is None:
            buf.append(cleaned_sql[i:])
            break

        if special_match.start() > i:
            buf.append(cleaned_sql[i : special_match.start()])

        pos = special_match.start()
        tok = special_match.group(0)

        if tok == "\n":
            buf.append("\n")
            line_no += 1
            i = pos + 1
            continue

        if tok == ";":
            if begin_depth == 0:
                _flush()
            else:
                buf.append(";")
            i = pos + 1
            continue

        if tok == "'" or tok == '"':
            quote = tok
            j = pos + 1
            while j < n:
                nxt_q = cleaned_sql.find(quote, j)
                if nxt_q == -1:
                    j = n
                    break
                if nxt_q + 1 < n and cleaned_sql[nxt_q + 1] == quote:
                    j = nxt_q + 2
                    continue
                j = nxt_q + 1
                break
            literal = cleaned_sql[pos:j]
            buf.append(literal)
            line_no += literal.count("\n")
            i = j
            continue

        if tok == "$":
            tag_match = _DOLLAR_TAG_RE.match(cleaned_sql, pos)
            if tag_match:
                dollar_tag = tag_match.group(0)
                close_pos = cleaned_sql.find(dollar_tag, tag_match.end())
                end_pos = n if close_pos == -1 else close_pos + len(dollar_tag)
                block = cleaned_sql[pos:end_pos]
                buf.append(block)
                line_no += block.count("\n")
                i = end_pos
                continue
            buf.append("$")
            i = pos + 1
            continue

        # Palavras-chave BEGIN / CASE / END acompanhadas em procedures/functions/triggers.
        upper = tok.upper()
        if upper in {"BEGIN", "CASE"}:
            current_prefix = "".join(buf[:10])[:256].upper()
            if (
                begin_depth > 0
                or "PROCEDURE" in current_prefix
                or "PROC " in current_prefix
                or "FUNCTION" in current_prefix
                or "TRIGGER" in current_prefix
            ):
                begin_depth += 1
        elif upper == "END" and begin_depth > 0:
            begin_depth -= 1

        buf.append(tok)
        i = special_match.end()

    _flush()
    return statements


def _find_matching_paren(text: str, open_idx: int) -> int:
    """Encontra o índice do parêntese ')' correspondente ao '(' em `open_idx`."""
    depth = 0
    in_single = False
    in_double = False
    n = len(text)
    i = open_idx
    while i < n:
        ch = text[i]
        if in_single:
            if ch == "'":
                if i + 1 < n and text[i + 1] == "'":
                    i += 2
                    continue
                in_single = False
            i += 1
            continue
        if in_double:
            if ch == '"':
                if i + 1 < n and text[i + 1] == '"':
                    i += 2
                    continue
                in_double = False
            i += 1
            continue
        if ch == "'":
            in_single = True
        elif ch == '"':
            in_double = True
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _split_top_level_csv(text: str) -> list[str]:
    """Separa itens por vírgula no nível 0, respeitando parênteses e strings."""
    items: list[str] = []
    buf: list[str] = []
    depth = 0
    in_single = False
    in_double = False
    n = len(text)
    i = 0

    while i < n:
        ch = text[i]
        if in_single:
            buf.append(ch)
            if ch == "'":
                if i + 1 < n and text[i + 1] == "'":
                    buf.append("'")
                    i += 2
                    continue
                in_single = False
            i += 1
            continue
        if in_double:
            buf.append(ch)
            if ch == '"':
                if i + 1 < n and text[i + 1] == '"':
                    buf.append('"')
                    i += 2
                    continue
                in_double = False
            i += 1
            continue

        if ch == "'":
            in_single = True
            buf.append(ch)
        elif ch == '"':
            in_double = True
            buf.append(ch)
        elif ch == "(":
            depth += 1
            buf.append(ch)
        elif ch == ")":
            depth = max(0, depth - 1)
            buf.append(ch)
        elif ch == "," and depth == 0:
            part = "".join(buf).strip()
            if part:
                items.append(part)
            buf = []
        else:
            buf.append(ch)
        i += 1

    tail = "".join(buf).strip()
    if tail:
        items.append(tail)
    return items


def parse_sql_type_metadata(raw_type: str) -> dict[str, Any]:
    """Normaliza um tipo SQL bruto em `canonical_type`, `length`, `precision` e `scale`."""
    cleaned = " ".join(raw_type.strip().split())
    if not cleaned:
        return {
            "raw_type": "UNKNOWN",
            "canonical_type": "unknown",
            "length": None,
            "precision": None,
            "scale": None,
        }

    # Extrai argumentos entre parênteses, ex.: NUMERIC(14, 2) ou VARCHAR(32).
    if "(" in cleaned:
        args_match = _TYPE_ARGS_RE.search(cleaned)
        raw_args = [a.strip() for a in args_match.group(1).split(",")] if args_match else []
        base = _TYPE_PARENS_RE.sub("", cleaned).strip().lower()
    else:
        raw_args = []
        base = cleaned.lower()
    if "unsigned" in base or "zerofill" in base:
        base = _TYPE_MODIFIER_RE.sub("", base).strip()

    int_args: list[int] = []
    has_max_arg = any(arg.lower() == "max" for arg in raw_args)
    for arg in raw_args:
        num_match = _LEADING_INT_RE.match(arg)
        if num_match:
            int_args.append(int(num_match.group(1)))

    canonical = "unknown"
    length: int | None = None
    precision: int | None = None
    scale: int | None = None

    if base in {"uuid", "uniqueidentifier"}:
        canonical = "uuid"
    elif base in {"bigint", "int8", "bigserial", "int64"}:
        canonical = "bigint"
    elif base == "tinyint" and int_args == [1]:
        canonical = "boolean"
    elif base in {
        "int",
        "integer",
        "int4",
        "smallint",
        "int2",
        "tinyint",
        "mediumint",
        "serial",
        "smallserial",
        "year",
    }:
        canonical = "integer"
    elif base in {"numeric", "decimal", "dec", "fixed"}:
        canonical = "decimal"
        if len(int_args) >= 1 and int_args[0] >= 1:
            precision = int_args[0]
        if len(int_args) >= 2 and int_args[1] >= 0:
            scale = int_args[1]
        elif precision is not None:
            scale = 0
    elif base == "number":
        if len(int_args) >= 2 and int_args[1] > 0:
            canonical = "decimal"
            precision = int_args[0] if int_args[0] >= 1 else None
            scale = int_args[1]
        elif len(int_args) >= 1:
            precision = int_args[0] if int_args[0] >= 1 else None
            scale = int_args[1] if len(int_args) >= 2 else 0
            canonical = "bigint" if int_args[0] > 9 else "integer"
        else:
            canonical = "decimal"
    elif base in {"money", "smallmoney"}:
        canonical = "decimal"
        precision = 19 if base == "money" else 10
        scale = 4
    elif base in {
        "float",
        "double",
        "double precision",
        "real",
        "float4",
        "float8",
        "binary_float",
        "binary_double",
    }:
        canonical = "float"
        if len(int_args) >= 1 and int_args[0] >= 1:
            precision = int_args[0]
    elif base in {"bool", "boolean", "bit"}:
        canonical = "boolean"
    elif base in {
        "varchar",
        "nvarchar",
        "varchar2",
        "nvarchar2",
        "character varying",
        "char",
        "nchar",
        "character",
        "bpchar",
        "string",
    }:
        if has_max_arg:
            canonical = "text"
        else:
            canonical = "string"
            if int_args and int_args[0] >= 1:
                length = int_args[0]
    elif base in {"text", "ntext", "clob", "nclob", "longtext", "mediumtext", "tinytext", "citext"}:
        canonical = "text"
    elif base == "date":
        canonical = "date"
    elif base in {"time", "timetz", "time with time zone", "time without time zone"}:
        canonical = "time"
    elif base in {
        "timestamp",
        "timestamptz",
        "timestamp with time zone",
        "timestamp without time zone",
        "datetime",
        "datetime2",
        "smalldatetime",
        "datetimeoffset",
    }:
        canonical = "timestamp"
    elif base in {"json", "jsonb"}:
        canonical = "json"
    elif base in {"bytea", "blob", "binary", "varbinary", "image", "raw", "longblob", "mediumblob"}:
        canonical = "binary"
        if not has_max_arg and int_args and int_args[0] >= 1:
            length = int_args[0]
    elif base.startswith("blob sub_type"):
        canonical = "text" if "text" in base else "binary"
    elif base == "enum":
        canonical = "enum"

    return {
        "raw_type": cleaned,
        "canonical_type": canonical,
        "length": length,
        "precision": precision,
        "scale": scale,
    }


def _parse_default_literal(raw_default: str) -> str | int | float | bool | None:
    """Converte uma cláusula DEFAULT SQL em valor tipado compatível com o JSON Schema."""
    value = raw_default.strip()
    if not value:
        return None
    upper = value.upper()
    if upper == "NULL":
        return None
    if upper == "TRUE":
        return True
    if upper == "FALSE":
        return False
    if len(value) >= 2 and value[0] == "'" and value[-1] == "'":
        return value[1:-1].replace("''", "'")
    if _INT_LITERAL_RE.fullmatch(value):
        return int(value)
    if _FLOAT_LITERAL_RE.fullmatch(value):
        return float(value)
    return value


def _extract_default_clause(rest: str) -> str | None:
    """Extrai a expressão associada à cláusula `DEFAULT ...` em uma definição de coluna."""
    match = _DEFAULT_KW_RE.search(rest)
    if match is None:
        return None
    idx = match.end()
    n = len(rest)
    while idx < n and rest[idx].isspace():
        idx += 1
    if idx >= n:
        return None

    # Literal string `'...'` (possivelmente seguido de cast `::type`).
    if rest[idx] == "'":
        end = idx + 1
        while end < n:
            if rest[end] == "'":
                if end + 1 < n and rest[end + 1] == "'":
                    end += 2
                    continue
                end += 1
                break
            end += 1
        return rest[idx:end].strip()

    # Expressão entre parênteses `(...)`.
    if rest[idx] == "(":
        close = _find_matching_paren(rest, idx)
        if close != -1:
            return rest[idx : close + 1].strip()

    # Token ou chamada de função como `CURRENT_TIMESTAMP`, `gen_random_uuid()`, `0`, `false`.
    end = idx
    depth = 0
    while end < n:
        ch = rest[end]
        if ch == "(":
            depth += 1
        elif ch == ")":
            if depth == 0:
                break
            depth -= 1
            end += 1
            if depth == 0:
                break
            continue
        elif ch.isspace() and depth == 0:
            break
        end += 1
    return rest[idx:end].strip()


def _extract_check_expression(text: str) -> str | None:
    """Extrai o conteúdo interno de `CHECK (...)` respeitando parênteses aninhados."""
    match = _CHECK_KW_RE.search(text)
    if match is None:
        return None
    open_idx = match.end() - 1
    close_idx = _find_matching_paren(text, open_idx)
    if close_idx == -1:
        return None
    expr = " ".join(text[open_idx + 1 : close_idx].split())
    return expr or None


def _parse_column_list(raw_cols: str) -> list[str]:
    """Converte uma lista de colunas SQL (`col1 ASC, "col2" DESC`) em nomes limpos."""
    cols: list[str] = []
    for item in _split_top_level_csv(raw_cols):
        # Remove modificadores de ordenação/colação em índices.
        cleaned_item = re.sub(
            r"\b(?:ASC|DESC|NULLS\s+FIRST|NULLS\s+LAST)\b",
            "",
            item,
            flags=re.IGNORECASE,
        ).strip()
        if not cleaned_item:
            continue
        # Em expressões de índice simples como `col_name`, pega o identificador limpo.
        token_match = re.match(rf"^({_IDENT_PART})", cleaned_item)
        if token_match:
            col_name = _unquote_ident(token_match.group(1))
            if col_name and col_name not in cols:
                cols.append(col_name)
    return cols


def _parse_fk_spec(
    local_cols: list[str],
    references_text: str,
    constraint_name: str | None = None,
) -> dict[str, Any] | None:
    """Extrai um dicionário de chave estrangeira compatível com `data-catalog.schema.json`."""
    ref_match = _FK_REFERENCES_RE.search(references_text)
    if ref_match is None or not local_cols:
        return None
    ref_table = _clean_table_ref(ref_match.group("ref_table"))
    if not ref_table:
        return None

    raw_ref_cols = ref_match.group("ref_cols")
    ref_cols = _parse_column_list(raw_ref_cols) if raw_ref_cols else ["id"]
    if not ref_cols:
        ref_cols = ["id"]

    fk_entry: dict[str, Any] = {
        "columns": list(local_cols),
        "ref_table": ref_table,
        "ref_columns": ref_cols,
    }
    if constraint_name:
        fk_entry["name"] = _unquote_ident(constraint_name)

    actions = ref_match.group("actions") or ""
    on_del = _ON_DELETE_RE.search(actions)
    if on_del:
        fk_entry["on_delete"] = " ".join(on_del.group(1).upper().split())
    on_upd = _ON_UPDATE_RE.search(actions)
    if on_upd:
        fk_entry["on_update"] = " ".join(on_upd.group(1).upper().split())
    return fk_entry


def _split_column_name_type_and_rest(definition: str) -> tuple[str, str, str] | None:
    """Separa `nome_coluna`, `tipo_sql` e `clausulas_restantes` de uma definição DDL."""
    stripped = definition.strip()
    name_match = _COL_DEF_NAME_RE.match(stripped)
    if name_match is None:
        return None

    col_name = _unquote_ident(name_match.group("name"))
    after = name_match.group("after").strip()
    if not col_name or col_name.lower() in SQL_STOPWORDS:
        return None

    # Tokeniza o tipo SQL incluindo modificadores multi-palavra e parênteses `(14, 2)`.
    n = len(after)
    i = 0
    type_end = 0
    tokens_consumed = 0

    while i < n:
        while i < n and after[i].isspace():
            i += 1
        if i >= n:
            break

        if after[i] == "(":
            close = _find_matching_paren(after, i)
            if close == -1:
                type_end = n
                break
            i = close + 1
            type_end = i
            continue

        word_match = _SQL_WORD_RE.match(after, i)
        if word_match is None:
            break
        word = word_match.group(0)
        upper = word.upper()

        if tokens_consumed > 0 and upper in _COL_CONSTRAINT_STARTERS:
            break

        # Permite palavras compostas de tipo SQL (ex.: DOUBLE PRECISION, CHARACTER VARYING,
        # TIMESTAMP WITH TIME ZONE, INT UNSIGNED, BLOB SUB_TYPE TEXT).
        if tokens_consumed == 0 or upper in {
            "PRECISION",
            "VARYING",
            "WITH",
            "WITHOUT",
            "TIME",
            "ZONE",
            "UNSIGNED",
            "SIGNED",
            "ZEROFILL",
            "SUB_TYPE",
            "TEXT",
            "BINARY",
            "CHARACTER",
            "SET",
        }:
            i += len(word)
            type_end = i
            tokens_consumed += 1
            continue

        break

    raw_type = after[:type_end].strip()
    rest = after[type_end:].strip()
    if not raw_type:
        return None
    return col_name, raw_type, rest


def _make_table_stub(
    name: str,
    location: str,
    source: str,
    schema: str | None = None,
    confidence: str = "CONFIRMED",
) -> dict[str, Any]:
    """Cria uma estrutura de tabela compatível com `data-catalog.schema.json`."""
    table: dict[str, Any] = {
        "name": name,
        "origin": {"source": source, "location": location},
        "confidence": confidence,
        "columns": [],
        "primary_key": [],
        "foreign_keys": [],
        "unique_constraints": [],
        "check_constraints": [],
        "indexes": [],
    }
    if schema:
        table["schema"] = schema
    return table


def _ensure_table(
    tables_by_key: dict[str, dict[str, Any]],
    name: str,
    location: str,
    source: str,
    schema: str | None = None,
    confidence: str = "CONFIRMED",
) -> dict[str, Any]:
    """Obtém tabela existente (case-insensitive) ou cria novo registro."""
    key = name.lower()
    if key not in tables_by_key:
        tables_by_key[key] = _make_table_stub(
            name=name,
            location=location,
            source=source,
            schema=schema,
            confidence=confidence,
        )
    else:
        existing = tables_by_key[key]
        if schema and not existing.get("schema"):
            existing["schema"] = schema
        if confidence == "CONFIRMED" and existing.get("confidence") != "CONFIRMED":
            existing["confidence"] = "CONFIRMED"
            existing["origin"] = {"source": source, "location": location}
    return tables_by_key[key]


def _upsert_column(table: dict[str, Any], col_entry: dict[str, Any]) -> dict[str, Any]:
    """Insere ou mescla uma coluna na tabela sem perder precisão, tamanho ou notas."""
    col_key = col_entry["name"].lower()
    for existing in table["columns"]:
        if existing["name"].lower() == col_key:
            # Se a coluna existente era inferida/desconhecida e a nova tem tipo concreto, atualiza.
            if existing.get("canonical_type") in {None, "unknown"} and col_entry.get(
                "canonical_type"
            ) not in {None, "unknown"}:
                existing["raw_type"] = col_entry["raw_type"]
                existing["canonical_type"] = col_entry["canonical_type"]

            for opt_key in ("length", "precision", "scale", "default", "fk_target"):
                if existing.get(opt_key) is None and col_entry.get(opt_key) is not None:
                    existing[opt_key] = col_entry[opt_key]

            if col_entry.get("is_pk"):
                existing["is_pk"] = True
                existing["nullable"] = False
            elif existing.get("nullable") is True and col_entry.get("nullable") is False:
                existing["nullable"] = False

            new_notes = (col_entry.get("notes") or "").strip()
            if new_notes:
                old_notes = (existing.get("notes") or "").strip()
                if not old_notes:
                    existing["notes"] = new_notes
                elif new_notes not in old_notes:
                    existing["notes"] = f"{old_notes}; {new_notes}"
            return existing

    table["columns"].append(col_entry)
    return col_entry


def _add_primary_key_columns(table: dict[str, Any], pk_cols: list[str]) -> None:
    """Registra colunas de chave primária na tabela e marca `is_pk = True`."""
    pk_list: list[str] = table.setdefault("primary_key", [])
    existing_lower = {c.lower() for c in pk_list}
    for col_name in pk_cols:
        if col_name.lower() not in existing_lower:
            pk_list.append(col_name)
            existing_lower.add(col_name.lower())

    pk_lower = {c.lower() for c in pk_list}
    for col in table["columns"]:
        if col["name"].lower() in pk_lower:
            col["is_pk"] = True
            col["nullable"] = False


def _add_foreign_key(table: dict[str, Any], fk_entry: dict[str, Any]) -> None:
    """Adiciona FK sem duplicatas e atualiza `fk_target` quando for FK de coluna única."""
    sig = (
        tuple(c.lower() for c in fk_entry["columns"]),
        fk_entry["ref_table"].lower(),
        tuple(c.lower() for c in fk_entry["ref_columns"]),
    )
    for existing in table["foreign_keys"]:
        existing_sig = (
            tuple(c.lower() for c in existing["columns"]),
            existing["ref_table"].lower(),
            tuple(c.lower() for c in existing["ref_columns"]),
        )
        if existing_sig == sig:
            if fk_entry.get("name") and not existing.get("name"):
                existing["name"] = fk_entry["name"]
            if fk_entry.get("on_delete") and not existing.get("on_delete"):
                existing["on_delete"] = fk_entry["on_delete"]
            if fk_entry.get("on_update") and not existing.get("on_update"):
                existing["on_update"] = fk_entry["on_update"]
            return

    table["foreign_keys"].append(fk_entry)
    if len(fk_entry["columns"]) == 1 and len(fk_entry["ref_columns"]) >= 1:
        local_col_lower = fk_entry["columns"][0].lower()
        target_str = f"{fk_entry['ref_table']}.{fk_entry['ref_columns'][0]}"
        for col in table["columns"]:
            if col["name"].lower() == local_col_lower and not col.get("fk_target"):
                col["fk_target"] = target_str


def _add_unique_constraint(
    table: dict[str, Any],
    columns: list[str],
    name: str | None = None,
) -> None:
    """Adiciona constraint UNIQUE sem duplicatas."""
    if not columns:
        return
    sig = tuple(c.lower() for c in columns)
    for existing in table["unique_constraints"]:
        if tuple(c.lower() for c in existing["columns"]) == sig:
            if name and not existing.get("name"):
                existing["name"] = name
            return
    entry: dict[str, Any] = {"columns": list(columns)}
    if name:
        entry["name"] = name
    table["unique_constraints"].append(entry)


def _add_check_constraint(
    table: dict[str, Any],
    expression: str,
    name: str | None = None,
) -> None:
    """Adiciona constraint CHECK sem duplicatas."""
    cleaned = " ".join(expression.split())
    if not cleaned:
        return
    for existing in table["check_constraints"]:
        if existing["expression"].lower() == cleaned.lower():
            if name and not existing.get("name"):
                existing["name"] = name
            return
    entry: dict[str, Any] = {"expression": cleaned}
    if name:
        entry["name"] = name
    table["check_constraints"].append(entry)


def _add_index(
    table: dict[str, Any],
    columns: list[str],
    name: str | None = None,
    unique: bool = False,
    where: str | None = None,
) -> None:
    """Adiciona índice à tabela sem duplicatas."""
    if not columns:
        return
    sig = (tuple(c.lower() for c in columns), bool(unique), (where or "").strip().lower())
    for existing in table["indexes"]:
        ex_sig = (
            tuple(c.lower() for c in existing["columns"]),
            bool(existing.get("unique", False)),
            (existing.get("where") or "").strip().lower(),
        )
        if ex_sig == sig or (name and existing.get("name", "").lower() == name.lower()):
            return
    entry: dict[str, Any] = {"columns": list(columns), "unique": bool(unique)}
    if name:
        entry["name"] = name
    if where and where.strip():
        entry["where"] = " ".join(where.split())
    table["indexes"].append(entry)


def _parse_column_definition_into_table(table: dict[str, Any], item: str) -> None:
    """Interpreta uma cláusula de definição de coluna e atualiza a tabela."""
    parsed = _split_column_name_type_and_rest(item)
    if parsed is None:
        return
    col_name, raw_type, rest = parsed
    type_meta = parse_sql_type_metadata(raw_type)

    is_pk = bool(_PRIMARY_KEY_KW_RE.search(rest))
    is_not_null = bool(_NOT_NULL_KW_RE.search(rest)) or is_pk
    default_raw = _extract_default_clause(rest)
    default_val = _parse_default_literal(default_raw) if default_raw is not None else None

    col_entry: dict[str, Any] = {
        "name": col_name,
        "raw_type": type_meta["raw_type"],
        "canonical_type": type_meta["canonical_type"],
        "length": type_meta["length"],
        "precision": type_meta["precision"],
        "scale": type_meta["scale"],
        "nullable": not is_not_null,
        "default": default_val,
        "is_pk": is_pk,
        "fk_target": None,
    }
    _upsert_column(table, col_entry)

    if is_pk:
        _add_primary_key_columns(table, [col_name])

    if _UNIQUE_KW_RE.search(rest):
        _add_unique_constraint(table, [col_name])

    check_expr = _extract_check_expression(rest)
    if check_expr:
        _add_check_constraint(table, check_expr)

    if _REFERENCES_KW_RE.search(rest):
        fk_entry = _parse_fk_spec([col_name], rest)
        if fk_entry is not None:
            _add_foreign_key(table, fk_entry)


def _parse_table_constraint_into_table(table: dict[str, Any], item: str) -> bool:
    """Tenta interpretar `item` como constraint de tabela; retorna True se consumido."""
    match = _TABLE_CONSTRAINT_PREFIX_RE.match(item.strip())
    if match is None:
        return False

    c_name = _unquote_ident(match.group("name")) if match.group("name") else None
    kind = " ".join(match.group("kind").upper().split())
    rest = match.group("rest").strip()

    if kind == "PRIMARY KEY":
        open_idx = rest.find("(")
        close_idx = _find_matching_paren(rest, open_idx) if open_idx != -1 else -1
        if close_idx != -1:
            cols = _parse_column_list(rest[open_idx + 1 : close_idx])
            _add_primary_key_columns(table, cols)
        return True

    if kind == "FOREIGN KEY":
        open_idx = rest.find("(")
        close_idx = _find_matching_paren(rest, open_idx) if open_idx != -1 else -1
        if close_idx != -1:
            local_cols = _parse_column_list(rest[open_idx + 1 : close_idx])
            fk_entry = _parse_fk_spec(local_cols, rest[close_idx + 1 :], constraint_name=c_name)
            if fk_entry is not None:
                _add_foreign_key(table, fk_entry)
        return True

    if kind == "UNIQUE":
        open_idx = rest.find("(")
        close_idx = _find_matching_paren(rest, open_idx) if open_idx != -1 else -1
        if close_idx != -1:
            cols = _parse_column_list(rest[open_idx + 1 : close_idx])
            _add_unique_constraint(table, cols, name=c_name)
        return True

    if kind == "CHECK":
        expr = _extract_check_expression(f"CHECK {rest}")
        if expr:
            _add_check_constraint(table, expr, name=c_name)
        return True

    if kind in {"INDEX", "KEY"}:
        open_idx = rest.find("(")
        close_idx = _find_matching_paren(rest, open_idx) if open_idx != -1 else -1
        if close_idx != -1:
            idx_name = c_name or _unquote_ident(rest[:open_idx].strip()) or None
            cols = _parse_column_list(rest[open_idx + 1 : close_idx])
            _add_index(table, cols, name=idx_name, unique=False)
        return True

    return False


def _extract_tables_read_and_written(sql_body: str) -> tuple[list[str], list[str]]:
    """Extrai listas ordenadas de tabelas lidas e escritas a partir de um bloco SQL."""
    reads: set[str] = set()
    writes: set[str] = set()
    for m in _SQL_READ_TABLE_RE.finditer(sql_body):
        tbl = _clean_table_ref(m.group("target"))
        if tbl:
            reads.add(tbl)
    for m in _SQL_WRITE_TABLE_RE.finditer(sql_body):
        tbl = _clean_table_ref(m.group("target"))
        if tbl:
            writes.add(tbl)
    return sorted(reads), sorted(writes)


def _extract_proc_parameters(rest: str) -> list[str]:
    """Extrai nomes/assinaturas resumidas dos parâmetros de uma procedure ou function SQL."""
    stripped = rest.lstrip()
    params_text = ""
    if stripped.startswith("("):
        close = _find_matching_paren(stripped, 0)
        if close != -1:
            params_text = stripped[1:close].strip()
    else:
        # Estilo SQL Server: `@cliente_id INT, @status VARCHAR(20) AS BEGIN ...`
        as_match = re.search(r"\bAS\b|\bRETURNS\b|\bBEGIN\b", stripped, re.IGNORECASE)
        if as_match:
            candidate = stripped[: as_match.start()].strip()
            if "@" in candidate:
                params_text = candidate

    if not params_text:
        return []
    params: list[str] = []
    for part in _split_top_level_csv(params_text):
        cleaned = " ".join(part.split())
        if cleaned:
            params.append(cleaned)
    return params


def _detect_sql_dialect(all_sql_text: str) -> str:
    """Infere o dialeto SQL predominante a partir de construções sintáticas estáticas."""
    if not all_sql_text:
        return "ansi_sql"

    scores: dict[str, int] = {
        "postgresql": 0,
        "sqlserver": 0,
        "firebird": 0,
        "oracle": 0,
        "mysql": 0,
        "sqlite": 0,
    }

    checks: tuple[tuple[str, re.Pattern[str], int], ...] = (
        ("postgresql", re.compile(r"\b(?:TIMESTAMPTZ|JSONB|BIGSERIAL|SERIAL|BYTEA|GEN_RANDOM_UUID)\b", re.IGNORECASE), 3),
        ("postgresql", re.compile(r"\bLANGUAGE\s+plpgsql\b|::[a-z_]+", re.IGNORECASE), 2),
        ("sqlserver", re.compile(r"\b(?:NVARCHAR|UNIQUEIDENTIFIER|DATETIME2|GETDATE|IDENTITY\s*\()\b", re.IGNORECASE), 3),
        ("sqlserver", re.compile(r"\[dbo\]\.|^\s*GO\s*$", re.IGNORECASE | re.MULTILINE), 2),
        ("firebird", re.compile(r"\b(?:BLOB\s+SUB_TYPE|RECREATE\s+TABLE|GEN_ID|SET\s+TERM)\b", re.IGNORECASE), 4),
        ("oracle", re.compile(r"\b(?:VARCHAR2|CLOB|SYSDATE|NUMBER\s*\()\b", re.IGNORECASE), 3),
        ("mysql", re.compile(r"\b(?:AUTO_INCREMENT|ENGINE\s*=|TINYINT\s*\(1\))\b", re.IGNORECASE), 3),
        ("sqlite", re.compile(r"\b(?:AUTOINCREMENT|PRAGMA|WITHOUT\s+ROWID)\b", re.IGNORECASE), 3),
    )

    for dialect, pattern, weight in checks:
        matches = len(pattern.findall(all_sql_text))
        if matches:
            scores[dialect] += matches * weight

    best_dialect = max(scores, key=lambda key: (scores[key], key))
    return best_dialect if scores[best_dialect] > 0 else "ansi_sql"


def _parse_sql_file(
    file_path: Path,
    rel_posix: str,
    tables_by_key: dict[str, dict[str, Any]],
    views: list[dict[str, Any]],
    programmables: list[dict[str, Any]],
) -> str:
    """Analisa um arquivo `.sql` e acumula tabelas, views e programáveis encontrados."""
    raw = _read_source_text_safe(file_path)
    if raw is None:
        return ""

    source_kind = "migration" if _MIGRATION_HINT_RE.search(rel_posix) else "sql_ddl"
    cleaned = _strip_sql_comments_preserve_lines(raw)
    statements = _split_sql_statements(cleaned)

    for start_line, stmt in statements:
        location = f"{rel_posix}:{start_line}"

        # 1. CREATE TABLE
        ct_match = _CREATE_TABLE_RE.match(stmt)
        if ct_match:
            schema, table_name = _split_qualified_name(ct_match.group("target"))
            if not table_name:
                continue
            open_idx = ct_match.end() - 1
            close_idx = _find_matching_paren(stmt, open_idx)
            if close_idx == -1:
                continue
            body = stmt[open_idx + 1 : close_idx]
            table = _ensure_table(
                tables_by_key,
                name=table_name,
                location=location,
                source=source_kind,
                schema=schema,
                confidence="CONFIRMED",
            )
            for item in _split_top_level_csv(body):
                if not _parse_table_constraint_into_table(table, item):
                    _parse_column_definition_into_table(table, item)
            continue

        # 2. ALTER TABLE
        at_match = _ALTER_TABLE_RE.match(stmt)
        if at_match:
            schema, table_name = _split_qualified_name(at_match.group("target"))
            if not table_name:
                continue
            table = _ensure_table(
                tables_by_key,
                name=table_name,
                location=location,
                source=source_kind,
                schema=schema,
                confidence="CONFIRMED",
            )
            alter_body = at_match.group("body").strip()
            for clause in _split_top_level_csv(alter_body):
                add_match = re.match(r"^ADD\s+(?P<rest>.+)$", clause.strip(), re.IGNORECASE | re.DOTALL)
                if add_match is None:
                    continue
                add_rest = add_match.group("rest").strip()
                if _parse_table_constraint_into_table(table, add_rest):
                    continue
                col_rest = re.sub(r"^COLUMN\s+(?:IF\s+NOT\s+EXISTS\s+)?", "", add_rest, flags=re.IGNORECASE)
                _parse_column_definition_into_table(table, col_rest)
            continue

        # 3. CREATE [UNIQUE] INDEX
        idx_match = _CREATE_INDEX_RE.match(stmt)
        if idx_match:
            schema, table_name = _split_qualified_name(idx_match.group("target"))
            if not table_name:
                continue
            idx_name = _unquote_ident(idx_match.group("name"))
            cols = _parse_column_list(idx_match.group("cols"))
            where_expr = idx_match.group("where")
            table = _ensure_table(
                tables_by_key,
                name=table_name,
                location=location,
                source=source_kind,
                schema=schema,
                confidence="CONFIRMED",
            )
            _add_index(
                table,
                columns=cols,
                name=idx_name,
                unique=bool(idx_match.group("unique")),
                where=where_expr,
            )
            continue

        # 4. CREATE [MATERIALIZED] VIEW
        view_match = _CREATE_VIEW_RE.match(stmt)
        if view_match:
            _, view_name = _split_qualified_name(view_match.group("name"))
            if not view_name:
                continue
            view_body = view_match.group("body").strip()
            reads, _ = _extract_tables_read_and_written(view_body)
            if not any(v["name"].lower() == view_name.lower() for v in views):
                views.append(
                    {
                        "name": view_name,
                        "origin": {"source": source_kind, "location": location},
                        "confidence": "CONFIRMED",
                        "referenced_tables": [t for t in reads if t.lower() != view_name.lower()],
                        "sql_definition": " ".join(stmt.split()),
                    }
                )
            continue

        # 5. CREATE PROCEDURE / FUNCTION
        pf_match = _CREATE_PROC_FUNC_RE.match(stmt)
        if pf_match:
            _, proc_name = _split_qualified_name(pf_match.group("name"))
            if not proc_name:
                continue
            raw_kind = pf_match.group("kind").upper()
            kind = "function" if raw_kind == "FUNCTION" else "procedure"
            rest = pf_match.group("rest")
            params = _extract_proc_parameters(rest)
            reads, writes = _extract_tables_read_and_written(rest)
            if not any(
                p["name"].lower() == proc_name.lower() and p["kind"] == kind for p in programmables
            ):
                programmables.append(
                    {
                        "name": proc_name,
                        "kind": kind,
                        "origin": {"source": source_kind, "location": location},
                        "confidence": "CONFIRMED",
                        "parameters": params,
                        "tables_read": reads,
                        "tables_written": writes,
                        "summary": f"{kind.capitalize()} SQL '{proc_name}' extraída estaticamente.",
                    }
                )
            continue

        # 6. CREATE TRIGGER
        trg_match = _CREATE_TRIGGER_RE.match(stmt)
        if trg_match:
            _, trg_name = _split_qualified_name(trg_match.group("name"))
            if not trg_name:
                continue
            rest = trg_match.group("rest")
            reads, writes = _extract_tables_read_and_written(rest)
            on_match = _TRIGGER_ON_TABLE_RE.search(rest)
            if on_match:
                target_tbl = _clean_table_ref(on_match.group("target"))
                if target_tbl and target_tbl not in writes:
                    writes = sorted(set(writes) | {target_tbl})
            if not any(
                p["name"].lower() == trg_name.lower() and p["kind"] == "trigger"
                for p in programmables
            ):
                programmables.append(
                    {
                        "name": trg_name,
                        "kind": "trigger",
                        "origin": {"source": source_kind, "location": location},
                        "confidence": "CONFIRMED",
                        "parameters": [],
                        "tables_read": reads,
                        "tables_written": writes,
                        "summary": f"Trigger SQL '{trg_name}' extraída estaticamente.",
                    }
                )
            continue

    return cleaned


def _parse_prisma_file(
    file_path: Path,
    rel_posix: str,
    tables_by_key: dict[str, dict[str, Any]],
) -> None:
    """Extrai modelos, colunas, tipos nativos `@db.*`, PKs, FKs e índices de `*.prisma`."""
    content = _read_source_text_safe(file_path)
    if content is None:
        return

    # Remove comentários de linha `// ...` preservando contagem de linhas.
    cleaned_lines = [re.sub(r"//.*$", "", line) for line in content.splitlines()]
    cleaned = "\n".join(cleaned_lines)

    enum_names: set[str] = {m.group(1) for m in _PRISMA_ENUM_RE.finditer(cleaned)}
    models_raw: list[tuple[str, int, str]] = []
    model_to_table: dict[str, str] = {}

    for match in _PRISMA_MODEL_RE.finditer(cleaned):
        model_name = match.group(1)
        body = match.group(2)
        start_line = cleaned[: match.start()].count("\n") + 1
        map_match = re.search(r'@@map\s*\(\s*"([^"]+)"\s*\)', body)
        table_name = map_match.group(1) if map_match else model_name
        model_to_table[model_name] = table_name
        models_raw.append((model_name, start_line, body))

    # Mapeia nome de campo Prisma -> nome físico da coluna por model para resolver FKs.
    field_col_map: dict[str, dict[str, str]] = {}
    for model_name, _, body in models_raw:
        col_map: dict[str, str] = {}
        for line in body.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("@@"):
                continue
            fm = _PRISMA_FIELD_RE.match(stripped)
            if fm:
                field_name = fm.group(1)
                attrs = fm.group(5) or ""
                map_attr = re.search(r'@map\s*\(\s*"([^"]+)"\s*\)', attrs)
                col_map[field_name] = map_attr.group(1) if map_attr else field_name
        field_col_map[model_name] = col_map

    for model_name, start_line, body in models_raw:
        table_name = model_to_table[model_name]
        table = _ensure_table(
            tables_by_key,
            name=table_name,
            location=f"{rel_posix}:{start_line}",
            source="orm_model",
            confidence="CONFIRMED",
        )
        pending_fks: list[dict[str, Any]] = []

        for line in body.splitlines():
            stripped = line.strip()
            if not stripped:
                continue

            if stripped.startswith("@@id"):
                cols_m = re.search(r"\[([^\]]+)\]", stripped)
                if cols_m:
                    cols = [
                        field_col_map[model_name].get(c.strip(), c.strip())
                        for c in cols_m.group(1).split(",")
                        if c.strip()
                    ]
                    _add_primary_key_columns(table, cols)
                continue

            if stripped.startswith("@@unique"):
                cols_m = re.search(r"\[([^\]]+)\]", stripped)
                if cols_m:
                    cols = [
                        field_col_map[model_name].get(c.strip(), c.strip())
                        for c in cols_m.group(1).split(",")
                        if c.strip()
                    ]
                    _add_unique_constraint(table, cols)
                continue

            if stripped.startswith("@@index"):
                cols_m = re.search(r"\[([^\]]+)\]", stripped)
                if cols_m:
                    cols = [
                        field_col_map[model_name].get(c.strip(), c.strip())
                        for c in cols_m.group(1).split(",")
                        if c.strip()
                    ]
                    _add_index(table, cols, unique=False)
                continue

            if stripped.startswith("@@"):
                continue

            fm = _PRISMA_FIELD_RE.match(stripped)
            if fm is None:
                continue

            field_name = fm.group(1)
            field_type = fm.group(2)
            is_list = bool(fm.group(3))
            is_optional = bool(fm.group(4))
            attrs = fm.group(5) or ""

            # Campos de relação apontando para outro model Prisma.
            if field_type in model_to_table:
                rel_match = re.search(r"@relation\s*\(([^)]+)\)", attrs)
                if rel_match and not is_list:
                    rel_args = rel_match.group(1)
                    fields_m = re.search(r"fields\s*:\s*\[([^\]]+)\]", rel_args)
                    refs_m = re.search(r"references\s*:\s*\[([^\]]+)\]", rel_args)
                    if fields_m and refs_m:
                        local_cols = [
                            field_col_map[model_name].get(c.strip(), c.strip())
                            for c in fields_m.group(1).split(",")
                            if c.strip()
                        ]
                        ref_cols = [
                            field_col_map.get(field_type, {}).get(c.strip(), c.strip())
                            for c in refs_m.group(1).split(",")
                            if c.strip()
                        ]
                        fk_item: dict[str, Any] = {
                            "columns": local_cols,
                            "ref_table": model_to_table[field_type],
                            "ref_columns": ref_cols,
                        }
                        on_del_m = re.search(r"onDelete\s*:\s*([A-Za-z]+)", rel_args)
                        if on_del_m:
                            fk_item["on_delete"] = _normalize_prisma_referential_action(
                                on_del_m.group(1)
                            )
                        on_upd_m = re.search(r"onUpdate\s*:\s*([A-Za-z]+)", rel_args)
                        if on_upd_m:
                            fk_item["on_update"] = _normalize_prisma_referential_action(
                                on_upd_m.group(1)
                            )
                        pending_fks.append(fk_item)
                continue

            if field_type not in _PRISMA_SCALAR_MAP and field_type not in enum_names:
                continue

            col_name = field_col_map[model_name].get(field_name, field_name)
            db_attr = re.search(r"@db\.([A-Za-z0-9_]+(?:\([^)]*\))?)", attrs)
            if db_attr:
                type_meta = parse_sql_type_metadata(db_attr.group(1))
            elif field_type in enum_names:
                type_meta = {
                    "raw_type": f"ENUM({field_type})",
                    "canonical_type": "enum",
                    "length": None,
                    "precision": None,
                    "scale": None,
                }
            else:
                canonical_default, sql_default = _PRISMA_SCALAR_MAP[field_type]
                type_meta = {
                    "raw_type": sql_default,
                    "canonical_type": canonical_default,
                    "length": None,
                    "precision": None,
                    "scale": None,
                }

            is_pk = "@id" in attrs
            default_val: str | int | float | bool | None = None
            def_match = re.search(r"@default\s*\(([^)]*(?:\([^)]*\)[^)]*)?)\)", attrs)
            if def_match:
                raw_def = def_match.group(1).strip()
                if len(raw_def) >= 2 and raw_def[0] == '"' and raw_def[-1] == '"':
                    default_val = raw_def[1:-1]
                else:
                    default_val = _parse_default_literal(raw_def)
                if "uuid()" in raw_def.lower() and type_meta["canonical_type"] == "string":
                    type_meta["canonical_type"] = "uuid"

            _upsert_column(
                table,
                {
                    "name": col_name,
                    "raw_type": type_meta["raw_type"],
                    "canonical_type": type_meta["canonical_type"],
                    "length": type_meta["length"],
                    "precision": type_meta["precision"],
                    "scale": type_meta["scale"],
                    "nullable": is_optional and not is_pk,
                    "default": default_val,
                    "is_pk": is_pk,
                    "fk_target": None,
                },
            )
            if is_pk:
                _add_primary_key_columns(table, [col_name])
            if "@unique" in attrs:
                _add_unique_constraint(table, [col_name])

        for fk_item in pending_fks:
            _add_foreign_key(table, fk_item)


def _normalize_prisma_referential_action(action: str) -> str:
    """Converte ações referenciais Prisma (ex.: SetNull) para formato SQL padrão."""
    mapping = {
        "cascade": "CASCADE",
        "restrict": "RESTRICT",
        "noaction": "NO ACTION",
        "setnull": "SET NULL",
        "setdefault": "SET DEFAULT",
    }
    return mapping.get(action.lower(), action.upper())


def _parse_python_orm_file(
    file_path: Path,
    rel_posix: str,
    tables_by_key: dict[str, dict[str, Any]],
) -> None:
    """Detecção leve de modelos SQLAlchemy e Django em arquivos `.py`."""
    content = _read_source_text_safe(file_path)
    if content is None:
        return

    if "__tablename__" in content:
        for cls_match in _SQLALCHEMY_CLASS_RE.finditer(content):
            body = cls_match.group("body")
            tname_match = _SQLALCHEMY_TABLENAME_RE.search(body)
            if not tname_match:
                continue
            table_name = tname_match.group(1)
            line_no = content[: cls_match.start()].count("\n") + 1
            table = _ensure_table(
                tables_by_key,
                name=table_name,
                location=f"{rel_posix}:{line_no}",
                source="orm_model",
                confidence="INFERRED",
            )
            for col_match in _SQLALCHEMY_COL_RE.finditer(body):
                col_name = col_match.group(1)
                args_str = col_match.group(2)
                raw_type = _infer_sqlalchemy_type(args_str)
                type_meta = parse_sql_type_metadata(raw_type)
                is_pk = "primary_key=True" in args_str.replace(" ", "")
                nullable = not is_pk and "nullable=False" not in args_str.replace(" ", "")
                fk_m = re.search(r"""ForeignKey\s*\(\s*['"]([^'"]+)['"]\s*\)""", args_str)
                fk_target = fk_m.group(1) if fk_m else None
                _upsert_column(
                    table,
                    {
                        "name": col_name,
                        "raw_type": type_meta["raw_type"],
                        "canonical_type": type_meta["canonical_type"],
                        "length": type_meta["length"],
                        "precision": type_meta["precision"],
                        "scale": type_meta["scale"],
                        "nullable": nullable,
                        "default": None,
                        "is_pk": is_pk,
                        "fk_target": fk_target,
                    },
                )
                if is_pk:
                    _add_primary_key_columns(table, [col_name])
                if fk_target and "." in fk_target:
                    ref_t, ref_c = fk_target.rsplit(".", 1)
                    _add_foreign_key(
                        table,
                        {"columns": [col_name], "ref_table": ref_t, "ref_columns": [ref_c]},
                    )

    if "models.Model" in content:
        for cls_match in _DJANGO_MODEL_RE.finditer(content):
            cls_name = cls_match.group(1)
            body = cls_match.group("body")
            db_table_m = re.search(r"""db_table\s*=\s*['"]([^'"]+)['"]""", body)
            table_name = db_table_m.group(1) if db_table_m else cls_name.lower()
            line_no = content[: cls_match.start()].count("\n") + 1
            table = _ensure_table(
                tables_by_key,
                name=table_name,
                location=f"{rel_posix}:{line_no}",
                source="orm_model",
                confidence="INFERRED",
            )
            for fm in _DJANGO_FIELD_RE.finditer(body):
                col_name = fm.group(1)
                field_cls = fm.group(2)
                args_str = fm.group(3)
                type_meta = _map_django_field(field_cls, args_str)
                is_pk = "primary_key=True" in args_str.replace(" ", "") or field_cls in {
                    "AutoField",
                    "BigAutoField",
                }
                nullable = "null=True" in args_str.replace(" ", "") and not is_pk
                _upsert_column(
                    table,
                    {
                        "name": col_name,
                        "raw_type": type_meta["raw_type"],
                        "canonical_type": type_meta["canonical_type"],
                        "length": type_meta["length"],
                        "precision": type_meta["precision"],
                        "scale": type_meta["scale"],
                        "nullable": nullable,
                        "default": None,
                        "is_pk": is_pk,
                        "fk_target": None,
                    },
                )
                if is_pk:
                    _add_primary_key_columns(table, [col_name])


def _infer_sqlalchemy_type(args_str: str) -> str:
    """Infere uma assinatura SQL representativa a partir de argumentos `Column(...)`."""
    mapping = (
        (r"String\s*\(\s*(\d+)\s*\)", lambda m: f"VARCHAR({m.group(1)})"),
        (r"(?:Numeric|DECIMAL)\s*\(\s*(\d+)\s*,\s*(\d+)\s*\)", lambda m: f"NUMERIC({m.group(1)},{m.group(2)})"),
        (r"\bUUID\b", lambda _: "UUID"),
        (r"\bBigInteger\b", lambda _: "BIGINT"),
        (r"\bInteger\b", lambda _: "INTEGER"),
        (r"\bBoolean\b", lambda _: "BOOLEAN"),
        (r"\bDateTime\b", lambda _: "TIMESTAMP"),
        (r"\bDate\b", lambda _: "DATE"),
        (r"\bText\b", lambda _: "TEXT"),
        (r"\bJSONB?\b", lambda _: "JSONB"),
        (r"\bFloat\b", lambda _: "DOUBLE PRECISION"),
        (r"\bString\b", lambda _: "VARCHAR"),
    )
    for pattern, builder in mapping:
        m = re.search(pattern, args_str)
        if m:
            return builder(m)
    return "VARCHAR"


def _map_django_field(field_cls: str, args_str: str) -> dict[str, Any]:
    """Mapeia campos Django ORM para metadados canônicos de coluna."""
    max_len_m = re.search(r"max_length\s*=\s*(\d+)", args_str)
    digits_m = re.search(r"max_digits\s*=\s*(\d+)", args_str)
    places_m = re.search(r"decimal_places\s*=\s*(\d+)", args_str)

    if field_cls in {"CharField", "EmailField", "SlugField", "URLField"}:
        length = int(max_len_m.group(1)) if max_len_m else None
        raw = f"VARCHAR({length})" if length else "VARCHAR"
        return parse_sql_type_metadata(raw)
    if field_cls == "DecimalField":
        prec = int(digits_m.group(1)) if digits_m else 10
        scale = int(places_m.group(1)) if places_m else 2
        return parse_sql_type_metadata(f"NUMERIC({prec},{scale})")
    if field_cls in {"IntegerField", "PositiveIntegerField", "SmallIntegerField", "AutoField"}:
        return parse_sql_type_metadata("INTEGER")
    if field_cls in {"BigIntegerField", "BigAutoField"}:
        return parse_sql_type_metadata("BIGINT")
    if field_cls == "BooleanField":
        return parse_sql_type_metadata("BOOLEAN")
    if field_cls == "TextField":
        return parse_sql_type_metadata("TEXT")
    if field_cls == "DateField":
        return parse_sql_type_metadata("DATE")
    if field_cls == "DateTimeField":
        return parse_sql_type_metadata("TIMESTAMP")
    if field_cls == "UUIDField":
        return parse_sql_type_metadata("UUID")
    if field_cls == "JSONField":
        return parse_sql_type_metadata("JSONB")
    if field_cls == "FloatField":
        return parse_sql_type_metadata("DOUBLE PRECISION")
    return parse_sql_type_metadata(field_cls)


def _parse_typeorm_file(
    file_path: Path,
    rel_posix: str,
    tables_by_key: dict[str, dict[str, Any]],
) -> None:
    """Detecção leve de entidades TypeORM (`@Entity` / `@Column`) em arquivos `.ts`."""
    content = _read_source_text_safe(file_path)
    if content is None:
        return

    if "@Entity" not in content:
        return

    for ent_match in _TYPEORM_ENTITY_RE.finditer(content):
        entity_args = ent_match.group(1)
        class_name = ent_match.group(2)
        body = ent_match.group("body")
        name_m = re.search(r"""['"]([A-Za-z_][A-Za-z0-9_.-]*)['"]""", entity_args)
        table_name = name_m.group(1) if name_m else class_name.lower()
        line_no = content[: ent_match.start()].count("\n") + 1

        table = _ensure_table(
            tables_by_key,
            name=table_name,
            location=f"{rel_posix}:{line_no}",
            source="orm_model",
            confidence="INFERRED",
        )
        for col_m in _TYPEORM_COL_RE.finditer(body):
            decorator = col_m.group(1)
            dec_args = col_m.group(2)
            prop_name = col_m.group(3)
            ts_type = col_m.group(4).strip().lower()

            is_pk = decorator in {"PrimaryGeneratedColumn", "PrimaryColumn"}
            type_m = re.search(r"""type\s*:\s*['"]([^'"]+)['"]""", dec_args)
            len_m = re.search(r"length\s*:\s*(\d+)", dec_args)
            prec_m = re.search(r"precision\s*:\s*(\d+)", dec_args)
            scale_m = re.search(r"scale\s*:\s*(\d+)", dec_args)

            if type_m:
                raw_type = type_m.group(1).upper()
                if prec_m and scale_m:
                    raw_type = f"{raw_type}({prec_m.group(1)},{scale_m.group(1)})"
                elif len_m:
                    raw_type = f"{raw_type}({len_m.group(1)})"
            elif "uuid" in dec_args.lower():
                raw_type = "UUID"
            elif "number" in ts_type:
                raw_type = "INTEGER"
            elif "boolean" in ts_type:
                raw_type = "BOOLEAN"
            elif "date" in ts_type:
                raw_type = "TIMESTAMP"
            else:
                raw_type = f"VARCHAR({len_m.group(1)})" if len_m else "VARCHAR"

            type_meta = parse_sql_type_metadata(raw_type)
            nullable = "nullable:true" in dec_args.replace(" ", "") and not is_pk
            _upsert_column(
                table,
                {
                    "name": prop_name,
                    "raw_type": type_meta["raw_type"],
                    "canonical_type": type_meta["canonical_type"],
                    "length": type_meta["length"],
                    "precision": type_meta["precision"],
                    "scale": type_meta["scale"],
                    "nullable": nullable,
                    "default": None,
                    "is_pk": is_pk,
                    "fk_target": None,
                },
            )
            if is_pk:
                _add_primary_key_columns(table, [prop_name])


def _merge_extra_tables(
    tables_by_key: dict[str, dict[str, Any]],
    extra_tables: list[dict[str, Any]],
) -> None:
    """Mescla tabelas adicionais (vindas de adaptadores) sem duplicar nem perder colunas."""
    for raw_table in extra_tables:
        name = str(raw_table.get("name", "")).strip()
        if not name or name.startswith("/") or "://" in name:
            continue

        origin = raw_table.get("origin") or {"source": "embedded_sql", "location": "adapter:unknown"}
        source = str(origin.get("source") or "embedded_sql")
        location = str(origin.get("location") or "adapter:unknown")
        confidence = str(raw_table.get("confidence") or "INFERRED")
        schema = raw_table.get("schema")

        table = _ensure_table(
            tables_by_key,
            name=name,
            location=location,
            source=source,
            schema=str(schema) if schema else None,
            confidence=confidence,
        )
        if raw_table.get("description") and not table.get("description"):
            table["description"] = str(raw_table["description"])

        for raw_col in raw_table.get("columns") or []:
            col_name = str(raw_col.get("name", "")).strip()
            if not col_name:
                continue
            raw_type = str(raw_col.get("raw_type") or "UNKNOWN").strip() or "UNKNOWN"
            inferred_meta = parse_sql_type_metadata(raw_type)
            col_entry: dict[str, Any] = {
                "name": col_name,
                "raw_type": raw_type,
                "canonical_type": str(
                    raw_col.get("canonical_type") or inferred_meta["canonical_type"]
                ),
                "length": raw_col.get("length")
                if raw_col.get("length") is not None
                else inferred_meta["length"],
                "precision": raw_col.get("precision")
                if raw_col.get("precision") is not None
                else inferred_meta["precision"],
                "scale": raw_col.get("scale")
                if raw_col.get("scale") is not None
                else inferred_meta["scale"],
                "nullable": bool(raw_col.get("nullable", True)),
                "default": raw_col.get("default"),
                "is_pk": bool(raw_col.get("is_pk", False)),
                "fk_target": raw_col.get("fk_target"),
            }
            if raw_col.get("notes"):
                col_entry["notes"] = str(raw_col["notes"])
            _upsert_column(table, col_entry)

        if raw_table.get("primary_key"):
            _add_primary_key_columns(table, [str(c) for c in raw_table["primary_key"] if str(c)])

        for fk in raw_table.get("foreign_keys") or []:
            if fk.get("columns") and fk.get("ref_table") and fk.get("ref_columns"):
                cleaned_fk: dict[str, Any] = {
                    "columns": [str(c) for c in fk["columns"]],
                    "ref_table": str(fk["ref_table"]),
                    "ref_columns": [str(c) for c in fk["ref_columns"]],
                }
                if fk.get("name"):
                    cleaned_fk["name"] = str(fk["name"])
                if fk.get("on_delete"):
                    cleaned_fk["on_delete"] = str(fk["on_delete"])
                if fk.get("on_update"):
                    cleaned_fk["on_update"] = str(fk["on_update"])
                _add_foreign_key(table, cleaned_fk)

        for uq in raw_table.get("unique_constraints") or []:
            if uq.get("columns"):
                _add_unique_constraint(
                    table,
                    [str(c) for c in uq["columns"]],
                    name=str(uq["name"]) if uq.get("name") else None,
                )

        for chk in raw_table.get("check_constraints") or []:
            if chk.get("expression"):
                _add_check_constraint(
                    table,
                    str(chk["expression"]),
                    name=str(chk["name"]) if chk.get("name") else None,
                )

        for idx in raw_table.get("indexes") or []:
            if idx.get("columns"):
                _add_index(
                    table,
                    [str(c) for c in idx["columns"]],
                    name=str(idx["name"]) if idx.get("name") else None,
                    unique=bool(idx.get("unique", False)),
                    where=str(idx["where"]) if idx.get("where") else None,
                )


def _normalize_embedded_queries(extra_queries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Deduplica, valida e ordena consultas SQL embutidas para `data-catalog.schema.json`."""
    valid_kinds = {"select", "insert", "update", "delete", "exec", "unknown"}
    seen: set[tuple[str, str]] = set()
    normalized: list[dict[str, Any]] = []

    for item in extra_queries:
        origin = item.get("origin") or {"source": "embedded_sql", "location": "unknown"}
        location = str(origin.get("location") or "unknown")
        source = str(origin.get("source") or "embedded_sql")
        snippet = " ".join(str(item.get("sql_snippet") or "").split())
        tables = sorted(
            {
                str(t).strip()
                for t in (item.get("tables") or [])
                if str(t).strip()
                and not str(t).strip().startswith("/")
                and "://" not in str(t).strip()
            }
        )
        dedup_key = (location.lower(), snippet.lower() if snippet else ",".join(tables).lower())
        if dedup_key in seen:
            continue
        seen.add(dedup_key)

        raw_kind = str(item.get("kind") or "unknown").lower()
        kind = raw_kind if raw_kind in valid_kinds else "unknown"
        entry: dict[str, Any] = {
            "id": str(item.get("id") or f"QRY-{len(normalized) + 1:03d}"),
            "origin": {"source": source, "location": location},
            "kind": kind,
            "tables": tables,
        }
        if snippet:
            entry["sql_snippet"] = snippet
        normalized.append(entry)

    # Garante IDs únicos e ordenação determinística por localização e snippet.
    normalized.sort(
        key=lambda q: (q["origin"]["location"], q.get("sql_snippet", ""), ",".join(q["tables"]))
    )
    for seq, entry in enumerate(normalized, start=1):
        entry["id"] = f"QRY-{seq:03d}"
    return normalized


def _sanitize_table_for_schema(table: dict[str, Any]) -> dict[str, Any]:
    """Garante conformidade estrita da tabela com `schemas/data-catalog.schema.json`."""
    clean_columns: list[dict[str, Any]] = []
    for col in table.get("columns", []):
        c_dict: dict[str, Any] = {
            "name": str(col["name"]),
            "raw_type": str(col.get("raw_type") or "UNKNOWN"),
            "canonical_type": str(col.get("canonical_type") or "unknown"),
            "length": col.get("length")
            if isinstance(col.get("length"), int) and col["length"] >= 1
            else None,
            "precision": col.get("precision")
            if isinstance(col.get("precision"), int) and col["precision"] >= 1
            else None,
            "scale": col.get("scale")
            if isinstance(col.get("scale"), int) and col["scale"] >= 0
            else None,
            "nullable": bool(col.get("nullable", True)),
            "default": col.get("default"),
            "is_pk": bool(col.get("is_pk", False)),
            "fk_target": col.get("fk_target"),
        }
        if col.get("notes"):
            c_dict["notes"] = str(col["notes"])
        clean_columns.append(c_dict)

    result: dict[str, Any] = {
        "name": str(table["name"]),
        "origin": {
            "source": str(table["origin"]["source"]),
            "location": str(table["origin"]["location"]),
        },
        "confidence": str(table["confidence"]),
        "columns": clean_columns,
        "primary_key": list(table.get("primary_key") or []),
        "foreign_keys": list(table.get("foreign_keys") or []),
        "unique_constraints": list(table.get("unique_constraints") or []),
        "check_constraints": list(table.get("check_constraints") or []),
        "indexes": list(table.get("indexes") or []),
    }
    if table.get("schema"):
        result["schema"] = str(table["schema"])
    if table.get("description"):
        result["description"] = str(table["description"])
    return result


def extract_static_data_catalog(
    working_root: Path,
    project: str,
    adapter_name: str = "default_atlas",
    extra_tables: list[dict[str, Any]] | None = None,
    extra_queries: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Extrai o catálogo As-Is de banco de dados a partir de DDL, migrations e ORMs locais."""
    resolved_root = working_root.resolve()
    tables_by_key: dict[str, dict[str, Any]] = {}
    views: list[dict[str, Any]] = []
    programmables: list[dict[str, Any]] = []
    collected_sql_chunks: list[str] = []

    if resolved_root.exists() and resolved_root.is_dir():
        all_files: list[Path] = []
        for current_root, dirnames, filenames in os.walk(resolved_root):
            dirnames[:] = sorted(d for d in dirnames if d not in IGNORED_DIRS)
            base = Path(current_root)
            for filename in sorted(filenames):
                all_files.append(base / filename)
        all_files.sort(key=lambda p: p.relative_to(resolved_root).as_posix())

        # Primeira passagem: DDL/migrations SQL têm precedência de fonte de verdade física.
        for file_path in all_files:
            rel_posix = file_path.relative_to(resolved_root).as_posix()
            suffix = file_path.suffix.lower()
            if suffix == ".sql":
                sql_chunk = _parse_sql_file(
                    file_path, rel_posix, tables_by_key, views, programmables
                )
                if sql_chunk:
                    collected_sql_chunks.append(sql_chunk)

        # Segunda passagem: schemas ORM declarativos (Prisma, SQLAlchemy, Django, TypeORM).
        for file_path in all_files:
            rel_posix = file_path.relative_to(resolved_root).as_posix()
            suffix = file_path.suffix.lower()
            if suffix == ".prisma":
                _parse_prisma_file(file_path, rel_posix, tables_by_key)
            elif suffix == ".py":
                _parse_python_orm_file(file_path, rel_posix, tables_by_key)
            elif suffix == ".ts":
                _parse_typeorm_file(file_path, rel_posix, tables_by_key)

    if extra_tables:
        _merge_extra_tables(tables_by_key, extra_tables)

    embedded_queries = _normalize_embedded_queries(extra_queries or [])
    sql_dialect = _detect_sql_dialect("\n".join(collected_sql_chunks))

    ordered_tables = [
        _sanitize_table_for_schema(tables_by_key[key]) for key in sorted(tables_by_key)
    ]
    ordered_views = sorted(views, key=lambda v: v["name"].lower())
    ordered_programmables = sorted(
        programmables, key=lambda p: (p["kind"], p["name"].lower())
    )

    project_name = project.strip() or resolved_root.name or "legacy-project"
    return {
        "version": 1,
        "project": project_name,
        "source_adapter": adapter_name or "default_atlas",
        "sql_dialect": sql_dialect,
        "tables": ordered_tables,
        "views": ordered_views,
        "programmables": ordered_programmables,
        "embedded_queries": embedded_queries,
    }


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
    """Formata um valor `default` de `target-data-model.yaml` para DDL SQL seguro."""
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


def _topological_sort_tables(
    tables: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], set[tuple[str, str]]]:
    """Ordena tabelas topologicamente por dependências de FK (Kahn determinístico).

    Retorna `(tabelas_ordenadas, arestas_ciclicas)` onde `arestas_ciclicas` contém pares
    `(tabela_origem, tabela_destino)` cujas FKs devem ser emitidas via `ALTER TABLE` ao final.
    """
    by_name: dict[str, dict[str, Any]] = {t["name"]: t for t in tables}
    in_degree: dict[str, int] = {name: 0 for name in by_name}
    dependents: dict[str, set[str]] = {name: set() for name in by_name}

    for table in tables:
        src = table["name"]
        deps_for_src: set[str] = set()
        for fk in table.get("foreign_keys") or []:
            if fk.get("external_boundary"):
                continue
            ref_table = str(fk.get("ref_table") or "")
            if ref_table in by_name and ref_table != src:
                deps_for_src.add(ref_table)
        for dep in deps_for_src:
            dependents[dep].add(src)
            in_degree[src] += 1

    ready: list[str] = [name for name, deg in in_degree.items() if deg == 0]
    heapq.heapify(ready)

    ordered_names: list[str] = []
    while ready:
        current = heapq.heappop(ready)
        ordered_names.append(current)
        for child in sorted(dependents[current]):
            in_degree[child] -= 1
            if in_degree[child] == 0:
                heapq.heappush(ready, child)

    deferred_edges: set[tuple[str, str]] = set()
    if len(ordered_names) < len(by_name):
        placed = set(ordered_names)
        remaining = sorted(name for name in by_name if name not in placed)
        # Empilha tabelas restantes em ordem alfabética e adia FKs que ainda não foram criadas.
        created_so_far = set(ordered_names)
        for name in remaining:
            for fk in by_name[name].get("foreign_keys") or []:
                if fk.get("external_boundary"):
                    continue
                ref_table = str(fk.get("ref_table") or "")
                if ref_table in by_name and ref_table != name and ref_table not in created_so_far:
                    deferred_edges.add((name, ref_table))
            ordered_names.append(name)
            created_so_far.add(name)

    return [by_name[name] for name in ordered_names], deferred_edges


def _format_fk_constraint_clause(fk: dict[str, Any]) -> str:
    """Formata uma cláusula `FOREIGN KEY` com nome e ações referenciais."""
    cols = ", ".join(fk["columns"])
    ref_cols = ", ".join(fk["ref_columns"])
    prefix = f"CONSTRAINT {fk['name']} " if fk.get("name") else ""
    clause = f"{prefix}FOREIGN KEY ({cols}) REFERENCES {fk['ref_table']} ({ref_cols})"
    if fk.get("on_delete"):
        clause += f" ON DELETE {fk['on_delete']}"
    if fk.get("on_update"):
        clause += f" ON UPDATE {fk['on_update']}"
    return clause


def generate_target_schema_sql(
    target_model: dict[str, Any],
    table_filter: set[str] | None = None,
) -> str:
    """Compila DDL SQL executável e ordenado topologicamente a partir de `target-data-model.yaml`."""
    project = str(target_model.get("project") or "target-project")
    dialect = str(target_model.get("sql_dialect") or "postgresql")
    all_tables: list[dict[str, Any]] = list(target_model.get("tables") or [])
    all_views: list[dict[str, Any]] = list(target_model.get("views_and_projections") or [])

    filter_lower = {name.lower() for name in table_filter} if table_filter is not None else None
    if filter_lower is not None:
        selected_tables = [t for t in all_tables if t["name"].lower() in filter_lower]
        selected_views = [
            v
            for v in all_views
            if v["name"].lower() in filter_lower
            or (
                v.get("source_tables")
                and all(src.lower() in filter_lower for src in v["source_tables"])
            )
        ]
    else:
        selected_tables = all_tables
        selected_views = all_views

    ordered_tables, deferred_edges = _topological_sort_tables(selected_tables)

    lines: list[str] = [
        "-- =============================================================================",
        f"-- Target Database Schema (DDL) — {_sanitize_sql_comment(project)}",
        f"-- Dialect: {_sanitize_sql_comment(dialect)}",
    ]
    if filter_lower is not None:
        filtered_names = ", ".join(sorted(table_filter or set())) or "(nenhuma)"
        lines.append(f"-- Scope: Slice Delta ({_sanitize_sql_comment(filtered_names)})")
    else:
        lines.append(
            f"-- Scope: Full Application ({len(ordered_tables)} tables, {len(selected_views)} views/projections)"
        )
    lines.append(
        "-- ============================================================================="
    )
    lines.append("")

    deferred_fk_statements: list[str] = []

    for table in ordered_tables:
        t_name = table["name"]
        b_ctx = table.get("bounded_context", "")
        desc = _sanitize_sql_comment(table.get("description") or "")
        lines.append(
            f"-- Table: {_sanitize_sql_comment(t_name)} (bounded_context: {_sanitize_sql_comment(b_ctx)})"
        )
        if desc:
            lines.append(f"-- {desc}")

        table_lines: list[str] = []
        existing_check_exprs = " ".join(
            str(chk.get("expression", "")).lower() for chk in (table.get("check_constraints") or [])
        )

        for col in table.get("columns") or []:
            col_parts = [col["name"], col["sql_type"]]
            if not col.get("nullable", True):
                col_parts.append("NOT NULL")
            if col.get("default") is not None:
                col_parts.append(f"DEFAULT {_format_sql_default(col['default'])}")
            table_lines.append("    " + " ".join(col_parts))

        pk_cols = table.get("primary_key") or []
        if pk_cols:
            table_lines.append(
                f"    CONSTRAINT pk_{t_name} PRIMARY KEY ({', '.join(pk_cols)})"
            )

        for idx_u, uq in enumerate(table.get("unique_constraints") or [], start=1):
            uq_name = uq.get("name") or f"uq_{t_name}_{idx_u}"
            table_lines.append(f"    CONSTRAINT {uq_name} UNIQUE ({', '.join(uq['columns'])})")

        external_notes: list[str] = []
        for fk in table.get("foreign_keys") or []:
            if fk.get("external_boundary"):
                ext_cols = _sanitize_sql_comment(", ".join(fk["columns"]))
                ext_ref_table = _sanitize_sql_comment(fk["ref_table"])
                ext_ref_cols = _sanitize_sql_comment(", ".join(fk["ref_columns"]))
                external_notes.append(
                    f"-- External boundary FK: ({ext_cols}) -> "
                    f"{ext_ref_table}({ext_ref_cols})"
                )
                continue
            ref_table = str(fk["ref_table"])
            if (t_name, ref_table) in deferred_edges:
                deferred_fk_statements.append(
                    f"ALTER TABLE {t_name} ADD {_format_fk_constraint_clause(fk)};"
                )
                continue
            table_lines.append(f"    {_format_fk_constraint_clause(fk)}")

        for idx_c, chk in enumerate(table.get("check_constraints") or [], start=1):
            chk_name = chk.get("name") or f"chk_{t_name}_{idx_c}"
            table_lines.append(f"    CONSTRAINT {chk_name} CHECK ({chk['expression']})")

        # Emite CHECK para allowed_values quando ainda não coberto em check_constraints.
        for col in table.get("columns") or []:
            allowed = col.get("allowed_values") or []
            if allowed and col["name"].lower() not in existing_check_exprs:
                quoted = ", ".join("'" + str(v).replace("'", "''") + "'" for v in allowed)
                table_lines.append(
                    f"    CONSTRAINT chk_{t_name}_{col['name']}_allowed "
                    f"CHECK ({col['name']} IN ({quoted}))"
                )

        lines.append(f"CREATE TABLE {t_name} (")
        lines.append(",\n".join(table_lines))
        lines.append(");")
        lines.extend(external_notes)

        for idx in table.get("indexes") or []:
            unique_kw = "UNIQUE " if idx.get("unique") else ""
            idx_cols = ", ".join(idx["columns"])
            where_sql = f" WHERE {idx['where']}" if idx.get("where") else ""
            lines.append(f"CREATE {unique_kw}INDEX {idx['name']} ON {t_name} ({idx_cols}){where_sql};")

        lines.append("")

    if deferred_fk_statements:
        lines.append("-- Deferred Foreign Keys (cyclic references resolved safely)")
        lines.extend(deferred_fk_statements)
        lines.append("")

    for view in selected_views:
        v_name = view["name"]
        v_kind = view["kind"]
        sql_def = str(view["sql_definition"]).strip().rstrip(";")
        sources = ", ".join(view.get("source_tables") or [])
        lines.append(
            f"-- {_sanitize_sql_comment(v_kind)}: {_sanitize_sql_comment(v_name)} "
            f"(sources: {_sanitize_sql_comment(sources)})"
        )
        if view.get("refresh_strategy"):
            lines.append(
                f"-- refresh_strategy: {_sanitize_sql_comment(view['refresh_strategy'])}"
            )

        if v_kind == "materialized_view":
            if re.match(r"^\s*CREATE\b", sql_def, re.IGNORECASE):
                lines.append(f"{sql_def};")
            else:
                lines.append(f"CREATE MATERIALIZED VIEW {v_name} AS\n{sql_def};")
        elif v_kind == "view":
            if re.match(r"^\s*CREATE\b", sql_def, re.IGNORECASE):
                lines.append(f"{sql_def};")
            else:
                lines.append(f"CREATE OR REPLACE VIEW {v_name} AS\n{sql_def};")
        else:
            # read_table_projection
            if re.match(r"^\s*CREATE\b", sql_def, re.IGNORECASE):
                lines.append(f"{sql_def};")
            else:
                proj_cols = view.get("columns") or []
                if proj_cols:
                    col_defs = ",\n".join(f"    {c['name']} {c['sql_type']}" for c in proj_cols)
                    lines.append(f"CREATE TABLE {v_name} (\n{col_defs}\n);")
                normalized_proj_sql = sql_def.replace("\r\n", "\n").replace("\r", "\n")
                commented_proj = "\n".join(
                    f"-- {proj_line}" for proj_line in normalized_proj_sql.split("\n")
                )
                lines.append(f"-- Projection query:\n{commented_proj}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def _escape_md_cell(value: Any) -> str:
    """Escapa pipes e quebras de linha para uso seguro em células de tabelas Markdown."""
    if value is None:
        return "—"
    text = str(value).strip()
    if not text:
        return "—"
    return text.replace("|", "\\|").replace("\n", " ")


def render_data_dictionary_markdown(target_model: dict[str, Any]) -> str:
    """Renderiza dicionário de dados completo em Markdown a partir de `target-data-model.yaml`."""
    project = str(target_model.get("project") or "target-project")
    dialect = str(target_model.get("sql_dialect") or "postgresql")
    tables: list[dict[str, Any]] = list(target_model.get("tables") or [])
    views: list[dict[str, Any]] = list(target_model.get("views_and_projections") or [])
    seeds: list[dict[str, Any]] = list(target_model.get("seed_datasets") or [])

    lines: list[str] = [
        f"# Dicionário de Dados — {project}",
        "",
        f"- **Dialeto SQL:** `{dialect}`",
        f"- **Total de Tabelas:** {len(tables)}",
        f"- **Total de Views e Projeções:** {len(views)}",
        "",
    ]

    for table in tables:
        t_name = table["name"]
        b_ctx = table.get("bounded_context", "—")
        desc = (table.get("description") or "").strip() or "Sem descrição informada."
        pk_str = ", ".join(f"`{c}`" for c in (table.get("primary_key") or [])) or "—"

        lines.extend(
            [
                f"## `{t_name}`",
                "",
                f"- **Bounded Context:** `{b_ctx}`",
                f"- **Descrição:** {desc}",
                f"- **Chave Primária (PK):** {pk_str}",
                "",
                "| Coluna | Tipo SQL | Tipo Lógico | Tam / Prec / Escala | Nullable | Default | Fórmula Derivada | Descrição |",
                "| --- | --- | --- | --- | --- | --- | --- | --- |",
            ]
        )

        for col in table.get("columns") or []:
            dim_parts: list[str] = []
            if col.get("length") is not None:
                dim_parts.append(f"len={col['length']}")
            if col.get("precision") is not None:
                scale_part = f",{col['scale']}" if col.get("scale") is not None else ""
                dim_parts.append(f"({col['precision']}{scale_part})")
            dim_str = " ".join(dim_parts) or "—"
            nullable_str = "Sim" if col.get("nullable", True) else "Não"
            default_str = f"`{col['default']}`" if col.get("default") is not None else "—"
            derived_str = f"`{col['derived_formula']}`" if col.get("derived_formula") else "—"
            col_desc = col.get("description") or ""
            if col.get("allowed_values"):
                allowed_txt = ", ".join(str(v) for v in col["allowed_values"])
                col_desc = f"{col_desc} (valores: {allowed_txt})".strip()

            lines.append(
                f"| `{_escape_md_cell(col['name'])}` "
                f"| `{_escape_md_cell(col['sql_type'])}` "
                f"| `{_escape_md_cell(col['logical_type'])}` "
                f"| {_escape_md_cell(dim_str)} "
                f"| {nullable_str} "
                f"| {_escape_md_cell(default_str)} "
                f"| {_escape_md_cell(derived_str)} "
                f"| {_escape_md_cell(col_desc)} |"
            )
        lines.append("")

        fks = table.get("foreign_keys") or []
        if fks:
            lines.append("### Chaves Estrangeiras (FKs)")
            lines.append("")
            for fk in fks:
                fk_name = f"`{fk['name']}`: " if fk.get("name") else ""
                actions: list[str] = []
                if fk.get("on_delete"):
                    actions.append(f"ON DELETE {fk['on_delete']}")
                if fk.get("on_update"):
                    actions.append(f"ON UPDATE {fk['on_update']}")
                if fk.get("external_boundary"):
                    actions.append("EXTERNAL BOUNDARY")
                action_suffix = f" ({', '.join(actions)})" if actions else ""
                lines.append(
                    f"- {fk_name}`({', '.join(fk['columns'])})` → "
                    f"`{fk['ref_table']}({', '.join(fk['ref_columns'])})`{action_suffix}"
                )
            lines.append("")

        uqs = table.get("unique_constraints") or []
        if uqs:
            lines.append("### Constraints UNIQUE")
            lines.append("")
            for uq in uqs:
                uq_name = f"`{uq['name']}`: " if uq.get("name") else ""
                lines.append(f"- {uq_name}`({', '.join(uq['columns'])})`")
            lines.append("")

        chks = table.get("check_constraints") or []
        if chks:
            lines.append("### Constraints CHECK")
            lines.append("")
            for chk in chks:
                chk_name = f"`{chk['name']}`: " if chk.get("name") else ""
                lines.append(f"- {chk_name}`{chk['expression']}`")
            lines.append("")

        idxs = table.get("indexes") or []
        if idxs:
            lines.append("### Índices")
            lines.append("")
            for idx in idxs:
                uq_tag = " [UNIQUE]" if idx.get("unique") else ""
                where_tag = f" WHERE `{idx['where']}`" if idx.get("where") else ""
                lines.append(
                    f"- `{idx['name']}`{uq_tag}: `({', '.join(idx['columns'])})`{where_tag}"
                )
            lines.append("")

    if views:
        lines.extend(["## Views e Projeções de Leitura", ""])
        for view in views:
            lines.append(f"### `{view['name']}` (`{view['kind']}`)")
            lines.append("")
            lines.append(
                f"- **Tabelas Fonte:** {', '.join(f'`{t}`' for t in view.get('source_tables', []))}"
            )
            if view.get("refresh_strategy"):
                lines.append(f"- **Estratégia de Atualização:** {view['refresh_strategy']}")
            lines.append("")
            if view.get("columns"):
                lines.append("| Coluna | Tipo SQL | Tipo Lógico | Descrição |")
                lines.append("| --- | --- | --- | --- |")
                for vcol in view["columns"]:
                    lines.append(
                        f"| `{_escape_md_cell(vcol['name'])}` "
                        f"| `{_escape_md_cell(vcol['sql_type'])}` "
                        f"| `{_escape_md_cell(vcol['logical_type'])}` "
                        f"| {_escape_md_cell(vcol.get('description'))} |"
                    )
                lines.append("")
            lines.extend(["```sql", str(view["sql_definition"]).strip(), "```", ""])

    if seeds:
        lines.extend(["## Conjuntos de Dados Iniciais (Seeds)", ""])
        for seed in seeds:
            row_count = len(seed.get("rows") or [])
            desc = f" — {seed['description']}" if seed.get("description") else ""
            lines.append(f"- **`{seed['table']}`**: {row_count} registro(s){desc}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def render_data_lineage_markdown(target_model: dict[str, Any]) -> str:
    """Renderiza o mapa completo de linhagem As-Is -> To-Be em tabela Markdown."""
    project = str(target_model.get("project") or "target-project")
    lineage: list[dict[str, Any]] = list(target_model.get("column_lineage") or [])

    counts: dict[str, int] = {}
    for entry in lineage:
        verdict = str(entry.get("verdict") or "UNKNOWN")
        counts[verdict] = counts.get(verdict, 0) + 1

    summary_parts = [f"`{verdict}`: {counts[verdict]}" for verdict in sorted(counts)]
    summary_line = ", ".join(summary_parts) if summary_parts else "Nenhum mapeamento registrado."

    lines: list[str] = [
        f"# Linhagem de Dados (As-Is → To-Be) — {project}",
        "",
        f"- **Total de Mapeamentos:** {len(lineage)}",
        f"- **Resumo por Veredito:** {summary_line}",
        "",
        "| Origem Legada (`legacy_table.legacy_column`) | Veredito | Destino Alvo (`target_table.target_column`) | Regra de Transformação | Divergência Aprovada | Justificativa |",
        "| --- | --- | --- | --- | --- | --- |",
    ]

    for entry in lineage:
        leg_tbl = entry.get("legacy_table")
        leg_col = entry.get("legacy_column")
        legacy_ref = (
            f"`{leg_tbl}.{leg_col}`"
            if leg_tbl and leg_col
            else (f"`{leg_tbl}`" if leg_tbl else "—")
        )

        tgt_tbl = entry.get("target_table")
        tgt_col = entry.get("target_column")
        target_ref = (
            f"`{tgt_tbl}.{tgt_col}`"
            if tgt_tbl and tgt_col
            else (f"`{tgt_tbl}`" if tgt_tbl else "—")
        )

        verdict = str(entry.get("verdict") or "—")
        rule = entry.get("transformation_rule")
        raw_div_id = entry.get("intended_divergence_id")
        div_id = f"`{raw_div_id}`" if raw_div_id else None
        rationale = entry.get("rationale")

        lines.append(
            f"| {_escape_md_cell(legacy_ref)} "
            f"| `{_escape_md_cell(verdict)}` "
            f"| {_escape_md_cell(target_ref)} "
            f"| {_escape_md_cell(rule)} "
            f"| {_escape_md_cell(div_id)} "
            f"| {_escape_md_cell(rationale)} |"
        )

    return "\n".join(lines).rstrip() + "\n"


def _build_arg_parser() -> argparse.ArgumentParser:
    """Constrói o parser CLI standalone de `scripts/data_extractor.py`."""
    parser = argparse.ArgumentParser(
        description="Extrai catálogo estático As-Is de banco de dados (DDL, migrations e ORMs)."
    )
    parser.add_argument(
        "--repo",
        type=Path,
        required=True,
        help="Diretório raiz do repositório legado a inspecionar (somente leitura).",
    )
    parser.add_argument(
        "--project",
        default="",
        help="Nome do projeto (padrão: nome do diretório raiz).",
    )
    parser.add_argument(
        "--adapter",
        default="default_atlas",
        help="Nome do adaptador de origem registrado no catálogo.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emite o catálogo completo em formato JSON UTF-8.",
    )
    return parser


def _format_catalog_text(catalog: dict[str, Any]) -> str:
    """Formata resumo legível do catálogo de dados extraído para saída em terminal."""
    lines = [
        f"Projeto: {catalog['project']}",
        f"Source Adapter: {catalog.get('source_adapter', 'default_atlas')}",
        f"Dialeto SQL: {catalog.get('sql_dialect', 'ansi_sql')}",
        f"Tabelas extraídas: {len(catalog.get('tables', []))}",
        f"Views extraídas: {len(catalog.get('views', []))}",
        f"Procedures/Functions/Triggers: {len(catalog.get('programmables', []))}",
        f"Queries embutidas: {len(catalog.get('embedded_queries', []))}",
    ]
    for tbl in catalog.get("tables", []):
        lines.append(
            f"  - {tbl['name']} ({len(tbl['columns'])} colunas, "
            f"PK={tbl.get('primary_key', [])}, FKs={len(tbl.get('foreign_keys', []))})"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """Ponto de entrada CLI standalone do extrator determinístico de dados."""
    configure_utf8_stdio()
    parser = _build_arg_parser()
    args = parser.parse_args(argv)

    resolved_repo = resolve_user_path(args.repo)
    if not resolved_repo.exists() or not resolved_repo.is_dir():
        print(f"Erro: diretório do repositório não encontrado: {args.repo}", file=sys.stderr)
        return 1

    catalog = extract_static_data_catalog(
        working_root=resolved_repo,
        project=args.project or resolved_repo.name,
        adapter_name=args.adapter,
    )
    if args.as_json:
        print(json.dumps(catalog, ensure_ascii=False, indent=2))
    else:
        print(_format_catalog_text(catalog))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
