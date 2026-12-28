"""Parser determinístico em Python puro para arquivos .dfm (binário TPF0 e texto) e .fmx do Delphi."""

from __future__ import annotations

import math
import re
import struct
from dataclasses import dataclass, field
from decimal import Decimal
from enum import IntEnum
from typing import Any

# Assinatura mágica de 4 bytes que identifica um arquivo .dfm Delphi VCL em formato binário.
DFM_BINARY_MAGIC: bytes = b"TPF0"

# Máscara e prefixo dos filer flags usados em herança visual (inherited/inline/child_pos).
_FILER_FLAG_MASK: int = 0xF0
_FILER_FLAG_INHERITED: int = 0x01
_FILER_FLAG_CHILD_POS: int = 0x02
_FILER_FLAG_INLINE: int = 0x04

# Propriedades de eventos de TDataSet / TAction que não começam com prefixo 'On'.
_DATASET_EVENT_PROPERTIES: frozenset[str] = frozenset(
    {
        "beforeopen",
        "afteropen",
        "beforeclose",
        "afterclose",
        "beforeinsert",
        "afterinsert",
        "beforeedit",
        "afteredit",
        "beforepost",
        "afterpost",
        "beforecancel",
        "aftercancel",
        "beforedelete",
        "afterdelete",
        "beforescroll",
        "afterscroll",
        "beforerefresh",
        "afterrefresh",
        "beforeapplyupdates",
        "afterapplyupdates",
        "beforeexecute",
        "afterexecute",
        "beforegetrecords",
        "aftergetrecords",
    }
)

# Propriedades que carregam comandos SQL ou nomes diretos de tabelas/procedures em componentes Delphi.
_SQL_TEXT_PROP_SUFFIXES: tuple[str, ...] = (
    "sql.strings",
    "selectsql.strings",
    "insertsql.strings",
    "modifysql.strings",
    "deletesql.strings",
    "refreshsql.strings",
    "updatesql.strings",
    "commandtext",
    "selectsql",
    "filtersql",
    "sql",
)
_TABLE_NAME_PROP_SUFFIXES: tuple[str, ...] = (
    "tablename",
    "storedprocname",
)

# Mapa de classes TField persistentes do Delphi (VCL/FireDAC/ADO/dbExpress/IBX) para tipo canônico.
DELPHI_PERSISTENT_FIELD_TYPES: dict[str, str] = {
    "tstringfield": "string",
    "twidestringfield": "string",
    "tfixedcharfield": "string",
    "tfixedwidecharfield": "string",
    "tmemofield": "text",
    "twidememofield": "text",
    "tbcdfield": "decimal",
    "tfmtbcdfield": "decimal",
    "tcurrencyfield": "decimal",
    "tfloatfield": "float",
    "tsinglefield": "float",
    "textendedfield": "float",
    "tintegerfield": "integer",
    "tsmallintfield": "integer",
    "twordfield": "integer",
    "tshortintfield": "integer",
    "tbytefield": "integer",
    "tautoincfield": "integer",
    "tlargeintfield": "bigint",
    "tlongwordfield": "bigint",
    "tbooleanfield": "boolean",
    "tdatefield": "date",
    "ttimefield": "time",
    "tdatetimefield": "timestamp",
    "tsqltimestampfield": "timestamp",
    "tsqltimestampoffsetfield": "timestamp",
    "tblobfield": "binary",
    "tbytesfield": "binary",
    "tvarbytesfield": "binary",
    "tgraphicfield": "binary",
    "tguidfield": "uuid",
}

# Extrai a tabela principal declarada após FROM em uma query SQL.
_PRIMARY_FROM_TABLE_RE: re.Pattern[str] = re.compile(
    r"\bFROM\s+[`\"'\[]?([A-Za-z_][A-Za-z0-9_.$]*)[`\"'\]]?",
    re.IGNORECASE,
)

# Valores literais Delphi que nunca devem ser confundidos com nomes de handlers.
_NON_HANDLER_LITERALS: frozenset[str] = frozenset({"true", "false", "nil"})

# Padrões compilados para parsing de DFM textual e extração de tabelas SQL.
_OBJECT_HEADER_RE: re.Pattern[str] = re.compile(
    r"^(object|inherited|inline)\s+"
    r"(?:(?P<name>[A-Za-z_][A-Za-z0-9_]*)\s*:\s*)?"
    r"(?P<cls>[A-Za-z_][A-Za-z0-9_.]*)"
    r"(?:\s*\[\s*(?P<pos>-?\d+)\s*\])?\s*$",
    re.IGNORECASE,
)
_PROP_ASSIGN_RE: re.Pattern[str] = re.compile(
    r"^(?P<name>[A-Za-z_][A-Za-z0-9_.]*)\s*=\s*(?P<value>.*)$"
)
_IDENT_RE: re.Pattern[str] = re.compile(r"^[A-Za-z_][A-Za-z0-9_.]*$")
_DELPHI_STRING_TOKEN_RE: re.Pattern[str] = re.compile(
    r"'(?:''|[^'])*'|#\$[0-9A-Fa-f]+|#[0-9]+"
)

# Extração determinística de tabelas e procedures em instruções SQL.
SQL_TABLE_EXTRACT_RE: re.Pattern[str] = re.compile(
    r"\b(?:FROM|JOIN|INTO|UPDATE|DELETE\s+FROM|EXEC|EXECUTE)\s+"
    r"[`\"'\[]?([A-Za-z_][A-Za-z0-9_.$]*)[`\"'\]]?",
    re.IGNORECASE,
)
SQL_STOPWORDS: frozenset[str] = frozenset(
    {
        "select",
        "where",
        "values",
        "set",
        "inner",
        "left",
        "right",
        "outer",
        "full",
        "cross",
        "on",
        "as",
        "and",
        "or",
        "not",
        "null",
        "true",
        "false",
        "dual",
        "from",
        "join",
        "into",
        "update",
        "delete",
        "insert",
        "order",
        "group",
        "by",
        "having",
        "union",
        "all",
        "distinct",
        "top",
        "limit",
        "case",
        "when",
        "then",
        "else",
        "end",
        "exists",
        "in",
        "is",
        "like",
        "between",
        "begin",
        "commit",
        "rollback",
        "table",
        "view",
        "index",
        "procedure",
        "function",
        "sp_executesql",
    }
)


class DfmValueType(IntEnum):
    """Enumeração oficial TValueType do RTL Delphi (System.Classes)."""

    VA_NULL = 0
    VA_LIST = 1
    VA_INT8 = 2
    VA_INT16 = 3
    VA_INT32 = 4
    VA_EXTENDED = 5
    VA_STRING = 6
    VA_IDENT = 7
    VA_FALSE = 8
    VA_TRUE = 9
    VA_BINARY = 10
    VA_SET = 11
    VA_LSTRING = 12
    VA_NIL = 13
    VA_COLLECTION = 14
    VA_SINGLE = 15
    VA_CURRENCY = 16
    VA_DATE = 17
    VA_WSTRING = 18
    VA_INT64 = 19
    VA_UTF8STRING = 20


@dataclass(frozen=True)
class DfmIdent:
    """Identificador Delphi sem aspas (ex.: btnAprovarClick, clBtnFace)."""

    value: str


