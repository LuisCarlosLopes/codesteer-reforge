"""Testes determinísticos do validador v2 scripts/prototype_check.py e comando CLI prototype-check."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from codesteer_reforge.cli import app
from scripts.prototype_check import (
    check_prototype,
    compute_wcag_contrast_ratio,
    parse_css_color,
)
from scripts.prototype_check import main as prototype_check_main
from tests.conftest import write_yaml_file

runner = CliRunner()


def _clean_modern_prototype_html(
    *,
    extra_body: str = "",
    extra_style: str = "",
    extra_script: str = "",
    inspector_html: str = "",
) -> str:
    """Retorna um protótipo moderno v2 limpo, SEM atalhos de teclado e SEM compact/comfortable."""
    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="UTF-8" />
  <title>Liberação de Pedidos</title>
  <style>
    :root {{
      --bg-app: #f6f7f9;
      --bg-surface: #ffffff;
      --text-primary: #0f172a;
      --text-secondary: #475569;
      --ok-bg: #dcfce7;
      --ok-text: #166534;
    }}
    body {{
      background-color: var(--bg-app);
      color: var(--text-primary);
    }}
    .num {{
      font-variant-numeric: tabular-nums;
    }}
    button:focus-visible {{
      outline: 2px solid #1d4ed8;
    }}
    {extra_style}
  </style>
</head>
<body>
  <header>
    <nav aria-label="Principal">
      <a href="#/pedidos" data-nav-link="/pedidos">Pedidos</a>
      <a href="#/clientes" data-nav-link="/clientes">Clientes</a>
    </nav>
  </header>
  <main>
    <h1>Liberação de Pedidos</h1>
    <section data-view-route="/pedidos">
      <p data-reforge-rule="BR-001">Revisão de crédito em painel unificado.</p>
      <span class="num" data-reforge-shadow="SH-001">Margem estimada: 21,4%</span>
      {extra_body}
    </section>
    <section data-view-route="/clientes" hidden>
      <h2>Clientes</h2>
    </section>
  </main>
  {inspector_html}
  <script>
    {extra_script}
  </script>
</body>
</html>
"""


def _write_modern_ux_map(
    reforge_dir: Path,
    *,
    ux_profile: str = "modern-saas",
    surface_mode: str | None = None,
    absorbs_shadow_it: list[str] | None = None,
    shortcuts: list[dict[str, str]] | None = None,
    density_modes: list[str] | None = None,
    views: list[dict[str, object]] | None = None,
    create_design_doc: bool = True,
) -> None:
    """Grava um ux-consolidation-map.yaml v2 isolado em tmp_path."""
    reimagine = reforge_dir / "reimagine"
    reimagine.mkdir(parents=True, exist_ok=True)
    if create_design_doc:
        (reimagine / "DESIGN.md").write_text("# DESIGN.md\n", encoding="utf-8")

    ws: dict[str, object] = {
        "id": "WS-001",
        "name": "Liberação de Pedidos",
        "primary_object": "Order",
        "replaces_legacy_screens": ["SCR-001", "SCR-002"],
        "absorbs_shadow_it": absorbs_shadow_it if absorbs_shadow_it is not None else ["SH-001"],
        "layout_pattern": "master-detail-drawer",
        "ux_profile": ux_profile,
        "design_system_ref": "reimagine/DESIGN.md",
        "rule_allocation": [
            {
                "rule_id": "BR-001",
                "target_surface": "Painel de aprovação",
                "state_guard": "Exige perfil Gestor acima do limite disponível",
            }
        ],
    }
    if surface_mode is not None:
        ws["surface_mode"] = surface_mode
    if density_modes is not None:
        ws["density_modes"] = density_modes
    if shortcuts is not None:
        ws["keyboard_shortcuts"] = shortcuts
    if views is not None:
        ws["views"] = views

    write_yaml_file(
        reimagine / "ux-consolidation-map.yaml",
        {
            "version": 1,
            "ux_profile": ux_profile,
            "navigation_shell": "sidebar",
            "workspaces": [ws],
        },
    )


def test_parse_css_color_and_wcag_contrast_math() -> None:
    """Valida parse de cores hex/rgb e cálculo matemático exato WCAG 2.1."""
    assert parse_css_color("#fff") == (255, 255, 255)
    assert parse_css_color("#0f172a") == (15, 23, 42)
    assert parse_css_color("rgb(22, 101, 52)") == (22, 101, 52)
    assert parse_css_color("not-a-color") is None

    black_on_white = compute_wcag_contrast_ratio((0, 0, 0), (255, 255, 255))
    assert round(black_on_white, 2) == 21.0

    low_contrast = compute_wcag_contrast_ratio((156, 163, 175), (255, 255, 255))
    assert low_contrast < 4.5


