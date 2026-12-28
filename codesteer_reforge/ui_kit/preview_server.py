"""Servidor HTTP local estritamente confinado a 127.0.0.1 para pré-visualização do protótipo."""

from __future__ import annotations

import os
import posixpath
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

PREVIEW_HOST: str = "127.0.0.1"


def _resolve_confined_path(root_dir: Path, raw_url_path: str) -> Path | None:
    """Resolve uma URL relativa garantindo confinamento absoluto dentro de root_dir.

    Retorna None caso detecte path traversal ('..', separadores invertidos, bytes nulos,
    esquema/autoridade inesperados, prefixo '//' ou symlinks que escapem do diretório raiz).
    """
    if not raw_url_path or raw_url_path.startswith("//"):
        return None

    parsed = urlsplit(raw_url_path)
    if parsed.scheme or parsed.netloc:
        return None

    # Remove explicitamente fragmento (#) e query string (?) antes de decodificar percent-encoding.
    path_only = raw_url_path.split("#", 1)[0].split("?", 1)[0]
    if path_only.startswith("//"):
        return None

    decoded = unquote(path_only)
    if "\x00" in decoded or "\\" in decoded:
        return None

    raw_segments = decoded.split("/")
    if any(seg in {".", ".."} for seg in raw_segments):
        return None
    segments = [seg for seg in raw_segments if seg]

    root_resolved = root_dir.resolve()
    normalized = posixpath.normpath("/" + "/".join(segments)).lstrip("/")
    if normalized and Path(normalized).is_absolute():
        return None

    candidate = root_resolved / normalized if normalized else root_resolved
    try:
        resolved = candidate.resolve()
    except OSError:
        return None

    if not resolved.is_relative_to(root_resolved):
        return None

    if resolved.is_dir():
        for index_name in ("index.html", "index.htm"):
            raw_index = resolved / index_name
            if raw_index.exists() or raw_index.is_symlink():
                try:
                    resolved_index = raw_index.resolve()
                except OSError:
                    return None
                if not resolved_index.is_relative_to(root_resolved):
                    return None
                if resolved_index.is_file():
                    return resolved_index
        # Mantém o diretório resolvido para que list_directory() rejeite com 403 Forbidden.
        return resolved

    return resolved


class _ConfinedPreviewHandler(SimpleHTTPRequestHandler):
    """Handler HTTP estático confinado ao diretório do protótipo, bloqueando path traversal."""

    confined_root: Path
    quiet_logs: bool = True

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, directory=str(self.confined_root), **kwargs)

    def log_message(self, format: str, *args: Any) -> None:
        """Suprime logs ruidosos em stderr quando quiet_logs estiver ativo."""
        if not self.quiet_logs:
            super().log_message(format, *args)

    def end_headers(self) -> None:
        """Adiciona cabeçalhos defensivos locais antes de finalizar a resposta."""
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header(
            "Content-Security-Policy",
            (
                "default-src 'self'; "
                "style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data:; "
                "connect-src 'none'; "
                "frame-ancestors 'none'"
            ),
        )
        super().end_headers()

    def translate_path(self, path: str) -> str:
        """Traduz o caminho da requisição usando exclusivamente o resolvedor confinado."""
        resolved = _resolve_confined_path(self.confined_root, path)
        if resolved is None:
            # Caminho sentinela inexistente dentro de confined_root caso chamado diretamente.
            return str(self.confined_root / "__reforge_forbidden__")
        return str(resolved)

    def list_directory(self, path: str | os.PathLike[str]) -> None:
        """Desabilita a listagem de diretórios retornando 403 Forbidden."""
        self.send_error(HTTPStatus.FORBIDDEN, "Listagem de diretórios desabilitada no servidor de preview.")

    def _validate_request_target(self) -> Path | None:
        target = _resolve_confined_path(self.confined_root, self.path)
        if target is None:
            self.send_error(HTTPStatus.FORBIDDEN, "Acesso negado fora do diretório do protótipo.")
            return None
        return target

    def do_GET(self) -> None:
        """Serve arquivos estáticos validados dentro de prototype_dir."""
        target = self._validate_request_target()
        if target is None:
            return
        super().do_GET()

    def do_HEAD(self) -> None:
        """Responde cabeçalhos para arquivos estáticos validados dentro de prototype_dir."""
        target = self._validate_request_target()
        if target is None:
            return
        super().do_HEAD()


class _PreviewHTTPServer(ThreadingHTTPServer):
    """Servidor HTTP multithread com reutilização de porta e encerramento limpo."""

    allow_reuse_address = True
    daemon_threads = True


def create_preview_server(
    prototype_dir: Path,
    port: int = 0,
    *,
    quiet: bool = True,
) -> tuple[ThreadingHTTPServer, str]:
    """Cria e vincula um servidor HTTP local seguro em 127.0.0.1 para prototype_dir.

    Use port=0 para alocar automaticamente uma porta efêmera livre (ideal para testes).
    Retorna a tupla (server, base_url).
    """
    resolved_dir = prototype_dir.expanduser().resolve()
    if not resolved_dir.exists():
        raise FileNotFoundError(f"Diretório do protótipo não encontrado: {resolved_dir}")
    if not resolved_dir.is_dir():
        raise NotADirectoryError(f"O caminho informado não é um diretório: {resolved_dir}")
    if not (0 <= port <= 65535):
        raise ValueError(f"Porta TCP inválida: {port} (esperado entre 0 e 65535).")

    handler_cls = type(
        "_BoundPreviewHandler",
        (_ConfinedPreviewHandler,),
        {"confined_root": resolved_dir, "quiet_logs": quiet},
    )

    server = _PreviewHTTPServer((PREVIEW_HOST, port), handler_cls)
    bound_port = int(server.server_address[1])
    base_url = f"http://{PREVIEW_HOST}:{bound_port}/"
    return server, base_url