@dataclass(frozen=True)
class DfmSet:
    """Conjunto Delphi delimitado por colchetes (ex.: [fsBold, fsItalic])."""

    items: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class DfmBinary:
    """Bloco binário Delphi delimitado por chaves ({ HEX })."""

    data: bytes


@dataclass
class DfmCollectionItem:
    """Item individual de uma coleção Delphi (vaCollection -> item ... end)."""

    properties: dict[str, Any] = field(default_factory=dict)
    index: int | None = None


@dataclass
class DfmCollection:
    """Coleção Delphi (vaCollection -> < item ... end >)."""

    items: list[DfmCollectionItem] = field(default_factory=list)


@dataclass(frozen=True)
class DfmTypedValue:
    """Wrapper opcional para forçar um TValueType específico na codificação binária TPF0."""

    value_type: DfmValueType
    value: Any


@dataclass
class DfmObject:
    """Nó da árvore de componentes de um formulário ou DataModule Delphi (.dfm/.fmx)."""

    name: str
    class_name: str
    kind: str = "object"
    child_pos: int | None = None
    properties: dict[str, Any] = field(default_factory=dict)
    children: list[DfmObject] = field(default_factory=list)

    @property
    def caption(self) -> str:
        """Retorna o Caption (VCL) ou Text (FMX) decodificado do objeto, ou string vazia."""
        for key in ("Caption", "Text"):
            for prop_name, prop_val in self.properties.items():
                if prop_name.lower() == key.lower() and isinstance(prop_val, str):
                    return prop_val
        return ""

    @property
    def component_count(self) -> int:
        """Conta recursivamente todos os controles e componentes filhos do formulário."""
        return sum(1 + child.component_count for child in self.children)

    def iter_objects(self) -> list[DfmObject]:
        """Retorna este objeto seguido de todos os descendentes em pré-ordem determinística."""
        result: list[DfmObject] = [self]
        for child in self.children:
            result.extend(child.iter_objects())
        return result

    def extract_event_handlers(self) -> list[tuple[str, str, str]]:
        """Extrai tuplas (component_name, event_property, handler_name) de toda a árvore."""
        handlers: list[tuple[str, str, str]] = []
        for obj in self.iter_objects():
            owner = obj.name or obj.class_name
            for prop_name, prop_val in obj.properties.items():
                if not _is_event_property_name(prop_name):
                    continue
                handler_name = _extract_handler_identifier(prop_val)
                if handler_name is not None:
                    handlers.append((owner, prop_name, handler_name))
        return handlers

    def extract_sql_fragments(self) -> list[str]:
        """Coleta comandos SQL declarados em SQL.Strings, CommandText e propriedades equivalentes."""
        fragments: list[str] = []
        for obj in self.iter_objects():
            for prop_name, prop_val in obj.properties.items():
                prop_lower = prop_name.lower()
                if any(
                    prop_lower == suffix or prop_lower.endswith(f".{suffix}")
                    for suffix in _SQL_TEXT_PROP_SUFFIXES
                ):
                    text = _flatten_sql_property_value(prop_val)
                    if text:
                        fragments.append(text)
        return fragments

    def extract_sql_entries(self) -> list[dict[str, Any]]:
        """Retorna fragmentos SQL com metadados do componente proprietário e tabelas."""
        entries: list[dict[str, Any]] = []
        for obj in self.iter_objects():
            owner = obj.name or obj.class_name
            for prop_name, prop_val in obj.properties.items():
                prop_lower = prop_name.lower()
                if any(
                    prop_lower == suffix or prop_lower.endswith(f".{suffix}")
                    for suffix in _SQL_TEXT_PROP_SUFFIXES
                ):
                    text = _flatten_sql_property_value(prop_val)
                    if text.strip():
                        entries.append(
                            {
                                "component": owner,
                                "class_name": obj.class_name,
                                "property": prop_name,
                                "sql": text.strip(),
                                "tables": extract_sql_tables(text),
                            }
                        )
                elif prop_lower == "storedprocname" or prop_lower.endswith(".storedprocname"):
                    proc_name = _normalize_table_identifier(_extract_plain_string(prop_val))
                    if proc_name:
                        entries.append(
                            {
                                "component": owner,
                                "class_name": obj.class_name,
                                "property": prop_name,
                                "sql": f"EXEC {proc_name}",
                                "tables": [proc_name],
                                "is_stored_proc": True,
                            }
                        )
        return entries

    def extract_persistent_fields(self) -> list[dict[str, Any]]:
        """Extrai definições tipadas de TField persistentes (Size, Precision, Required, LookupDataSet)."""
        dataset_primary_table: dict[str, str] = {}
        for obj in self.iter_objects():
            if obj.name:
                primary_tbl = _infer_primary_dataset_table(obj)
                if primary_tbl:
                    dataset_primary_table[obj.name.lower()] = primary_tbl

        fields: list[dict[str, Any]] = []

        def _walk(node: DfmObject, parent: DfmObject | None) -> None:
            cls_lower = node.class_name.lower()
            if cls_lower in DELPHI_PERSISTENT_FIELD_TYPES:
                canonical_type = DELPHI_PERSISTENT_FIELD_TYPES[cls_lower]
                field_name = _extract_plain_string(_get_prop_ci(node.properties, "FieldName"))
                if field_name:
                    size_val = _get_prop_ci(node.properties, "Size")
                    prec_val = _get_prop_ci(node.properties, "Precision")
                    req_val = _get_prop_ci(node.properties, "Required")
                    lookup_ds = _extract_plain_string(
                        _get_prop_ci(node.properties, "LookupDataSet")
                    )
                    lookup_key = _extract_plain_string(
                        _get_prop_ci(node.properties, "LookupKeyFields")
                    )
                    key_fields = _extract_plain_string(
                        _get_prop_ci(node.properties, "KeyFields")
                    )

                    length: int | None = None
                    precision: int | None = None
                    scale: int | None = None

                    if canonical_type in {"string", "binary"}:
                        if isinstance(size_val, int) and size_val >= 1:
                            length = size_val
                    elif canonical_type == "decimal":
                        if isinstance(prec_val, int) and prec_val >= 1:
                            precision = prec_val
                        if isinstance(size_val, int) and size_val >= 0:
                            scale = size_val
                    elif canonical_type == "float":
                        if isinstance(prec_val, int) and prec_val >= 1:
                            precision = prec_val

                    parent_table = _infer_primary_dataset_table(parent) if parent is not None else ""
                    lookup_table = (
                        dataset_primary_table.get(lookup_ds.lower(), "") if lookup_ds else ""
                    )

                    fields.append(
                        {
                            "object_name": node.name,
                            "field_class": node.class_name,
                            "field_name": field_name,
                            "canonical_type": canonical_type,
                            "size": size_val if isinstance(size_val, int) else None,
                            "length": length,
                            "precision": precision,
                            "scale": scale,
                            "required": bool(req_val) if isinstance(req_val, bool) else False,
                            "lookup_dataset": lookup_ds or None,
                            "lookup_table": lookup_table or None,
                            "lookup_key_fields": lookup_key or None,
                            "key_fields": key_fields or None,
                            "dataset_name": parent.name if parent is not None else "",
                            "dataset_class": parent.class_name if parent is not None else "",
                            "table": parent_table or None,
                        }
                    )

            for child in node.children:
                _walk(child, node)

        _walk(self, None)
        return fields

    def extract_referenced_tables(self) -> list[str]:
        """Extrai nomes ordenados e deduplicados de tabelas/procedures referenciadas no DFM."""
        tables: set[str] = set()
        for obj in self.iter_objects():
            for prop_name, prop_val in obj.properties.items():
                prop_lower = prop_name.lower()
                if any(
                    prop_lower == suffix or prop_lower.endswith(f".{suffix}")
                    for suffix in _TABLE_NAME_PROP_SUFFIXES
                ):
                    raw_name = _extract_plain_string(prop_val)
                    if raw_name:
                        cleaned = _normalize_table_identifier(raw_name)
                        if cleaned:
                            tables.add(cleaned)
                elif any(
                    prop_lower == suffix or prop_lower.endswith(f".{suffix}")
                    for suffix in _SQL_TEXT_PROP_SUFFIXES
                ):
                    sql_text = _flatten_sql_property_value(prop_val)
                    tables.update(extract_sql_tables(sql_text))
        return sorted(tables)