def test_modern_clean_prototype_without_shortcuts_or_density_passes_100_percent(
    tmp_path: Path,
) -> None:
    """Protótipo moderno limpo SEM atalhos de teclado e SEM compact/comfortable passa com 0 erros e 0 warnings."""
    _write_modern_ux_map(
        tmp_path,
        ux_profile="modern-saas",
        absorbs_shadow_it=["SH-001"],
        shortcuts=[],
        density_modes=[],
        views=[
            {"id": "orders", "route": "/pedidos", "title": "Pedidos", "purpose": "Gerir fila"},
            {"id": "clients", "route": "/clientes", "title": "Clientes", "purpose": "Ver limites"},
        ],
    )
    proto_dir = tmp_path / "prototype"
    proto_dir.mkdir(parents=True)
    (proto_dir / "index.html").write_text(_clean_modern_prototype_html(), encoding="utf-8")

    report = check_prototype(tmp_path, strict=True)
    assert report.passed is True, f"Erros: {report.errors} | Warnings: {report.warnings}"
    assert report.errors == []
    assert report.warnings == []
    assert report.metrics["shadow_it_missing"] == []
    assert report.metrics["visible_spec_slop_hits"] == []


def test_visible_spec_slop_blocks_internal_ids_klm_and_snake_case(tmp_path: Path) -> None:
    """Reprova deterministicamente com PROTO_VISIBLE_SPEC_SLOP quando IDs, KLM: ou (net_total) vazam na UI."""
    _write_modern_ux_map(tmp_path, absorbs_shadow_it=["SH-001"])
    proto_dir = tmp_path / "prototype"
    proto_dir.mkdir(parents=True)

    slop_cases = [
        "<p>Regra BR-001 ativa neste painel.</p>",
        "<p>Planilha SH-001 absorvida.</p>",
        "<p>Tela WS-001 consolidada.</p>",
        "<p>KLM: 5.4s estimado.</p>",
        "<p>Total líquido (net_total) calculado.</p>",
    ]

    for idx, snippet in enumerate(slop_cases):
        (proto_dir / "index.html").write_text(
            _clean_modern_prototype_html(extra_body=snippet),
            encoding="utf-8",
        )
        report = check_prototype(tmp_path)
        assert report.passed is False, f"Caso {idx} deveria falhar: {snippet}"
        codes = {issue.code for issue in report.errors}
        assert "PROTO_VISIBLE_SPEC_SLOP" in codes, f"Esperado PROTO_VISIBLE_SPEC_SLOP em {snippet}"


def test_ids_inside_reforge_inspector_and_data_attributes_are_allowed(tmp_path: Path) -> None:
    """Permite IDs internos dentro de [data-reforge-inspector] e em atributos data-reforge-shadow/rule."""
    _write_modern_ux_map(tmp_path, absorbs_shadow_it=["SH-001", "SH-002"])
    proto_dir = tmp_path / "prototype"
    proto_dir.mkdir(parents=True)
    inspector = """
    <aside data-reforge-inspector data-open="false">
      <div>Rastreabilidade: BR-001, SH-001, SH-002, WS-001 | KLM: 5.4s (net_total)</div>
      <kbd>F2</kbd><kbd>Ctrl+K</kbd><kbd>Esc</kbd>
    </aside>
    """
    html = _clean_modern_prototype_html(
        extra_body='<span data-reforge-shadow="SH-002">Rentabilidade consolidada</span>',
        inspector_html=inspector,
    )
    (proto_dir / "index.html").write_text(html, encoding="utf-8")

    report = check_prototype(tmp_path, strict=True)
    assert report.passed is True, f"Erros: {report.errors} | Warnings: {report.warnings}"
    assert report.errors == []
    assert report.warnings == []
    assert report.metrics["shadow_it_missing"] == []
    assert report.metrics["visible_kbd_count"] == 0


