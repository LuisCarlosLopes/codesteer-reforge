"""Pacote do SourceAdapter Delphi (VCL/FireMonkey) do CodeSteer Reforge."""

from __future__ import annotations

from adapters.delphi.adapter import DelphiAdapter
from adapters.delphi.dfm_parser import (
    DFM_BINARY_MAGIC,
    DfmBinary,
    DfmCollection,
    DfmCollectionItem,
    DfmIdent,
    DfmObject,
    DfmSet,
    DfmTypedValue,
    DfmValueType,
    binary_dfm_to_text,
    decode_delphi_bytes,
    encode_dfm_object_to_binary,
    is_binary_dfm,
    parse_text_dfm,
)
from adapters.delphi.pas_linker import link_dfm_and_pas, parse_pas_unit

__all__ = [
    "DFM_BINARY_MAGIC",
    "DelphiAdapter",
    "DfmBinary",
    "DfmCollection",
    "DfmCollectionItem",
    "DfmIdent",
    "DfmObject",
    "DfmSet",
    "DfmTypedValue",
    "DfmValueType",
    "binary_dfm_to_text",
    "decode_delphi_bytes",
    "encode_dfm_object_to_binary",
    "is_binary_dfm",
    "link_dfm_and_pas",
    "parse_pas_unit",
    "parse_text_dfm",
]