def _get_prop_ci(properties: dict[str, Any], target_key: str) -> Any:
    """Busca propriedade de DfmObject de forma case-insensitive."""
    target_lower = target_key.lower()
    for prop_name, prop_val in properties.items():
        if prop_name.lower() == target_lower:
            return prop_val
    return None


def _infer_primary_dataset_table(dataset_obj: DfmObject | None) -> str:
    """Infere a tabela SQL principal de um componente TDataSet via TableName ou FROM."""
    if dataset_obj is None:
        return ""
    for prop_name, prop_val in dataset_obj.properties.items():
        prop_lower = prop_name.lower()
        if prop_lower == "tablename" or prop_lower.endswith(".tablename"):
            cleaned = _normalize_table_identifier(_extract_plain_string(prop_val))
            if cleaned:
                return cleaned
    for prop_name, prop_val in dataset_obj.properties.items():
        prop_lower = prop_name.lower()
        if any(
            prop_lower == suffix or prop_lower.endswith(f".{suffix}")
            for suffix in _SQL_TEXT_PROP_SUFFIXES
        ):
            sql_text = _flatten_sql_property_value(prop_val)
            from_match = _PRIMARY_FROM_TABLE_RE.search(sql_text)
            if from_match:
                cleaned = _normalize_table_identifier(from_match.group(1))
                if cleaned:
                    return cleaned
            tables = extract_sql_tables(sql_text)
            if tables:
                return tables[0]
    return ""


def is_binary_dfm(data: bytes) -> bool:
    """Retorna True se os bytes iniciam com a assinatura binária Delphi VCL 'TPF0'."""
    return data.startswith(DFM_BINARY_MAGIC)


def decode_delphi_bytes(raw: bytes) -> tuple[str, str]:
    """Decodifica bytes de código Delphi em UTF-8 com fallback seguro para cp1252/iso-8859-1.

    Preserva exatamente as quebras de linha e retorna (texto_decodificado, encoding_detectado).
    """
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig"), "utf-8-sig"
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16"), "utf-16"

    try:
        return raw.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        pass

    try:
        return raw.decode("cp1252"), "cp1252"
    except UnicodeDecodeError:
        return raw.decode("iso-8859-1"), "iso-8859-1"


def extract_sql_tables(sql_text: str) -> list[str]:
    """Extrai nomes de tabelas e stored procedures a partir de um trecho SQL."""
    if not sql_text:
        return []
    found: set[str] = set()
    for match in SQL_TABLE_EXTRACT_RE.finditer(sql_text):
        candidate = _normalize_table_identifier(match.group(1))
        if candidate:
            found.add(candidate)
    return sorted(found)


def _normalize_table_identifier(raw: str) -> str | None:
    """Limpa delimitadores de identificador SQL e descarta palavras reservadas."""
    cleaned = raw.strip().strip("`\"'[]").rstrip(";,)")
    if not cleaned:
        return None
    # Em nomes qualificados como dbo.PEDIDOS, verifica se o segmento final não é stopword.
    leaf = cleaned.split(".")[-1]
    if not leaf or leaf.lower() in SQL_STOPWORDS:
        return None
    if cleaned.lower() in SQL_STOPWORDS:
        return None
    return cleaned


def _is_event_property_name(prop_name: str) -> bool:
    """Identifica se o nome da propriedade corresponde a um event handler Delphi."""
    leaf = prop_name.split(".")[-1]
    if leaf.lower() in _DATASET_EVENT_PROPERTIES:
        return True
    return len(leaf) >= 3 and leaf.startswith("On") and leaf[2].isupper()


def _extract_handler_identifier(prop_val: Any) -> str | None:
    """Extrai o identificador de método de um valor de propriedade de evento."""
    if isinstance(prop_val, DfmIdent):
        ident = prop_val.value.strip()
    elif isinstance(prop_val, str):
        ident = prop_val.strip()
    else:
        return None

    if not ident or ident.lower() in _NON_HANDLER_LITERALS:
        return None
    if not _IDENT_RE.match(ident):
        return None
    return ident


def _extract_plain_string(prop_val: Any) -> str:
    """Obtém o valor textual limpo de uma propriedade string ou identificador."""
    if isinstance(prop_val, str):
        return prop_val.strip()
    if isinstance(prop_val, DfmIdent):
        return prop_val.value.strip()
    return ""


def _flatten_sql_property_value(prop_val: Any) -> str:
    """Converte uma lista de linhas SQL.Strings ou string simples em texto SQL único."""
    if isinstance(prop_val, str):
        return prop_val
    if isinstance(prop_val, list):
        parts = [item for item in prop_val if isinstance(item, str)]
        return "\n".join(parts)
    return ""


def _decode_extended80(raw10: bytes) -> float:
    """Decodifica 10 bytes IEEE 754 80-bit extended precision (little-endian x87) em float."""
    if len(raw10) != 10:
        raise ValueError(f"vaExtended requer exatamente 10 bytes, recebidos {len(raw10)}.")

    mantissa, sign_exp = struct.unpack("<QH", raw10)
    sign = -1.0 if (sign_exp & 0x8000) else 1.0
    exp_bits = sign_exp & 0x7FFF

    if exp_bits == 0:
        if mantissa == 0:
            return math.copysign(0.0, sign)
        # Número subnormal de 80 bits: abaixo da faixa de double resulta em 0.0 com sinal.
        try:
            return math.copysign(math.ldexp(float(mantissa), 1 - 16383 - 63), sign)
        except OverflowError:
            return math.copysign(0.0, sign)

    if exp_bits == 0x7FFF:
        # Infinito quando apenas o bit inteiro implícito/explícito está ligado; caso contrário NaN.
        if (mantissa & 0x7FFFFFFFFFFFFFFF) == 0:
            return math.copysign(float("inf"), sign)
        return float("nan")

    unbiased_exp = exp_bits - 16383
    shift = unbiased_exp - 63
    # Protege contra overflow/underflow ao converter 80-bit para IEEE-754 double (64-bit).
    if unbiased_exp > 1023:
        return math.copysign(float("inf"), sign)
    if unbiased_exp < -1075:
        return math.copysign(0.0, sign)
    return sign * math.ldexp(float(mantissa), shift)


