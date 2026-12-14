"""Testes determinísticos do validador scripts/prototype_check.py e comando CLI prototype-check."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from typer.testing import CliRunner

from codesteer_reforge.cli import app
from scripts.prototype_check import (
    check_prototype,
    compute_wcag_contrast_ratio,
    main as prototype_check_main,
    parse_css_color,
)
from tests.conftest import EXAMPLE_ORDER_RELEASE_DIR, write_yaml_file

runner = CliRunner()


def _valid_prototype_html() -> str:
    """Retorna um protótipo HTML/CSS/JS mínimo, autocontido e conforme Postura Soberana."""
    return """<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="UTF-8" />
  <title>WS-001 Protótipo Válido</title>
  <style>
    :root {
      --bg-app: #f4f6f8;
      --bg-surface: #ffffff;
      --text-primary: #0f172a;
      --text-secondary: #475569;
      --ok-bg: #dcfce7;
      --ok-text: #166534;
    }
    body[data-density="comfortable"] { padding: 14px; }
    .num { font-variant-numeric: tabular-nums; }
    button:focus-visible { outline: 2px solid #1d4ed8; }
  </style>
</head>
<body data-density="compact">
  <table role="grid">
    <tbody>
      <tr tabindex="0"><td>ORD-1001</td><td class="num">SH-001: 18.4%</td></tr>
    </tbody>
  </table>
  <script>
    window.addEventListener("keydown", (e) => {
      if (e.key === "F2") {
        e.preventDefault();
      }
    });
    window.addEventListener("beforeunload", () => {});
  </script>
</body>
</html>
"""


def _write_minimal_ux_map(
    reforge_dir: Path,
    *,
    surface_mode: str = "operate",
    absorbs_shadow_it: list[str] | None = None,
    shortcuts: list[dict[str, str]] | None = None,
) -> None:
    """Grava um ux-consolidation-map.yaml mínimo em tmp_path para isolar testes."""
    reimagine = reforge_dir / "reimagine"
    reimagine.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": 1,
        "workspaces": [
            {
                "id": "WS-001",
                "name": "Workspace Teste",
                "primary_object": "Order",
                "replaces_legacy_screens": ["SCR-001", "SCR-002"],
                "absorbs_shadow_it": absorbs_shadow_it if absorbs_shadow_it is not None else ["SH-001"],
                "layout_pattern": "master-detail-with-risk-drawer",
                "surface_mode": surface_mode,
                "design_system_ref": "reimagine/DESIGN.md",
                "density_modes": ["compact", "comfortable"],
                "keyboard_shortcuts": shortcuts
                if shortcuts is not None
                else [
                    {
                        "key": "F2",
                        "action": "inline_edit",
                        "browser_conflict_mitigation": "preventDefault na celula",
                    },
                    {
                        "key": "F5",
                        "action": "dirty_guard",
                        "browser_conflict_mitigation": "listener beforeunload ativo",
                    },
                ],
                "rule_allocation": [
                    {
                        "rule_id": "BR-001",
                        "target_surface": "WS-001.Panel",
                        "state_guard": "Exige permissao MANAGER acima do limite",
                    }
                ],
            }
        ],
    }
    write_yaml_file(reimagine / "ux-consolidation-map.yaml", payload)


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


def test_prototype_check_passes_cleanly_on_reference_example() -> None:
    """O exemplo oficial order-release-reforge deve passar com 0 erros e 0 alertas."""
    report = check_prototype(EXAMPLE_ORDER_RELEASE_DIR)
    assert report.passed is True
    assert report.surface_mode == "operate"
    assert report.errors == []
    assert report.warnings == []
    assert report.metrics["external_resources_count"] == 0
    assert report.metrics["design_system_doc_present"] is True
    assert report.metrics["contrast_pairs_checked"]["--text-primary / --bg-surface"] >= 15.0


def test_prototype_check_blocks_external_cdn_assets(tmp_path: Path) -> None:
    """Detecta e bloqueia CDN externa em <link>, <script> e @import CSS."""
    _write_minimal_ux_map(tmp_path)
    (tmp_path / "reimagine" / "DESIGN.md").write_text("# DESIGN\n", encoding="utf-8")
    proto_dir = tmp_path / "prototype"
    proto_dir.mkdir(parents=True)
    html = _valid_prototype_html().replace(
        "<style>",
        '<link rel="stylesheet" href="https://cdn.example.invalid/style.css" /><style>@import url("https://fonts.example.invalid/inter.css");',
    )
    (proto_dir / "index.html").write_text(html, encoding="utf-8")

    report = check_prototype(tmp_path)
    assert report.passed is False
    codes = {issue.code for issue in report.errors}
    assert "PROTO_EXTERNAL_ASSET" in codes
    assert report.metrics["external_resources_count"] >= 2


def test_prototype_check_blocks_wcag_contrast_failure_in_root_tokens(tmp_path: Path) -> None:
    """Bloqueia pares de tokens semânticos em :root com contraste WCAG 2.1 AA < 4.5:1."""
    _write_minimal_ux_map(tmp_path)
    (tmp_path / "reimagine" / "DESIGN.md").write_text("# DESIGN\n", encoding="utf-8")
    proto_dir = tmp_path / "prototype"
    proto_dir.mkdir(parents=True)
    html = _valid_prototype_html().replace("--text-primary: #0f172a;", "--text-primary: #9ca3af;")
    (proto_dir / "index.html").write_text(html, encoding="utf-8")

    report = check_prototype(tmp_path)
    assert report.passed is False
    contrast_errors = [issue for issue in report.errors if issue.code == "PROTO_CONTRAST_FAILURE"]
    assert len(contrast_errors) >= 1
    assert "--text-primary / --bg-surface" in contrast_errors[0].message


def test_prototype_check_blocks_missing_shadow_it_and_unmitigated_shortcuts(tmp_path: Path) -> None:
    """Bloqueia omissão de SH-* declarado e falta de preventDefault() no script."""
    _write_minimal_ux_map(tmp_path, absorbs_shadow_it=["SH-001", "SH-002"])
    (tmp_path / "reimagine" / "DESIGN.md").write_text("# DESIGN\n", encoding="utf-8")
    proto_dir = tmp_path / "prototype"
    proto_dir.mkdir(parents=True)
    html = (
        _valid_prototype_html()
        .replace("SH-001: 18.4%", "Margem oculta")
        .replace("e.preventDefault();", "// sem mitigacao")
    )
    (proto_dir / "index.html").write_text(html, encoding="utf-8")

    report = check_prototype(tmp_path)
    assert report.passed is False
    codes = {issue.code for issue in report.errors}
    assert "PROTO_MISSING_SHADOW_IT" in codes
    assert "PROTO_UNMITIGATED_SHORTCUT" in codes
    assert report.metrics["shadow_it_missing"] == ["SH-001", "SH-002"]


def test_prototype_check_respects_non_operate_surface_mode(tmp_path: Path) -> None:
    """Em surface_mode='read' ou 'persuade', não exige densidade compact nem Roving Tabindex."""
    _write_minimal_ux_map(tmp_path, surface_mode="read", absorbs_shadow_it=[], shortcuts=[])
    (tmp_path / "reimagine" / "DESIGN.md").write_text("# DESIGN\n", encoding="utf-8")
    proto_dir = tmp_path / "prototype"
    proto_dir.mkdir(parents=True)
    html = """<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="UTF-8" />
  <style>
    :root { --bg-surface: #ffffff; --text-primary: #111827; }
    body { background: var(--bg-surface); color: var(--text-primary); }
  </style>
</head>
<body><article><h1>Relatório Executivo</h1><p>Leitura confortável.</p></article></body>
</html>
"""
    (proto_dir / "index.html").write_text(html, encoding="utf-8")

    report = check_prototype(tmp_path)
    assert report.surface_mode == "read"
    assert report.passed is True
    assert report.errors == []


def test_prototype_check_strict_promotes_hygiene_warnings_to_errors(tmp_path: Path) -> None:
    """No modo --strict, alertas de higiene (ex.: ausência de DESIGN.md e tabular-nums) viram erros."""
    _write_minimal_ux_map(tmp_path)
    proto_dir = tmp_path / "prototype"
    proto_dir.mkdir(parents=True)
    html = _valid_prototype_html().replace("font-variant-numeric: tabular-nums;", "")
    (proto_dir / "index.html").write_text(html, encoding="utf-8")

    relaxed = check_prototype(tmp_path, strict=False)
    assert relaxed.passed is True
    warn_codes = {w.code for w in relaxed.warnings}
    assert "PROTO_MISSING_DESIGN_SYSTEM_DOC" in warn_codes
    assert "PROTO_MISSING_TABULAR_NUMS" in warn_codes

    strict = check_prototype(tmp_path, strict=True)
    assert strict.passed is False
    assert strict.warnings == []
    err_codes = {e.code for e in strict.errors}
    assert "PROTO_MISSING_DESIGN_SYSTEM_DOC" in err_codes
    assert "PROTO_MISSING_TABULAR_NUMS" in err_codes


def test_cli_and_standalone_prototype_check_exit_codes(tmp_path: Path) -> None:
    """Valida comando CLI `codesteer-reforge prototype-check --json` e script standalone."""
    ok_res = runner.invoke(app, ["prototype-check", str(EXAMPLE_ORDER_RELEASE_DIR), "--json"])
    assert ok_res.exit_code == 0, ok_res.stdout
    ok_data = json.loads(ok_res.stdout)
    assert ok_data["passed"] is True
    assert ok_data["surface_mode"] == "operate"

    # Cria cópia com defeito de CDN e confirma exit code 2.
    broken = tmp_path / "broken-reforge"
    shutil.copytree(EXAMPLE_ORDER_RELEASE_DIR, broken)
    proto_path = broken / "prototype" / "index.html"
    proto_path.write_text(
        proto_path.read_text(encoding="utf-8").replace(
            "</head>", '<script src="https://cdn.example.invalid/app.js"></script></head>'
        ),
        encoding="utf-8",
    )

    fail_res = runner.invoke(app, ["prototype-check", str(broken), "--json"])
    assert fail_res.exit_code == 2
    fail_data = json.loads(fail_res.stdout)
    assert fail_data["passed"] is False
    assert any(e["code"] == "PROTO_EXTERNAL_ASSET" for e in fail_data["errors"])

    # Execução standalone via main().
    assert prototype_check_main([str(EXAMPLE_ORDER_RELEASE_DIR), "--json"]) == 0
    assert prototype_check_main([str(broken), "--json"]) == 2