def test_unrequested_browser_hijack_emits_warning_without_opt_in(tmp_path: Path) -> None:
    """Emite warning PROTO_UNREQUESTED_BROWSER_HIJACK quando JS intercepta Ctrl+F com preventDefault sem opt-in."""
    _write_modern_ux_map(tmp_path, shortcuts=[])
    proto_dir = tmp_path / "prototype"
    proto_dir.mkdir(parents=True)
    hijack_js = """
    document.addEventListener("keydown", function (event) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "f") {
        event.preventDefault();
      }
    });
    """
    (proto_dir / "index.html").write_text(
        _clean_modern_prototype_html(extra_script=hijack_js),
        encoding="utf-8",
    )

    report = check_prototype(tmp_path)
    assert report.passed is True
    warn_codes = {w.code for w in report.warnings}
    assert "PROTO_UNREQUESTED_BROWSER_HIJACK" in warn_codes
    assert "Ctrl+F" in report.metrics["unrequested_browser_hijacks"]

    # Quando Ctrl+F é explicitamente solicitado (opt-in), o warning desaparece.
    _write_modern_ux_map(
        tmp_path,
        shortcuts=[
            {
                "key": "Ctrl+F",
                "action": "focus_search",
                "browser_conflict_mitigation": "preventDefault na grade",
            }
        ],
    )
    opt_in_report = check_prototype(tmp_path)
    assert all(w.code != "PROTO_UNREQUESTED_BROWSER_HIJACK" for w in opt_in_report.warnings)


def test_excessive_kbd_clutter_warning_without_opt_in(tmp_path: Path) -> None:
    """Emite warning PROTO_EXCESSIVE_KBD_CLUTTER com > 2 tags <kbd> na UI sem atalhos opt-in."""
    _write_modern_ux_map(tmp_path, shortcuts=[])
    proto_dir = tmp_path / "prototype"
    proto_dir.mkdir(parents=True)
    html = _clean_modern_prototype_html(
        extra_body="<div><kbd>J</kbd> <kbd>K</kbd> <kbd>F2</kbd></div>"
    )
    (proto_dir / "index.html").write_text(html, encoding="utf-8")

    report = check_prototype(tmp_path)
    warn_codes = {w.code for w in report.warnings}
    assert "PROTO_EXCESSIVE_KBD_CLUTTER" in warn_codes
    assert report.metrics["visible_kbd_count"] == 3


def test_wcag_contrast_failure_outside_root_and_external_cdn_block(tmp_path: Path) -> None:
    """Detecta contraste WCAG AA insuficiente fora de :root e bloqueia CDN externa (PROTO_EXTERNAL_ASSET)."""
    _write_modern_ux_map(tmp_path)
    proto_dir = tmp_path / "prototype"
    proto_dir.mkdir(parents=True)

    # Contraste baixo em regra CSS comum fora de :root (#94a3b8 sobre #ffffff ≈ 2.56:1 < 4.5:1)
    bad_contrast_html = _clean_modern_prototype_html(
        extra_style=".muted-caption { color: #94a3b8; background-color: #ffffff; }"
    )
    (proto_dir / "index.html").write_text(bad_contrast_html, encoding="utf-8")

    contrast_report = check_prototype(tmp_path)
    assert contrast_report.passed is False
    contrast_errors = [e for e in contrast_report.errors if e.code == "PROTO_CONTRAST_FAILURE"]
    assert len(contrast_errors) == 1
    assert ".muted-caption" in contrast_errors[0].message

    # Bloqueio de CDN externa em <link> e em folha CSS local referenciada.
    (proto_dir / "local.css").write_text(
        '@import url("https://fonts.example.invalid/inter.css");\n',
        encoding="utf-8",
    )
    cdn_html = _clean_modern_prototype_html().replace(
        "<style>",
        '<link rel="stylesheet" href="https://cdn.example.invalid/app.css" />'
        '<link rel="stylesheet" href="./local.css" /><style>',
    )
    (proto_dir / "index.html").write_text(cdn_html, encoding="utf-8")

    cdn_report = check_prototype(tmp_path)
    assert cdn_report.passed is False
    codes = {e.code for e in cdn_report.errors}
    assert "PROTO_EXTERNAL_ASSET" in codes
    assert cdn_report.metrics["external_resources_count"] >= 2


def test_missing_shadow_it_and_unmitigated_opt_in_shortcut(tmp_path: Path) -> None:
    """Bloqueia omissão de SH-* declarado e falta de preventDefault() para atalho opt-in conflitante."""
    _write_modern_ux_map(
        tmp_path,
        absorbs_shadow_it=["SH-001", "SH-002"],
        shortcuts=[
            {
                "key": "F2",
                "action": "inline_edit",
                "browser_conflict_mitigation": "preventDefault na celula",
            }
        ],
    )
    proto_dir = tmp_path / "prototype"
    proto_dir.mkdir(parents=True)
    html = _clean_modern_prototype_html().replace('data-reforge-shadow="SH-001"', "")
    (proto_dir / "index.html").write_text(html, encoding="utf-8")

    report = check_prototype(tmp_path)
    assert report.passed is False
    codes = {e.code for e in report.errors}
    assert "PROTO_MISSING_SHADOW_IT" in codes
    assert "PROTO_UNMITIGATED_SHORTCUT" in codes
    assert report.metrics["shadow_it_missing"] == ["SH-001", "SH-002"]