def _encode_extended80(value: float) -> bytes:
    """Codifica um float Python para 10 bytes IEEE 754 80-bit extended precision (little-endian)."""
    if math.isnan(value):
        return struct.pack("<QH", 0xC000000000000000, 0x7FFF)

    sign_bit = 0x8000 if math.copysign(1.0, value) < 0 else 0
    if math.isinf(value):
        return struct.pack("<QH", 0x8000000000000000, sign_bit | 0x7FFF)
    if value == 0.0:
        return struct.pack("<QH", 0, sign_bit)

    frac, exp = math.frexp(abs(value))
    # frexp retorna frac em [0.5, 1.0); multiplicar por 2^64 coloca o bit inteiro no bit 63.
    mantissa = int(round(frac * (1 << 64)))
    if mantissa >= (1 << 64):
        mantissa >>= 1
        exp += 1
    exp_bits = (exp - 1) + 16383
    if exp_bits <= 0:
        return struct.pack("<QH", 0, sign_bit)
    if exp_bits >= 0x7FFF:
        return struct.pack("<QH", 0x8000000000000000, sign_bit | 0x7FFF)
    return struct.pack("<QH", mantissa, sign_bit | exp_bits)


def format_delphi_string(value: str) -> str:
    """Formata uma string Python como literal Delphi UTF-8 escapando caracteres de controle."""
    if value == "":
        return "''"

    parts: list[str] = []
    in_quotes = False
    for ch in value:
        code = ord(ch)
        if code < 32 or code == 127:
            if in_quotes:
                parts.append("'")
                in_quotes = False
            parts.append(f"#{code}")
        else:
            if not in_quotes:
                parts.append("'")
                in_quotes = True
            if ch == "'":
                parts.append("''")
            else:
                parts.append(ch)
    if in_quotes:
        parts.append("'")
    return "".join(parts)


def decode_delphi_string_literal(raw_literal: str) -> str:
    """Decodifica literais de string Delphi combinando '...', '' e códigos #nnn / #$xxxx."""
    result: list[str] = []
    for token_match in _DELPHI_STRING_TOKEN_RE.finditer(raw_literal):
        token = token_match.group(0)
        if token.startswith("'"):
            inner = token[1:-1].replace("''", "'")
            result.append(inner)
        elif token.startswith("#$"):
            code = int(token[2:], 16)
            result.append(_decode_delphi_char_code(code))
        elif token.startswith("#"):
            code = int(token[1:], 10)
            result.append(_decode_delphi_char_code(code))
    return "".join(result)


def _decode_delphi_char_code(code: int) -> str:
    """Converte um código numérico #nnn Delphi para caractere Unicode preservando cp1252."""
    if 128 <= code <= 159:
        try:
            return bytes([code]).decode("cp1252")
        except UnicodeDecodeError:
            return chr(code)
    return chr(code)


class _BinaryDfmReader:
    """Leitor sequencial determinístico do formato binário Delphi TPF0."""

    def __init__(self, data: bytes) -> None:
        self._data = data
        self._pos = 0
        self._length = len(data)

    def _ensure(self, count: int) -> None:
        if self._pos + count > self._length:
            raise ValueError(
                f"Stream DFM binário truncado no offset {self._pos}: "
                f"esperados {count} byte(s), disponíveis {self._length - self._pos}."
            )

    def read_bytes(self, count: int) -> bytes:
        self._ensure(count)
        chunk = self._data[self._pos : self._pos + count]
        self._pos += count
        return chunk

    def read_u8(self) -> int:
        return self.read_bytes(1)[0]

    def peek_u8(self) -> int:
        self._ensure(1)
        return self._data[self._pos]

    def read_i8(self) -> int:
        return struct.unpack("<b", self.read_bytes(1))[0]

    def read_i16(self) -> int:
        return struct.unpack("<h", self.read_bytes(2))[0]

    def read_i32(self) -> int:
        return struct.unpack("<i", self.read_bytes(4))[0]

    def read_u32(self) -> int:
        return struct.unpack("<I", self.read_bytes(4))[0]

    def read_i64(self) -> int:
        return struct.unpack("<q", self.read_bytes(8))[0]

    def read_f32(self) -> float:
        return struct.unpack("<f", self.read_bytes(4))[0]

    def read_f64(self) -> float:
        return struct.unpack("<d", self.read_bytes(8))[0]

    def read_short_string(self, encoding: str = "cp1252") -> str:
        length = self.read_u8()
        if length == 0:
            return ""
        raw = self.read_bytes(length)
        return raw.decode(encoding, errors="replace")

    def read_integer_value(self) -> int:
        """Lê um inteiro prefixado por seu TValueType (usado em filer child_pos e collection index)."""
        vtype = self.read_u8()
        if vtype == DfmValueType.VA_INT8:
            return self.read_i8()
        if vtype == DfmValueType.VA_INT16:
            return self.read_i16()
        if vtype == DfmValueType.VA_INT32:
            return self.read_i32()
        if vtype == DfmValueType.VA_INT64:
            return self.read_i64()
        raise ValueError(
            f"Tipo inteiro inválido ({vtype}) no offset {self._pos - 1} ao ler posição/índice DFM."
        )

    def read_value(self) -> tuple[DfmValueType, Any]:
        """Lê um par (TValueType, valor_decodificado) do stream binário."""
        type_offset = self._pos
        raw_type = self.read_u8()
        try:
            vtype = DfmValueType(raw_type)
        except ValueError as exc:
            raise ValueError(
                f"TValueType desconhecido ({raw_type}) no offset {type_offset} do arquivo DFM binário."
            ) from exc

        if vtype == DfmValueType.VA_NULL:
            return vtype, None
        if vtype == DfmValueType.VA_LIST:
            items: list[tuple[DfmValueType, Any]] = []
            while True:
                if self.peek_u8() == DfmValueType.VA_NULL:
                    self.read_u8()
                    break
                items.append(self.read_value())
            return vtype, items
        if vtype == DfmValueType.VA_INT8:
            return vtype, self.read_i8()
        if vtype == DfmValueType.VA_INT16:
            return vtype, self.read_i16()
        if vtype == DfmValueType.VA_INT32:
            return vtype, self.read_i32()
        if vtype == DfmValueType.VA_EXTENDED:
            return vtype, _decode_extended80(self.read_bytes(10))
        if vtype == DfmValueType.VA_STRING:
            return vtype, self.read_short_string("cp1252")
        if vtype == DfmValueType.VA_IDENT:
            return vtype, DfmIdent(self.read_short_string("cp1252"))
        if vtype == DfmValueType.VA_FALSE:
            return vtype, False
        if vtype == DfmValueType.VA_TRUE:
            return vtype, True
        if vtype == DfmValueType.VA_BINARY:
            size = self.read_u32()
            return vtype, DfmBinary(self.read_bytes(size))
        if vtype == DfmValueType.VA_SET:
            elements: list[str] = []
            while True:
                elem = self.read_short_string("cp1252")
                if elem == "":
                    break
                elements.append(elem)
            return vtype, DfmSet(elements)
        if vtype == DfmValueType.VA_LSTRING:
            size = self.read_u32()
            raw = self.read_bytes(size)
            return vtype, raw.decode("cp1252", errors="replace")
        if vtype == DfmValueType.VA_NIL:
            return vtype, None
        if vtype == DfmValueType.VA_COLLECTION:
            collection_items: list[DfmCollectionItem] = []
            while True:
                marker = self.peek_u8()
                if marker == DfmValueType.VA_NULL:
                    self.read_u8()
                    break
                item_index: int | None = None
                if marker in (
                    DfmValueType.VA_INT8,
                    DfmValueType.VA_INT16,
                    DfmValueType.VA_INT32,
                ):
                    item_index = self.read_integer_value()
                list_marker = self.read_u8()
                if list_marker != DfmValueType.VA_LIST:
                    raise ValueError(
                        f"Esperado vaList (1) em vaCollection no offset {self._pos - 1}, "
                        f"encontrado {list_marker}."
                    )
                item_props: dict[str, tuple[DfmValueType, Any]] = {}
                while True:
                    prop_name = self.read_short_string("cp1252")
                    if prop_name == "":
                        break
                    item_props[prop_name] = self.read_value()
                collection_items.append(
                    DfmCollectionItem(properties=item_props, index=item_index)
                )
            return vtype, DfmCollection(collection_items)
        if vtype == DfmValueType.VA_SINGLE:
            return vtype, self.read_f32()
        if vtype == DfmValueType.VA_CURRENCY:
            raw_curr = self.read_i64()
            return vtype, Decimal(raw_curr) / Decimal(10000)
        if vtype == DfmValueType.VA_DATE:
            return vtype, self.read_f64()
        if vtype == DfmValueType.VA_WSTRING:
            char_count = self.read_u32()
            raw = self.read_bytes(char_count * 2)
            return vtype, raw.decode("utf-16-le", errors="replace")
        if vtype == DfmValueType.VA_INT64:
            return vtype, self.read_i64()
        if vtype == DfmValueType.VA_UTF8STRING:
            byte_len = self.read_u32()
            raw = self.read_bytes(byte_len)
            return vtype, raw.decode("utf-8", errors="replace")

        raise ValueError(f"TValueType não suportado: {vtype}")

    def read_object(self) -> DfmObject:
        """Lê recursivamente um objeto Delphi (cabeçalho, propriedades e filhos)."""
        kind = "object"
        child_pos: int | None = None

        first_byte = self.peek_u8()
        if (first_byte & _FILER_FLAG_MASK) == _FILER_FLAG_MASK:
            flags = self.read_u8() & 0x0F
            if flags & _FILER_FLAG_INHERITED:
                kind = "inherited"
            elif flags & _FILER_FLAG_INLINE:
                kind = "inline"
            if flags & _FILER_FLAG_CHILD_POS:
                child_pos = self.read_integer_value()

        class_name = self.read_short_string("cp1252")
        if not class_name:
            raise ValueError(
                f"Nome de classe vazio no cabeçalho de objeto DFM no offset {self._pos}."
            )
        object_name = self.read_short_string("cp1252")

        properties: dict[str, tuple[DfmValueType, Any]] = {}
        while True:
            prop_name = self.read_short_string("cp1252")
            if prop_name == "":
                break
            properties[prop_name] = self.read_value()

        children: list[DfmObject] = []
        while True:
            if self.peek_u8() == 0:
                self.read_u8()
                break
            children.append(self.read_object())

        return DfmObject(
            name=object_name,
            class_name=class_name,
            kind=kind,
            child_pos=child_pos,
            properties=properties,
            children=children,
        )


