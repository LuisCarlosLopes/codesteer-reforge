"""Testes determinísticos do pacote codesteer_reforge.ui_kit (icons, tokens, scaffolder e preview_server)."""

from __future__ import annotations

import http.client
import threading
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from codesteer_reforge.ui_kit import (
    ICONS,
    PREVIEW_HOST,
    UI_KIT_DIR,
    create_preview_server,
    list_icons,
    render_icon,
    scaffold_prototype,
)
from scripts.prototype_check import (
    WCAG_AA_MIN_CONTRAST,
    check_prototype,
    compute_wcag_contrast_ratio,
    extract_root_css_tokens,
    parse_css_color,
)
from tests.conftest import write_yaml_file


def _write_modern_ux_map(
    reforge_dir: Path,
    *,
    ux_profile: str = "modern-saas",
    navigation_shell: str = "sidebar",
    density_modes: list[str] | None = None,
    shortcuts: list[dict[str, str]] | None = None,
) -> None:
    """Cria reimagine/ux-consolidation-map.yaml e DESIGN.md para testar o scaffolder v2."""
    reimagine = reforge_dir / "reimagine"
    reimagine.mkdir(parents=True, exist_ok=True)
    (reimagine / "DESIGN.md").write_text("# DESIGN.md — Modern SaaS\n", encoding="utf-8")

    workspace: dict[str, object] = {
        "id": "WS-001",
        "name": "WS-001 — Liberação de Pedidos",
        "route": "/pedidos",
        "primary_object": "Pedido",
        "replaces_legacy_screens": ["SCR-001", "SCR-002", "SCR-003"],
        "absorbs_shadow_it": ["SH-001"],
        "layout_pattern": "master-detail-drawer",
        "ux_profile": ux_profile,
        "design_system_ref": "reimagine/DESIGN.md",
        "views": [
            {
                "id": "orders-queue",
                "route": "/pedidos",
                "title": "Fila de Liberação",
                "purpose": "Revisar pedidos pendentes com risco financeiro e margem no mesmo painel.",
                "primary_actions": ["Aprovar pedido", "Exportar resumo"],
            },
            {
                "id": "credit-overview",
                "route": "/clientes",
                "title": "Limites de Crédito",
                "purpose": "Acompanhar exposição e histórico de clientes recorrentes.",
                "primary_actions": ["Revisar limite"],
            },
        ],
        "rule_allocation": [
            {
                "rule_id": "BR-001",
                "target_surface": "Painel de decisão",
                "state_guard": "Exige perfil Gestor acima do limite disponível",
            },
            {
                "rule_id": "SH-001",
                "target_surface": "Coluna de margem",
                "state_guard": "Cálculo automático read-only de rentabilidade",
            },
        ],
    }
    if density_modes is not None:
        workspace["density_modes"] = density_modes
    if shortcuts is not None:
        workspace["keyboard_shortcuts"] = shortcuts

    write_yaml_file(
        reimagine / "ux-consolidation-map.yaml",
        {
            "version": 1,
            "navigation_shell": navigation_shell,
            "ux_profile": ux_profile,
            "workspaces": [workspace],
        },
    )


def test_icons_library_has_expected_clean_svgs() -> None:
    """Garante os 20 ícones SVG acessíveis estilo Lucide e validação de argumentos."""
    expected = {
        "home",
        "inbox",
        "check-circle",
        "alert-triangle",
        "shield",
        "search",
        "filter",
        "sliders",
        "users",
        "file-text",
        "bar-chart",
        "x",
        "chevron-right",
        "chevron-down",
        "plus",
        "edit",
        "trash",
        "eye",
        "layers",
        "refresh",
    }
    assert set(list_icons()) == expected
    assert set(ICONS.keys()) == expected

    svg = render_icon("shield", size=20, css_class="rf-icon custom")
    assert 'width="20"' in svg
    assert 'height="20"' in svg
    assert 'stroke="currentColor"' in svg
    assert 'aria-hidden="true"' in svg
    assert 'class="rf-icon custom"' in svg

    with pytest.raises(KeyError):
        render_icon("unknown-icon")
    with pytest.raises(ValueError):
        render_icon("home", size=0)


