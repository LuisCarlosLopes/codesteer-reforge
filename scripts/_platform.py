"""Utilitários multiplataforma (Linux, Windows e macOS) para E/S UTF-8 e caminhos determinísticos."""

from __future__ import annotations

import sys
from pathlib import Path


def configure_utf8_stdio() -> None:
    """Garante stdout/stderr em UTF-8 seguro mesmo em terminais Windows com codepage legado (cp1252/cp850).

    Em Linux/macOS ou streams virtuais já em UTF-8 (ex.: testes), a função atua como no-op seguro.
    """
    for stream in (sys.stdout, sys.stderr):
        if stream is None:
            continue
        encoding = getattr(stream, "encoding", None)
        if isinstance(encoding, str) and encoding.lower().replace("-", "") == "utf8":
            continue
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (AttributeError, OSError, ValueError):
                # Streams sem suporte a reconfigure permanecem operacionais sem erro fatal.
                pass


def strip_windows_extended_prefix(path_str: str) -> str:
    """Remove prefixos estendidos do Windows (\\\\?\\ e \\\\?\\UNC\\) para comparações portáteis."""
    if path_str.startswith("\\\\?\\UNC\\"):
        return "\\\\" + path_str[8:]
    if path_str.startswith("\\\\?\\"):
        return path_str[4:]
    return path_str


def resolve_user_path(path: Path) -> Path:
    """Expande '~' e resolve o caminho de forma consistente em Linux, Windows e macOS."""
    return path.expanduser().resolve()