def _format_decimal_currency(val: Decimal) -> str:
    """Formata um valor vaCurrency de forma determinística e sem notação científica."""
    normalized = val.normalize()
    text = format(normalized, "f")
    return text


def _format_typed_value(vtype: DfmValueType, value: Any, indent: str) -> str:
    """Renderiza um par (TValueType, valor) para sintaxe textual canônica de DFM."""
    if vtype in (DfmValueType.VA_NULL, DfmValueType.VA_NIL):
        return "nil"
    if vtype == DfmValueType.VA_FALSE:
        return "False"
    if vtype == DfmValueType.VA_TRUE:
        return "True"
    if vtype in (
        DfmValueType.VA_INT8,
        DfmValueType.VA_INT16,
        DfmValueType.VA_INT32,
        DfmValueType.VA_INT64,
    ):
        return str(int(value))
    if vtype in (DfmValueType.VA_EXTENDED, DfmValueType.VA_SINGLE, DfmValueType.VA_DATE):
        return repr(float(value))
    if vtype == DfmValueType.VA_CURRENCY:
        return _format_decimal_currency(value if isinstance(value, Decimal) else Decimal(str(value)))
    if vtype in (
        DfmValueType.VA_STRING,
        DfmValueType.VA_LSTRING,
        DfmValueType.VA_WSTRING,
        DfmValueType.VA_UTF8STRING,
    ):
        return format_delphi_string(str(value))
    if vtype == DfmValueType.VA_IDENT:
        return value.value if isinstance(value, DfmIdent) else str(value)
    if vtype == DfmValueType.VA_SET:
        items = value.items if isinstance(value, DfmSet) else list(value)
        return "[" + ", ".join(items) + "]"
    if vtype == DfmValueType.VA_BINARY:
        raw = value.data if isinstance(value, DfmBinary) else bytes(value)
        if not raw:
            return "{}"
        hex_str = raw.hex().upper()
        # Quebra em blocos de 64 caracteres hexadecimais (32 bytes por linha) como no Delphi.
        chunks = [hex_str[i : i + 64] for i in range(0, len(hex_str), 64)]
        inner_indent = indent + "  "
        lines = ["{"]
        for idx, chunk in enumerate(chunks):
            suffix = "}" if idx == len(chunks) - 1 else ""
            lines.append(f"{inner_indent}{chunk}{suffix}")
        return "\n".join(lines)
    if vtype == DfmValueType.VA_LIST:
        list_items: list[tuple[DfmValueType, Any]] = value
        if not list_items:
            return "()"
        inner_indent = indent + "  "
        lines = ["("]
        for idx, (item_type, item_val) in enumerate(list_items):
            rendered = _format_typed_value(item_type, item_val, inner_indent)
            suffix = ")" if idx == len(list_items) - 1 else ""
            lines.append(f"{inner_indent}{rendered}{suffix}")
        return "\n".join(lines)
    if vtype == DfmValueType.VA_COLLECTION:
        collection: DfmCollection = value
        if not collection.items:
            return "<>"
        item_indent = indent + "  "
        prop_indent = item_indent + "  "
        lines = ["<"]
        for idx, item in enumerate(collection.items):
            item_header = f"{item_indent}item"
            if item.index is not None:
                item_header = f"{item_indent}item [{item.index}]"
            lines.append(item_header)
            for p_name, (p_type, p_val) in item.properties.items():
                rendered = _format_typed_value(p_type, p_val, prop_indent)
                lines.append(f"{prop_indent}{p_name} = {rendered}")
            end_marker = "end>" if idx == len(collection.items) - 1 else "end"
            lines.append(f"{item_indent}{end_marker}")
        return "\n".join(lines)

    return str(value)


def _render_dfm_object_text(obj: DfmObject, level: int = 0) -> list[str]:
    """Renderiza recursivamente um DfmObject (com propriedades tipadas) em texto canônico."""
    indent = "  " * level
    prop_indent = "  " * (level + 1)

    if obj.name:
        header = f"{indent}{obj.kind} {obj.name}: {obj.class_name}"
    else:
        header = f"{indent}{obj.kind} {obj.class_name}"
    if obj.child_pos is not None:
        header = f"{header} [{obj.child_pos}]"

    lines: list[str] = [header]
    for prop_name, typed_val in obj.properties.items():
        vtype, raw_val = typed_val
        rendered = _format_typed_value(vtype, raw_val, prop_indent)
        lines.append(f"{prop_indent}{prop_name} = {rendered}")

    for child in obj.children:
        lines.extend(_render_dfm_object_text(child, level + 1))

    lines.append(f"{indent}end")
    return lines