def test_tokens_css_wcag_aa_contrast_all_pairs() -> None:
    """Verifica matematicamente que todos os pares semânticos de tokens.css atingem WCAG AA >= 4.5:1."""
    css_text = (UI_KIT_DIR / "tokens.css").read_text(encoding="utf-8")
    tokens = extract_root_css_tokens(css_text)

    pairs = (
        ("--text-primary", "--bg-surface"),
        ("--text-primary", "--bg-app"),
        ("--text-primary", "--bg-subtle"),
        ("--text-primary", "--bg-hover"),
        ("--text-primary", "--bg-selected"),
        ("--text-secondary", "--bg-surface"),
        ("--text-secondary", "--bg-app"),
        ("--text-secondary", "--bg-subtle"),
        ("--text-muted", "--bg-surface"),
        ("--text-muted", "--bg-app"),
        ("--text-muted", "--bg-subtle"),
        ("--accent-text", "--accent"),
        ("--accent-text", "--accent-hover"),
        ("--accent", "--accent-soft"),
        ("--ok-text", "--ok-bg"),
        ("--warn-text", "--warn-bg"),
        ("--danger-text", "--danger-bg"),
        ("--info-text", "--info-bg"),
    )
    for fg_name, bg_name in pairs:
        assert fg_name in tokens, f"Token ausente: {fg_name}"
        assert bg_name in tokens, f"Token ausente: {bg_name}"
        fg_rgb = parse_css_color(tokens[fg_name])
        bg_rgb = parse_css_color(tokens[bg_name])
        assert fg_rgb is not None and bg_rgb is not None
        ratio = compute_wcag_contrast_ratio(fg_rgb, bg_rgb)
        assert ratio >= WCAG_AA_MIN_CONTRAST, (
            f"Contraste insuficiente para {fg_name} ({tokens[fg_name]}) / "
            f"{bg_name} ({tokens[bg_name]}): {ratio:.2f}:1"
        )


def test_scaffold_prototype_generates_clean_multiview_that_passes_check_prototype(
    tmp_path: Path,
) -> None:
    """Protótipo gerado por scaffold_prototype deve passar 100% em check_prototype (0 erros, 0 warnings)."""
    _write_modern_ux_map(tmp_path, ux_profile="modern-saas", navigation_shell="sidebar")
    result = scaffold_prototype(tmp_path)

    proto_dir = tmp_path / "prototype"
    assert result["ux_profile"] == "modern-saas"
    assert result["navigation_shell"] == "sidebar"
    assert result["routes"] == ["/pedidos", "/clientes"]
    assert len(result["written_files"]) == 5
    assert result["skipped_files"] == []

    for expected_file in ("tokens.css", "components.css", "app_shell.js", "prototype-data.js", "index.html"):
        assert (proto_dir / expected_file).is_file()

    # Execução estrita: 0 erros e 0 warnings.
    report = check_prototype(tmp_path, strict=True)
    assert report.passed is True, f"Erros: {report.errors} | Warnings: {report.warnings}"
    assert report.errors == []
    assert report.warnings == []
    assert report.metrics["external_resources_count"] == 0
    assert report.metrics["visible_spec_slop_hits"] == []
    assert report.metrics["shadow_it_missing"] == []
    assert report.metrics["missing_view_routes"] == []
    assert "tokens.css" in report.metrics["loaded_local_css"]
    assert "components.css" in report.metrics["loaded_local_css"]
    assert "app_shell.js" in report.metrics["loaded_local_js"]

    # Idempotência quando overwrite=False e reescrita quando overwrite=True.
    second = scaffold_prototype(tmp_path, overwrite=False)
    assert second["written_files"] == []
    assert len(second["skipped_files"]) == 5

    third = scaffold_prototype(tmp_path, overwrite=True)
    assert len(third["written_files"]) == 5
    assert third["skipped_files"] == []


def test_scaffold_prototype_dense_operations_with_opt_in_shortcuts(tmp_path: Path) -> None:
    """Suporta perfil dense-operations com density_modes e atalhos opt-in passando em strict=True."""
    _write_modern_ux_map(
        tmp_path,
        ux_profile="dense-operations",
        navigation_shell="topbar",
        density_modes=["compact", "comfortable"],
        shortcuts=[
            {
                "key": "F2",
                "action": "inline_edit",
                "browser_conflict_mitigation": "preventDefault na grade",
            },
            {
                "key": "F5",
                "action": "dirty_guard",
                "browser_conflict_mitigation": "beforeunload ativo",
            },
        ],
    )
    scaffold_prototype(tmp_path)
    report = check_prototype(tmp_path, strict=True)
    assert report.passed is True, f"Erros: {report.errors} | Warnings: {report.warnings}"
    assert report.metrics["ux_profile"] == "dense-operations"
    assert report.metrics["has_compact"] is True
    assert report.metrics["has_comfortable"] is True