def test_missing_view_navigation_and_strict_mode_and_cli(tmp_path: Path) -> None:
    """Valida warning de rota multi-view ausente, promoção --strict e exit codes da CLI/standalone."""
    _write_modern_ux_map(
        tmp_path,
        views=[
            {"id": "v1", "route": "/pedidos", "title": "Pedidos", "purpose": "Fila"},
            {"id": "v2", "route": "/relatorios", "title": "Relatórios", "purpose": "Análise"},
        ],
        create_design_doc=False,
    )
    proto_dir = tmp_path / "prototype"
    proto_dir.mkdir(parents=True)
    (proto_dir / "index.html").write_text(_clean_modern_prototype_html(), encoding="utf-8")

    relaxed = check_prototype(tmp_path, strict=False)
    assert relaxed.passed is True
    warn_codes = {w.code for w in relaxed.warnings}
    assert "PROTO_MISSING_VIEW_NAVIGATION" in warn_codes
    assert "PROTO_MISSING_DESIGN_SYSTEM_DOC" in warn_codes

    strict = check_prototype(tmp_path, strict=True)
    assert strict.passed is False
    assert strict.warnings == []
    err_codes = {e.code for e in strict.errors}
    assert "PROTO_MISSING_VIEW_NAVIGATION" in err_codes
    assert "PROTO_MISSING_DESIGN_SYSTEM_DOC" in err_codes

    # CLI e standalone em protótipo válido vs. reprovado em --strict.
    ok_res = runner.invoke(app, ["prototype-check", str(tmp_path), "--json"])
    assert ok_res.exit_code == 0, ok_res.stdout
    ok_data = json.loads(ok_res.stdout)
    assert ok_data["passed"] is True

    fail_res = runner.invoke(app, ["prototype-check", str(tmp_path), "--strict", "--json"])
    assert fail_res.exit_code == 2
    fail_data = json.loads(fail_res.stdout)
    assert fail_data["passed"] is False

    assert prototype_check_main([str(tmp_path), "--json"]) == 0
    assert prototype_check_main([str(tmp_path), "--strict", "--json"]) == 2


def test_design_system_ref_traversal_is_blocked(tmp_path: Path) -> None:
    """Rejeita design_system_ref que tente escapar de reforge_dir (ex.: ../../etc/passwd)."""
    outside_secret = tmp_path / "outside.md"
    outside_secret.write_text("# Segredo externo\n", encoding="utf-8")

    reforge_dir = tmp_path / "case-reforge"
    proto_dir = reforge_dir / "prototype"
    proto_dir.mkdir(parents=True)
    (proto_dir / "index.html").write_text(_clean_modern_prototype_html(), encoding="utf-8")

    for unsafe_ref in ("../../etc/passwd", "../outside.md"):
        _write_modern_ux_map(reforge_dir, create_design_doc=False)
        ux_map_path = reforge_dir / "reimagine" / "ux-consolidation-map.yaml"
        write_yaml_file(
            ux_map_path,
            {
                "version": 1,
                "ux_profile": "modern-saas",
                "navigation_shell": "sidebar",
                "workspaces": [
                    {
                        "id": "WS-001",
                        "name": "Liberação de Pedidos",
                        "primary_object": "Order",
                        "replaces_legacy_screens": ["SCR-001", "SCR-002"],
                        "absorbs_shadow_it": ["SH-001"],
                        "layout_pattern": "master-detail-drawer",
                        "ux_profile": "modern-saas",
                        "design_system_ref": unsafe_ref,
                        "rule_allocation": [
                            {
                                "rule_id": "BR-001",
                                "target_surface": "Painel de aprovação",
                                "state_guard": "Exige perfil Gestor acima do limite disponível",
                            }
                        ],
                    }
                ],
            },
        )

        report = check_prototype(reforge_dir)
        assert report.passed is False, f"Esperava reprovação para design_system_ref={unsafe_ref}"
        err_codes = {err.code for err in report.errors}
        assert "PROTO_UNSAFE_LOCAL_ASSET" in err_codes
        assert report.metrics["design_system_doc_present"] is False