def binary_dfm_to_text(data: bytes) -> str:
    """Converte um arquivo .dfm binário Delphi (TPF0) para representação textual UTF-8 canônica.

    Levanta ValueError se o cabeçalho TPF0 for inválido ou o conteúdo estiver truncado/corrompido.
    """
    if len(data) < len(DFM_BINARY_MAGIC) or not is_binary_dfm(data):
        raise ValueError(
            "Arquivo DFM binário inválido: assinatura mágica 'TPF0' não encontrada."
        )

    reader = _BinaryDfmReader(data)
    reader.read_bytes(len(DFM_BINARY_MAGIC))
    root_obj = reader.read_object()
    lines = _render_dfm_object_text(root_obj, level=0)
    return "\n".join(lines) + "\n"


def _write_short_string(buf: bytearray, text: str, encoding: str = "cp1252") -> None:
    """Grava uma Pascal short string (1 byte de tamanho + payload)."""
    encoded = text.encode(encoding)
    if len(encoded) > 255:
        raise ValueError(
            f"Short string excede 255 bytes ({len(encoded)} bytes): {text[:40]!r}"
        )
    buf.append(len(encoded))
    buf.extend(encoded)


def _write_int_value(buf: bytearray, value: int) -> None:
    """Grava um inteiro escolhendo automaticamente o menor TValueType compatível."""
    if -128 <= value <= 127:
        buf.append(DfmValueType.VA_INT8)
        buf.extend(struct.pack("<b", value))
    elif -32768 <= value <= 32767:
        buf.append(DfmValueType.VA_INT16)
        buf.extend(struct.pack("<h", value))
    elif -2147483648 <= value <= 2147483647:
        buf.append(DfmValueType.VA_INT32)
        buf.extend(struct.pack("<i", value))
    else:
        buf.append(DfmValueType.VA_INT64)
        buf.extend(struct.pack("<q", value))


def _write_encoded_value(buf: bytearray, value: Any) -> None:
    """Serializa um valor Python ou wrapper Dfm* para TValueType + payload binário TPF0."""
    if isinstance(value, DfmTypedValue):
        _write_explicit_typed_value(buf, value.value_type, value.value)
        return
    if value is None:
        buf.append(DfmValueType.VA_NIL)
        return
    if isinstance(value, bool):
        buf.append(DfmValueType.VA_TRUE if value else DfmValueType.VA_FALSE)
        return
    if isinstance(value, int):
        _write_int_value(buf, value)
        return
    if isinstance(value, float):
        buf.append(DfmValueType.VA_EXTENDED)
        buf.extend(_encode_extended80(value))
        return
    if isinstance(value, Decimal):
        _write_explicit_typed_value(buf, DfmValueType.VA_CURRENCY, value)
        return
    if isinstance(value, DfmIdent):
        buf.append(DfmValueType.VA_IDENT)
        _write_short_string(buf, value.value, "cp1252")
        return
    if isinstance(value, DfmBinary):
        _write_explicit_typed_value(buf, DfmValueType.VA_BINARY, value.data)
        return
    if isinstance(value, (bytes, bytearray)):
        _write_explicit_typed_value(buf, DfmValueType.VA_BINARY, bytes(value))
        return
    if isinstance(value, DfmSet):
        _write_explicit_typed_value(buf, DfmValueType.VA_SET, value.items)
        return
    if isinstance(value, (set, frozenset)):
        _write_explicit_typed_value(buf, DfmValueType.VA_SET, sorted(str(x) for x in value))
        return
    if isinstance(value, DfmCollection):
        _write_explicit_typed_value(buf, DfmValueType.VA_COLLECTION, value)
        return
    if isinstance(value, (list, tuple)):
        _write_explicit_typed_value(buf, DfmValueType.VA_LIST, list(value))
        return
    if isinstance(value, str):
        try:
            encoded_cp1252 = value.encode("cp1252")
            if len(encoded_cp1252) <= 255:
                buf.append(DfmValueType.VA_STRING)
                buf.append(len(encoded_cp1252))
                buf.extend(encoded_cp1252)
            else:
                buf.append(DfmValueType.VA_LSTRING)
                buf.extend(struct.pack("<I", len(encoded_cp1252)))
                buf.extend(encoded_cp1252)
        except UnicodeEncodeError:
            _write_explicit_typed_value(buf, DfmValueType.VA_UTF8STRING, value)
        return

    raise TypeError(f"Tipo não suportado para codificação DFM binária: {type(value)!r}")