def test_preview_server_binds_localhost_serves_assets_and_blocks_traversal(tmp_path: Path) -> None:
    """Servidor de preview vincula estritamente em 127.0.0.1, serve index.html e bloqueia '../'."""
    secret_file = tmp_path / "secret.txt"
    secret_file.write_text("segredo-fora-do-prototipo", encoding="utf-8")

    proto_dir = tmp_path / "prototype"
    proto_dir.mkdir()
    (proto_dir / "index.html").write_text("<!DOCTYPE html><h1>Preview OK</h1>", encoding="utf-8")
    (proto_dir / "tokens.css").write_text(":root { --bg-app: #ffffff; }", encoding="utf-8")

    server, base_url = create_preview_server(proto_dir, port=0, quiet=True)
    parsed = urlsplit(base_url)
    assert parsed.hostname == PREVIEW_HOST == "127.0.0.1"
    assert parsed.port is not None and parsed.port > 0

    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        conn = http.client.HTTPConnection(parsed.hostname, parsed.port, timeout=5)
        try:
            conn.request("GET", "/index.html")
            resp_ok = conn.getresponse()
            body_ok = resp_ok.read().decode("utf-8")
            assert resp_ok.status == 200
            assert "Preview OK" in body_ok
            assert resp_ok.getheader("X-Content-Type-Options") == "nosniff"

            # Path traversal direto com '..'
            conn.request("GET", "/../secret.txt")
            resp_trav = conn.getresponse()
            body_trav = resp_trav.read().decode("utf-8", errors="ignore")
            assert resp_trav.status == 403
            assert "segredo-fora-do-prototipo" not in body_trav

            # Path traversal codificado em percent-encoding
            conn.request("GET", "/%2e%2e/secret.txt")
            resp_enc = conn.getresponse()
            body_enc = resp_enc.read().decode("utf-8", errors="ignore")
            assert resp_enc.status == 403
            assert "segredo-fora-do-prototipo" not in body_enc
        finally:
            conn.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_preview_server_blocks_double_slash_symlink_directory_listing_and_sets_headers(
    tmp_path: Path,
) -> None:
    """Bloqueia bypass //link/secret.txt (403), desabilita listagem em /subdir/ (403) e envia CSP/X-Frame-Options."""
    outside_dir = tmp_path / "outside"
    outside_dir.mkdir()
    (outside_dir / "secret.txt").write_text("segredo-via-symlink", encoding="utf-8")

    proto_dir = tmp_path / "prototype"
    proto_dir.mkdir()
    (proto_dir / "index.html").write_text("<!DOCTYPE html><h1>Preview Seguro</h1>", encoding="utf-8")

    subdir = proto_dir / "subdir"
    subdir.mkdir()
    (subdir / "hidden.txt").write_text("arquivo-interno-sem-index", encoding="utf-8")

    symlink_created = False
    try:
        (proto_dir / "link").symlink_to(outside_dir, target_is_directory=True)
        symlink_created = True
    except OSError:
        # Em ambientes Windows sem permissão de symlink, o teste ainda valida //link/secret.txt.
        symlink_created = False

    server, base_url = create_preview_server(proto_dir, port=0, quiet=True)
    parsed = urlsplit(base_url)
    assert parsed.hostname == PREVIEW_HOST == "127.0.0.1"
    assert parsed.port is not None and parsed.port > 0

    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        conn = http.client.HTTPConnection(parsed.hostname, parsed.port, timeout=5)
        try:
            # Resposta normal inclui headers defensivos obrigatórios.
            conn.request("GET", "/index.html?preview=1#visao-geral")
            resp_ok = conn.getresponse()
            body_ok = resp_ok.read().decode("utf-8")
            assert resp_ok.status == 200
            assert "Preview Seguro" in body_ok
            assert resp_ok.getheader("X-Content-Type-Options") == "nosniff"
            assert resp_ok.getheader("Cache-Control") == "no-store"
            assert resp_ok.getheader("X-Frame-Options") == "DENY"
            assert resp_ok.getheader("Content-Security-Policy") == (
                "default-src 'self'; "
                "style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data:; "
                "connect-src 'none'; "
                "frame-ancestors 'none'"
            )

            # Bypass via barra dupla '//link/secret.txt' deve retornar 403.
            conn.request("GET", "//link/secret.txt")
            resp_double = conn.getresponse()
            body_double = resp_double.read().decode("utf-8", errors="ignore")
            assert resp_double.status == 403
            assert "segredo-via-symlink" not in body_double

            # Symlink direto também deve ser bloqueado com 403 quando criado.
            if symlink_created:
                conn.request("GET", "/link/secret.txt")
                resp_sym = conn.getresponse()
                body_sym = resp_sym.read().decode("utf-8", errors="ignore")
                assert resp_sym.status == 403
                assert "segredo-via-symlink" not in body_sym

            # Subdiretório existente sem index.html deve retornar 403 (sem directory listing).
            conn.request("GET", "/subdir/")
            resp_dir = conn.getresponse()
            body_dir = resp_dir.read().decode("utf-8", errors="ignore")
            assert resp_dir.status == 403
            assert "hidden.txt" not in body_dir
            assert "Directory listing" not in body_dir
        finally:
            conn.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