def _write_explicit_typed_value(buf: bytearray, vtype: DfmValueType, value: Any) -> None:
    """Serializa um valor usando exatamente o TValueType informado."""
    if vtype == DfmValueType.VA_NULL:
        buf.append(DfmValueType.VA_NULL)
        return
    if vtype == DfmValueType.VA_NIL:
        buf.append(DfmValueType.VA_NIL)
        return
    if vtype == DfmValueType.VA_FALSE:
        buf.append(DfmValueType.VA_FALSE)
        return
    if vtype == DfmValueType.VA_TRUE:
        buf.append(DfmValueType.VA_TRUE)
        return
    if vtype == DfmValueType.VA_INT8:
        buf.append(DfmValueType.VA_INT8)
        buf.extend(struct.pack("<b", int(value)))
        return
    if vtype == DfmValueType.VA_INT16:
        buf.append(DfmValueType.VA_INT16)
        buf.extend(struct.pack("<h", int(value)))
        return
    if vtype == DfmValueType.VA_INT32:
        buf.append(DfmValueType.VA_INT32)
        buf.extend(struct.pack("<i", int(value)))
        return
    if vtype == DfmValueType.VA_INT64:
        buf.append(DfmValueType.VA_INT64)
        buf.extend(struct.pack("<q", int(value)))
        return
    if vtype == DfmValueType.VA_EXTENDED:
        buf.append(DfmValueType.VA_EXTENDED)
        buf.extend(_encode_extended80(float(value)))
        return
    if vtype == DfmValueType.VA_SINGLE:
        buf.append(DfmValueType.VA_SINGLE)
        buf.extend(struct.pack("<f", float(value)))
        return
    if vtype == DfmValueType.VA_CURRENCY:
        dec = value if isinstance(value, Decimal) else Decimal(str(value))
        scaled = int((dec * Decimal(10000)).to_integral_value())
        buf.append(DfmValueType.VA_CURRENCY)
        buf.extend(struct.pack("<q", scaled))
        return
    if vtype == DfmValueType.VA_DATE:
        buf.append(DfmValueType.VA_DATE)
        buf.extend(struct.pack("<d", float(value)))
        return
    if vtype == DfmValueType.VA_STRING:
        buf.append(DfmValueType.VA_STRING)
        _write_short_string(buf, str(value), "cp1252")
        return
    if vtype == DfmValueType.VA_IDENT:
        ident = value.value if isinstance(value, DfmIdent) else str(value)
        buf.append(DfmValueType.VA_IDENT)
        _write_short_string(buf, ident, "cp1252")
        return
    if vtype == DfmValueType.VA_LSTRING:
        raw = str(value).encode("cp1252")
        buf.append(DfmValueType.VA_LSTRING)
        buf.extend(struct.pack("<I", len(raw)))
        buf.extend(raw)
        return
    if vtype == DfmValueType.VA_WSTRING:
        text = str(value)
        raw = text.encode("utf-16-le")
        buf.append(DfmValueType.VA_WSTRING)
        buf.extend(struct.pack("<I", len(raw) // 2))
        buf.extend(raw)
        return
    if vtype == DfmValueType.VA_UTF8STRING:
        raw = str(value).encode("utf-8")
        buf.append(DfmValueType.VA_UTF8STRING)
        buf.extend(struct.pack("<I", len(raw)))
        buf.extend(raw)
        return
    if vtype == DfmValueType.VA_BINARY:
        raw = value.data if isinstance(value, DfmBinary) else bytes(value)
        buf.append(DfmValueType.VA_BINARY)
        buf.extend(struct.pack("<I", len(raw)))
        buf.extend(raw)
        return
    if vtype == DfmValueType.VA_SET:
        items = value.items if isinstance(value, DfmSet) else list(value)
        buf.append(DfmValueType.VA_SET)
        for item in items:
            _write_short_string(buf, str(item), "cp1252")
        buf.append(0)
        return
    if vtype == DfmValueType.VA_LIST:
        buf.append(DfmValueType.VA_LIST)
        for elem in value:
            _write_encoded_value(buf, elem)
        buf.append(DfmValueType.VA_NULL)
        return
    if vtype == DfmValueType.VA_COLLECTION:
        collection = value if isinstance(value, DfmCollection) else DfmCollection(list(value))
        buf.append(DfmValueType.VA_COLLECTION)
        for item in collection.items:
            if isinstance(item, dict):
                col_item = DfmCollectionItem(properties=item)
            else:
                col_item = item
            if col_item.index is not None:
                _write_int_value(buf, col_item.index)
            buf.append(DfmValueType.VA_LIST)
            for p_name, p_val in col_item.properties.items():
                _write_short_string(buf, p_name, "cp1252")
                _write_encoded_value(buf, p_val)
            buf.append(0)
        buf.append(DfmValueType.VA_NULL)
        return

    raise ValueError(f"TValueType não suportado para codificação: {vtype}")


def _encode_object(buf: bytearray, obj: DfmObject) -> None:
    """Serializa recursivamente um DfmObject para bytes TPF0."""
    flags = 0
    if obj.kind == "inherited":
        flags |= _FILER_FLAG_INHERITED
    elif obj.kind == "inline":
        flags |= _FILER_FLAG_INLINE
    if obj.child_pos is not None:
        flags |= _FILER_FLAG_CHILD_POS

    if flags:
        buf.append(_FILER_FLAG_MASK | flags)
        if obj.child_pos is not None:
            _write_int_value(buf, obj.child_pos)

    _write_short_string(buf, obj.class_name, "cp1252")
    _write_short_string(buf, obj.name, "cp1252")

    for prop_name, prop_val in obj.properties.items():
        _write_short_string(buf, prop_name, "cp1252")
        _write_encoded_value(buf, prop_val)
    buf.append(0)

    for child in obj.children:
        _encode_object(buf, child)
    buf.append(0)


def encode_dfm_object_to_binary(obj: DfmObject) -> bytes:
    """Codifica deterministicamente um DfmObject para o formato binário real Delphi TPF0."""
    buf = bytearray(DFM_BINARY_MAGIC)
    _encode_object(buf, obj)
    return bytes(buf)


def parse_text_dfm(text: str) -> DfmObject | None:
    """Parseia um arquivo .dfm ou .fmx em formato texto e retorna a árvore DfmObject raiz."""
    cleaned = text.lstrip("\ufeff")
    lines = cleaned.splitlines()
    total = len(lines)
    idx = 0

    # Avança até o primeiro cabeçalho object/inherited/inline.
    while idx < total:
        stripped = lines[idx].strip()
        if stripped and _OBJECT_HEADER_RE.match(stripped):
            break
        idx += 1

    if idx >= total:
        return None

    root_obj, _ = _parse_text_object(lines, idx)
    return root_obj


def _parse_text_object(lines: list[str], start_idx: int) -> tuple[DfmObject, int]:
    """Parseia um bloco object/inherited/inline ... end em formato DFM textual."""
    header_line = lines[start_idx].strip()
    match = _OBJECT_HEADER_RE.match(header_line)
    if match is None:
        raise ValueError(f"Cabeçalho DFM inválido na linha {start_idx + 1}: {header_line!r}")

    kind = match.group(1).lower()
    name = match.group("name") or ""
    class_name = match.group("cls")
    pos_str = match.group("pos")
    child_pos = int(pos_str) if pos_str is not None else None

    obj = DfmObject(
        name=name,
        class_name=class_name,
        kind=kind,
        child_pos=child_pos,
    )

    idx = start_idx + 1
    total = len(lines)
    while idx < total:
        stripped = lines[idx].strip()
        if not stripped:
            idx += 1
            continue
        if stripped.lower() == "end":
            return obj, idx + 1
        if _OBJECT_HEADER_RE.match(stripped):
            child, idx = _parse_text_object(lines, idx)
            obj.children.append(child)
            continue

        prop_match = _PROP_ASSIGN_RE.match(stripped)
        if prop_match:
            prop_name = prop_match.group("name")
            raw_val = prop_match.group("value").strip()
            parsed_val, idx = _parse_text_property_value(raw_val, lines, idx)
            obj.properties[prop_name] = parsed_val
            continue

        idx += 1

    return obj, idx


def _decode_string_parts(parts: list[str]) -> str:
    """Decodifica cada segmento literal Delphi separadamente antes de concatená-los."""
    return "".join(decode_delphi_string_literal(part) for part in parts)


def _parse_text_property_value(
    raw_val: str,
    lines: list[str],
    current_idx: int,
) -> tuple[Any, int]:
    """Interpreta o valor de uma propriedade em DFM texto (simples ou multilinha)."""
    total = len(lines)

    # Caso o valor esteja vazio na mesma linha (ex.: string multilinha iniciada na linha seguinte).
    if raw_val == "":
        idx = current_idx + 1
        parts: list[str] = []
        while idx < total:
            nxt = lines[idx].strip()
            if not nxt:
                idx += 1
                continue
            if nxt.startswith(("'", "#")):
                if nxt.endswith("+"):
                    parts.append(nxt[:-1].strip())
                    idx += 1
                    continue
                parts.append(nxt)
                idx += 1
                break
            break
        if parts:
            return _decode_string_parts(parts), idx
        return "", current_idx + 1

    # Lista de strings/valores: (...)
    if raw_val.startswith("("):
        return _parse_text_list_value(raw_val, lines, current_idx)

    # Bloco binário: { ... }
    if raw_val.startswith("{"):
        return _parse_text_binary_value(raw_val, lines, current_idx)

    # Coleção: < item ... end >
    if raw_val.startswith("<"):
        return _parse_text_collection_value(raw_val, lines, current_idx)

    # Conjunto: [a, b]
    if raw_val.startswith("["):
        return _parse_text_set_value(raw_val, lines, current_idx)

    # String Delphi com possível continuação por '+' em múltiplas linhas.
    if raw_val.startswith(("'", "#")):
        parts = [raw_val]
        idx = current_idx + 1
        while parts[-1].rstrip().endswith("+") and idx < total:
            parts[-1] = parts[-1].rstrip()[:-1].rstrip()
            parts.append(lines[idx].strip())
            idx += 1
        return _decode_string_parts(parts), idx

    # Valor escalar simples na mesma linha.
    return _parse_scalar_token(raw_val), current_idx + 1


def _parse_text_list_value(
    raw_val: str,
    lines: list[str],
    current_idx: int,
) -> tuple[list[Any], int]:
    """Parseia lista Delphi entre parênteses (...), comum em SQL.Strings e Items.Strings."""
    if raw_val == "()":
        return [], current_idx + 1

    items: list[Any] = []
    after_open = raw_val[1:].strip()
    idx = current_idx + 1
    total = len(lines)
    buffer_str: list[str] = []

    if after_open:
        if _ends_with_unquoted_char(after_open, ")"):
            inner = after_open[:-1].strip()
            if inner:
                items.append(_parse_list_entry(inner))
            return items, idx
        if after_open.startswith(("'", "#")):
            if after_open.endswith("+"):
                buffer_str.append(after_open[:-1].strip())
            else:
                items.append(decode_delphi_string_literal(after_open))
        else:
            items.append(_parse_list_entry(after_open))

    while idx < total:
        line = lines[idx].strip()
        idx += 1
        if not line:
            continue

        closed = False
        if line == ")":
            if buffer_str:
                items.append(_decode_string_parts(buffer_str))
                buffer_str.clear()
            return items, idx

        if _ends_with_unquoted_char(line, ")"):
            line = line[:-1].strip()
            closed = True

        if line:
            if line.startswith(("'", "#")):
                if line.endswith("+"):
                    buffer_str.append(line[:-1].strip())
                else:
                    buffer_str.append(line)
                    items.append(_decode_string_parts(buffer_str))
                    buffer_str.clear()
            else:
                if buffer_str:
                    items.append(_decode_string_parts(buffer_str))
                    buffer_str.clear()
                items.append(_parse_list_entry(line))

        if closed:
            if buffer_str:
                items.append(_decode_string_parts(buffer_str))
                buffer_str.clear()
            return items, idx

    if buffer_str:
        items.append(_decode_string_parts(buffer_str))
    return items, idx


def _parse_list_entry(entry: str) -> Any:
    """Converte uma entrada individual dentro de uma lista Delphi (...)."""
    if entry.startswith(("'", "#")):
        return decode_delphi_string_literal(entry)
    return _parse_scalar_token(entry)


def _ends_with_unquoted_char(line: str, target: str) -> bool:
    """Verifica se a linha termina com um caractere delimitador fora de aspas simples."""
    if not line.endswith(target):
        return False
    in_quote = False
    i = 0
    end_pos = len(line) - 1
    while i < end_pos:
        ch = line[i]
        if ch == "'":
            if in_quote and i + 1 < end_pos and line[i + 1] == "'":
                i += 2
                continue
            in_quote = not in_quote
        i += 1
    return not in_quote


def _parse_text_binary_value(
    raw_val: str,
    lines: list[str],
    current_idx: int,
) -> tuple[DfmBinary, int]:
    """Parseia bloco hexadecimal { ... } em DfmBinary."""
    hex_parts: list[str] = []
    after_open = raw_val[1:].strip()
    if "}" in after_open:
        hex_parts.append(after_open.split("}", 1)[0])
        return _hex_to_dfm_binary("".join(hex_parts)), current_idx + 1

    if after_open:
        hex_parts.append(after_open)

    idx = current_idx + 1
    total = len(lines)
    while idx < total:
        line = lines[idx].strip()
        idx += 1
        if "}" in line:
            hex_parts.append(line.split("}", 1)[0])
            break
        hex_parts.append(line)
    return _hex_to_dfm_binary("".join(hex_parts)), idx


def _hex_to_dfm_binary(hex_text: str) -> DfmBinary:
    """Converte dígitos hexadecimais coletados de { ... } em DfmBinary."""
    cleaned = re.sub(r"[^0-9A-Fa-f]", "", hex_text)
    if len(cleaned) % 2 == 1:
        cleaned = cleaned[:-1]
    return DfmBinary(bytes.fromhex(cleaned)) if cleaned else DfmBinary(b"")


def _parse_text_set_value(
    raw_val: str,
    lines: list[str],
    current_idx: int,
) -> tuple[DfmSet, int]:
    """Parseia conjunto Delphi [elem1, elem2] em DfmSet."""
    collected = raw_val
    idx = current_idx + 1
    total = len(lines)
    while "]" not in collected and idx < total:
        collected += " " + lines[idx].strip()
        idx += 1
    inner = collected.strip().lstrip("[").rstrip("]").strip()
    if not inner:
        return DfmSet([]), idx
    elements = [part.strip() for part in inner.split(",") if part.strip()]
    return DfmSet(elements), idx


def _parse_text_collection_value(
    raw_val: str,
    lines: list[str],
    current_idx: int,
) -> tuple[DfmCollection, int]:
    """Parseia coleção Delphi < item ... end > em DfmCollection."""
    if raw_val.replace(" ", "") == "<>":
        return DfmCollection([]), current_idx + 1

    items: list[DfmCollectionItem] = []
    idx = current_idx + 1
    total = len(lines)

    while idx < total:
        stripped = lines[idx].strip()
        if not stripped:
            idx += 1
            continue
        if stripped == ">":
            return DfmCollection(items), idx + 1
        if stripped.lower().startswith("item"):
            item_index: int | None = None
            idx_match = re.match(r"^item\s*\[\s*(-?\d+)\s*\]$", stripped, re.IGNORECASE)
            if idx_match:
                item_index = int(idx_match.group(1))
            idx += 1
            item_props: dict[str, Any] = {}
            collection_closed = False
            while idx < total:
                prop_line = lines[idx].strip()
                if not prop_line:
                    idx += 1
                    continue
                if prop_line.lower() == "end>":
                    idx += 1
                    collection_closed = True
                    break
                if prop_line.lower() == "end":
                    idx += 1
                    break
                prop_match = _PROP_ASSIGN_RE.match(prop_line)
                if prop_match:
                    p_name = prop_match.group("name")
                    p_raw = prop_match.group("value").strip()
                    p_val, idx = _parse_text_property_value(p_raw, lines, idx)
                    item_props[p_name] = p_val
                    continue
                idx += 1
            items.append(DfmCollectionItem(properties=item_props, index=item_index))
            if collection_closed:
                return DfmCollection(items), idx
            continue
        idx += 1

    return DfmCollection(items), idx


def _parse_scalar_token(raw_val: str) -> Any:
    """Converte um valor escalar textual DFM (booleano, nil, número ou identificador)."""
    lower = raw_val.lower()
    if lower == "true":
        return True
    if lower == "false":
        return False
    if lower == "nil":
        return None
    if re.fullmatch(r"[+-]?\d+", raw_val):
        return int(raw_val)
    if re.fullmatch(r"[+-]?(?:\d+\.\d*|\.\d+)(?:[eE][+-]?\d+)?", raw_val):
        return float(raw_val)
    if _IDENT_RE.match(raw_val):
        return DfmIdent(raw_val)
    return raw_val
