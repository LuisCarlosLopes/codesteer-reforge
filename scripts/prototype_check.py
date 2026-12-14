"""Linter determinístico do protótipo HTML/CSS/JS (.reforge/prototype/index.html).

Valida autocontenção offline (0 CDN), Postura Soberana (densidade compact/comfortable em modo
operate), mitigação real de teclado/browser, cobertura de Shadow IT (SH-*), contraste WCAG 2.1 AA
dos tokens semânticos em :root e higiene anti-slop. Opcionalmente agrega achados read-only do
detector externo pbakaus/impeccable quando solicitado via --with-impeccable.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import yaml

# Permite execução direta via `python scripts/prototype_check.py` sem alterar PYTHONPATH.
if __package__ in {None, ""}:
    _ROOT_DIR = Path(__file__).resolve().parent.parent
    if str(_ROOT_DIR) not in sys.path:
        sys.path.insert(0, str(_ROOT_DIR))

from scripts._platform import configure_utf8_stdio, resolve_user_path
from scripts.impeccable_bridge import run_impeccable_detect

VALID_SURFACE_MODES: tuple[str, ...] = ("operate", "read", "persuade", "experience")
DEFAULT_SURFACE_MODE: str = "operate"

# Pares canônicos (foreground, background) verificados segundo WCAG 2.1 AA (>= 4.5:1).
WCAG_AA_MIN_CONTRAST: float = 4.5
SEMANTIC_CONTRAST_PAIRS: tuple[tuple[str, str], ...] = (
    ("--text-primary", "--bg-surface"),
    ("--text-primary", "--bg-app"),
    ("--text-secondary", "--bg-surface"),
    ("--ok-text", "--ok-bg"),
    ("--warn-text", "--warn-bg"),
    ("--danger-text", "--danger-bg"),
    ("--info-text", "--info-bg"),
    ("--text", "--bg"),
    ("--fg", "--bg"),
    ("--color-text", "--color-bg"),
)

# Atalhos que disputam diretamente com o navegador e exigem preventDefault() no protótipo.
CONFLICTING_BROWSER_KEYS: frozenset[str] = frozenset(
    {"f2", "ctrl+f", "cmd+f", "ctrl+k", "cmd+k", "ctrl+enter", "cmd+enter"}
)
DIRTY_GUARD_KEYS: frozenset[str] = frozenset({"f5", "ctrl+r", "cmd+r"})

_EXTERNAL_URL_ATTRS: frozenset[str] = frozenset({"src", "href", "poster", "action"})
_EXTERNAL_URL_TAGS: frozenset[str] = frozenset(
    {"script", "link", "img", "iframe", "source", "video", "audio"}
)
_EXTERNAL_SCHEME_RE: re.Pattern[str] = re.compile(r"^\s*(https?:)?//", re.IGNORECASE)
_CSS_EXTERNAL_URL_RE: re.Pattern[str] = re.compile(
    r"(?:@import\s+(?:url\()?['\"]?\s*(?:https?:)?//|url\(\s*['\"]?\s*(?:https?:)?//)",
    re.IGNORECASE,
)
_ROOT_BLOCK_RE: re.Pattern[str] = re.compile(r":root\s*\{([^}]*)\}", re.DOTALL | re.IGNORECASE)
_CSS_VAR_DECL_RE: re.Pattern[str] = re.compile(r"(--[a-zA-Z0-9_-]+)\s*:\s*([^;]+);")
_HEX_COLOR_RE: re.Pattern[str] = re.compile(r"^#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
_RGB_COLOR_RE: re.Pattern[str] = re.compile(
    r"^rgb\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*\)$",
    re.IGNORECASE,
)
_OUTLINE_NONE_RE: re.Pattern[str] = re.compile(r"outline\s*:\s*(?:none|0)\b", re.IGNORECASE)
_FOCUS_ALTERNATIVE_RE: re.Pattern[str] = re.compile(
    r"(?::focus-visible|:focus\s*\{[^}]*(?:box-shadow|border-color|outline\s*:\s*[1-9]))",
    re.DOTALL | re.IGNORECASE,
)
_IMPORTANT_RE: re.Pattern[str] = re.compile(r"!important\b", re.IGNORECASE)
_DATA_DENSITY_RE: re.Pattern[str] = re.compile(r"data-density", re.IGNORECASE)
_TABINDEX_RE: re.Pattern[str] = re.compile(r"\btabindex\b", re.IGNORECASE)
_ARIA_GRID_RE: re.Pattern[str] = re.compile(
    r'role\s*=\s*["\'](?:grid|listbox|table|treegrid)["\']|<table\b',
    re.IGNORECASE,
)
_HTML_COMMENT_RE: re.Pattern[str] = re.compile(r"<!--.*?-->", re.DOTALL)
_JS_BLOCK_COMMENT_RE: re.Pattern[str] = re.compile(r"/\*.*?\*/", re.DOTALL)
_JS_LINE_COMMENT_RE: re.Pattern[str] = re.compile(r"(?<!:)//[^\n]*")


def _strip_comments(text: str, *, is_js: bool = False) -> str:
    """Remove comentários HTML ou JS para impedir que TODOs/comentários mascarem ausência real."""
    cleaned = _HTML_COMMENT_RE.sub("", text)
    if is_js:
        cleaned = _JS_BLOCK_COMMENT_RE.sub("", cleaned)
        cleaned = _JS_LINE_COMMENT_RE.sub("", cleaned)
    return cleaned


@dataclass(frozen=True)
class PrototypeIssue:
    """Representa um erro ou alerta determinístico encontrado na auditoria do protótipo."""

    code: str
    severity: str  # "error" ou "warning"
    check: str
    message: str
    source: str = "prototype_check"
    detail: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serializa o achado para dicionário JSON."""
        data: dict[str, Any] = {
            "code": self.code,
            "severity": self.severity,
            "check": self.check,
            "message": self.message,
            "source": self.source,
        }
        if self.detail is not None:
            data["detail"] = self.detail
        return data


@dataclass
class PrototypeCheckReport:
    """Resultado consolidado da auditoria determinística do protótipo clicável."""

    passed: bool
    prototype_path: str
    surface_mode: str
    errors: list[PrototypeIssue] = field(default_factory=list)
    warnings: list[PrototypeIssue] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)
    impeccable: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serializa o relatório completo para dicionário JSON."""
        payload: dict[str, Any] = {
            "passed": self.passed,
            "prototype_path": self.prototype_path,
            "surface_mode": self.surface_mode,
            "errors": [item.to_dict() for item in self.errors],
            "warnings": [item.to_dict() for item in self.warnings],
            "metrics": dict(self.metrics),
        }
        if self.impeccable is not None:
            payload["impeccable"] = dict(self.impeccable)
        return payload


class _PrototypeHtmlExtractor(HTMLParser):
    """Parser HTML baseado na stdlib para coletar tags de recurso externo, <style> e <script>."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.external_resources: list[str] = []
        self.style_blocks: list[str] = []
        self.script_blocks: list[str] = []
        self.inline_styles: list[str] = []
        self.has_tabindex_attr: bool = False
        self.has_aria_grid_or_table: bool = False
        self.density_attr_values: set[str] = set()
        self._in_style: bool = False
        self._in_script: bool = False
        self._buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_lower = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}

        if tag_lower in _EXTERNAL_URL_TAGS:
            for attr_name in _EXTERNAL_URL_ATTRS:
                val = attr_map.get(attr_name, "")
                if val and _EXTERNAL_SCHEME_RE.match(val):
                    self.external_resources.append(f"<{tag_lower} {attr_name}=\"{val.strip()}\">")

        if "style" in attr_map and attr_map["style"].strip():
            self.inline_styles.append(attr_map["style"])
            if _CSS_EXTERNAL_URL_RE.search(attr_map["style"]):
                self.external_resources.append(f"<{tag_lower} style=\"...\">")

        if "tabindex" in attr_map:
            self.has_tabindex_attr = True

        if tag_lower == "table" or attr_map.get("role", "").lower() in {
            "grid",
            "listbox",
            "table",
            "treegrid",
        }:
            self.has_aria_grid_or_table = True

        if "data-density" in attr_map and attr_map["data-density"].strip():
            self.density_attr_values.add(attr_map["data-density"].strip().lower())

        if tag_lower == "style":
            self._in_style = True
            self._buf = []
        elif tag_lower == "script":
            self._in_script = True
            self._buf = []

    def handle_endtag(self, tag: str) -> None:
        tag_lower = tag.lower()
        if tag_lower == "style" and self._in_style:
            self.style_blocks.append("".join(self._buf))
            self._in_style = False
            self._buf = []
        elif tag_lower == "script" and self._in_script:
            self.script_blocks.append("".join(self._buf))
            self._in_script = False
            self._buf = []

    def handle_data(self, data: str) -> None:
        if self._in_style or self._in_script:
            self._buf.append(data)


def parse_css_color(value: str) -> tuple[int, int, int] | None:
    """Converte uma cor CSS hex (#rgb / #rrggbb) ou rgb(r, g, b) em tupla RGB (0..255)."""
    cleaned = value.strip()
    hex_match = _HEX_COLOR_RE.match(cleaned)
    if hex_match:
        digits = hex_match.group(1)
        if len(digits) == 3:
            return tuple(int(ch * 2, 16) for ch in digits)  # type: ignore[return-value]
        return (int(digits[0:2], 16), int(digits[2:4], 16), int(digits[4:6], 16))

    rgb_match = _RGB_COLOR_RE.match(cleaned)
    if rgb_match:
        channels = tuple(int(rgb_match.group(i)) for i in (1, 2, 3))
        if all(0 <= ch <= 255 for ch in channels):
            return channels  # type: ignore[return-value]

    return None


def compute_wcag_contrast_ratio(
    fg_rgb: tuple[int, int, int],
    bg_rgb: tuple[int, int, int],
) -> float:
    """Calcula a razão de contraste WCAG 2.1 entre duas cores RGB."""

    def _relative_luminance(rgb: tuple[int, int, int]) -> float:
        linear: list[float] = []
        for channel in rgb:
            c = channel / 255.0
            linear.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]

    lum_fg = _relative_luminance(fg_rgb)
    lum_bg = _relative_luminance(bg_rgb)
    lighter = max(lum_fg, lum_bg)
    darker = min(lum_fg, lum_bg)
    return (lighter + 0.05) / (darker + 0.05)


def extract_root_css_tokens(css_text: str) -> dict[str, str]:
    """Extrai declarações de custom properties (--token: valor) dos blocos :root do CSS."""
    tokens: dict[str, str] = {}
    for block in _ROOT_BLOCK_RE.findall(css_text):
        for name, value in _CSS_VAR_DECL_RE.findall(block):
            tokens[name.strip().lower()] = value.strip()
    return tokens


def _load_ux_map(reforge_dir: Path | None) -> dict[str, Any] | None:
    """Carrega reimagine/ux-consolidation-map.yaml quando disponível no diretório Reforge."""
    if reforge_dir is None:
        return None
    ux_path = reforge_dir / "reimagine" / "ux-consolidation-map.yaml"
    if not ux_path.is_file():
        return None
    try:
        parsed = yaml.safe_load(ux_path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _resolve_ux_context(
    ux_data: dict[str, Any] | None,
) -> tuple[str, list[str], list[str], list[str], str | None]:
    """Extrai surface_mode predominante, shadow_it, atalhos conflitantes, dirty guards e design_system_ref."""
    if not ux_data:
        return DEFAULT_SURFACE_MODE, [], [], [], None

    workspaces = [w for w in (ux_data.get("workspaces") or []) if isinstance(w, dict)]
    if not workspaces:
        return DEFAULT_SURFACE_MODE, [], [], [], None

    modes: list[str] = []
    shadow_ids: list[str] = []
    conflicting_keys: list[str] = []
    dirty_keys: list[str] = []
    design_system_ref: str | None = None

    for ws in workspaces:
        raw_mode = str(ws.get("surface_mode") or DEFAULT_SURFACE_MODE).strip().lower()
        modes.append(raw_mode if raw_mode in VALID_SURFACE_MODES else DEFAULT_SURFACE_MODE)

        if design_system_ref is None and isinstance(ws.get("design_system_ref"), str):
            ref_str = ws["design_system_ref"].strip()
            if ref_str:
                design_system_ref = ref_str

        for sh_id in ws.get("absorbs_shadow_it") or []:
            sh_str = str(sh_id).strip()
            if sh_str and sh_str not in shadow_ids:
                shadow_ids.append(sh_str)

        for shortcut in ws.get("keyboard_shortcuts") or []:
            if not isinstance(shortcut, dict):
                continue
            raw_key = str(shortcut.get("key") or "").strip()
            norm_key = "".join(raw_key.lower().split())
            if norm_key in CONFLICTING_BROWSER_KEYS and raw_key not in conflicting_keys:
                conflicting_keys.append(raw_key)
            if norm_key in DIRTY_GUARD_KEYS and raw_key not in dirty_keys:
                dirty_keys.append(raw_key)

    # Se qualquer workspace exige modo operate, o protótipo unificado deve honrar Postura Soberana.
    surface_mode = "operate" if "operate" in modes else modes[0]
    return surface_mode, shadow_ids, conflicting_keys, dirty_keys, design_system_ref


def check_prototype(
    reforge_or_html: Path,
    *,
    strict: bool = False,
    with_impeccable: bool = False,
    allow_npx: bool = False,
) -> PrototypeCheckReport:
    """Executa auditoria determinística completa sobre prototype/index.html."""
    resolved_input = resolve_user_path(reforge_or_html)
    reforge_dir: Path | None = None
    if resolved_input.is_file():
        prototype_path = resolved_input
        if prototype_path.parent.name == "prototype":
            reforge_dir = prototype_path.parent.parent
    else:
        reforge_dir = (
            resolved_input / ".reforge"
            if (resolved_input / ".reforge").is_dir()
            and not (resolved_input / "prototype" / "index.html").is_file()
            else resolved_input
        )
        prototype_path = reforge_dir / "prototype" / "index.html"

    ux_data = _load_ux_map(reforge_dir)
    surface_mode, shadow_ids, conflicting_keys, dirty_keys, design_system_ref = _resolve_ux_context(
        ux_data
    )

    errors: list[PrototypeIssue] = []
    warnings: list[PrototypeIssue] = []

    if not prototype_path.is_file():
        errors.append(
            PrototypeIssue(
                code="PROTO_MISSING_FILE",
                severity="error",
                check="self_contained",
                message=f"Protótipo clicável não encontrado: {prototype_path}",
            )
        )
        return PrototypeCheckReport(
            passed=False,
            prototype_path=str(prototype_path),
            surface_mode=surface_mode,
            errors=errors,
            warnings=warnings,
            metrics={"exists": False},
        )

    html_text = prototype_path.read_text(encoding="utf-8")
    extractor = _PrototypeHtmlExtractor()
    extractor.feed(html_text)
    extractor.close()

    css_text = "\n".join(extractor.style_blocks)
    js_text = _strip_comments("\n".join(extractor.script_blocks), is_js=True)
    effective_html_without_comments = _strip_comments(html_text, is_js=False)
    for raw_script in extractor.script_blocks:
        effective_html_without_comments = effective_html_without_comments.replace(
            raw_script, _strip_comments(raw_script, is_js=True)
        )

    # 1. Autocontenção offline (zero CDN / URLs externas em tags e CSS).
    external_hits = list(extractor.external_resources)
    for match in _CSS_EXTERNAL_URL_RE.finditer(css_text):
        external_hits.append(match.group(0).strip())

    if external_hits:
        errors.append(
            PrototypeIssue(
                code="PROTO_EXTERNAL_ASSET",
                severity="error",
                check="self_contained",
                message=(
                    f"Protótipo não é autocontido offline: {len(external_hits)} recurso(s) externo(s) "
                    f"encontrado(s) ({', '.join(external_hits[:3])})."
                ),
                detail="; ".join(external_hits),
            )
        )

    # 2. Densidade e Postura Soberana (obrigatório em surface_mode == 'operate').
    lower_html = effective_html_without_comments.lower()
    has_density_attr = bool(_DATA_DENSITY_RE.search(effective_html_without_comments))
    has_compact = ("compact" in extractor.density_attr_values) or (
        'data-density="compact"' in lower_html
        or "data-density='compact'" in lower_html
        or ('"compact"' in lower_html and has_density_attr)
        or ("'compact'" in lower_html and has_density_attr)
    )
    has_comfortable = ("comfortable" in extractor.density_attr_values) or (
        'data-density="comfortable"' in lower_html
        or "data-density='comfortable'" in lower_html
        or ('"comfortable"' in lower_html and has_density_attr)
        or ("'comfortable'" in lower_html and has_density_attr)
    )

    if surface_mode == "operate":
        if not has_compact:
            errors.append(
                PrototypeIssue(
                    code="PROTO_MISSING_DENSITY_COMPACT",
                    severity="error",
                    check="sovereign_posture",
                    message=(
                        "Workspace em modo 'operate' deve suportar densidade padrão 'compact' "
                        "(ex.: data-density=\"compact\")."
                    ),
                )
            )
        if not has_comfortable:
            warnings.append(
                PrototypeIssue(
                    code="PROTO_MISSING_DENSITY_COMFORTABLE",
                    severity="warning",
                    check="sovereign_posture",
                    message=(
                        "Modo de densidade alternativo 'comfortable' não encontrado no protótipo "
                        "(recomendado junto com 'compact')."
                    ),
                )
            )

    # 3. Operação keyboard-first, ARIA e mitigação real de conflitos de browser.
    has_tabindex = extractor.has_tabindex_attr or bool(_TABINDEX_RE.search(js_text))
    has_aria_grid = extractor.has_aria_grid_or_table or bool(
        _ARIA_GRID_RE.search(effective_html_without_comments)
    )
    has_prevent_default = "preventdefault" in js_text.lower()
    has_beforeunload = "beforeunload" in js_text.lower()

    if surface_mode == "operate":
        if not has_tabindex:
            errors.append(
                PrototypeIssue(
                    code="PROTO_MISSING_KEYBOARD_NAV",
                    severity="error",
                    check="keyboard_first",
                    message=(
                        "Navegação por teclado (Roving Tabindex / atributo tabindex) ausente no "
                        "protótipo em modo 'operate'."
                    ),
                )
            )
        if not has_aria_grid:
            warnings.append(
                PrototypeIssue(
                    code="PROTO_MISSING_ARIA_GRID",
                    severity="warning",
                    check="keyboard_first",
                    message=(
                        "Nenhuma estrutura tabular/ARIA (role='grid', role='listbox' ou <table>) "
                        "encontrada no protótipo 'operate'."
                    ),
                )
            )

    if conflicting_keys and not has_prevent_default:
        errors.append(
            PrototypeIssue(
                code="PROTO_UNMITIGATED_SHORTCUT",
                severity="error",
                check="browser_conflict",
                message=(
                    f"Atalhos conflitantes declarados no mapa UX ({', '.join(conflicting_keys)}), "
                    "mas o <script> do protótipo não implementa event.preventDefault()."
                ),
            )
        )

    if dirty_keys and not has_beforeunload:
        warnings.append(
            PrototypeIssue(
                code="PROTO_MISSING_DIRTY_GUARD",
                severity="warning",
                check="browser_conflict",
                message=(
                    f"Atalho de reload/dirty state declarado ({', '.join(dirty_keys)}), "
                    "mas listener 'beforeunload' não encontrado no protótipo."
                ),
            )
        )

    # 4. Cobertura real de Shadow IT (SH-*) declarado em absorbs_shadow_it.
    missing_shadow_ids = [
        sh_id for sh_id in shadow_ids if sh_id not in effective_html_without_comments
    ]
    if missing_shadow_ids:
        errors.append(
            PrototypeIssue(
                code="PROTO_MISSING_SHADOW_IT",
                severity="error",
                check="shadow_it",
                message=(
                    "Item(ns) de Shadow IT declarados em absorbs_shadow_it ausentes do protótipo: "
                    + ", ".join(missing_shadow_ids)
                ),
                detail=", ".join(missing_shadow_ids),
            )
        )

    # 5. Contraste determinístico WCAG 2.1 AA nos tokens semânticos de :root.
    root_tokens = extract_root_css_tokens(css_text)
    contrast_checked: dict[str, float] = {}
    for fg_token, bg_token in SEMANTIC_CONTRAST_PAIRS:
        if fg_token in root_tokens and bg_token in root_tokens:
            fg_rgb = parse_css_color(root_tokens[fg_token])
            bg_rgb = parse_css_color(root_tokens[bg_token])
            if fg_rgb is not None and bg_rgb is not None:
                ratio = round(compute_wcag_contrast_ratio(fg_rgb, bg_rgb), 2)
                pair_label = f"{fg_token} / {bg_token}"
                contrast_checked[pair_label] = ratio
                if ratio < WCAG_AA_MIN_CONTRAST:
                    errors.append(
                        PrototypeIssue(
                            code="PROTO_CONTRAST_FAILURE",
                            severity="error",
                            check="accessibility_wcag",
                            message=(
                                f"Contraste WCAG 2.1 AA insuficiente para {pair_label}: "
                                f"{ratio:.2f}:1 (mínimo exigido: {WCAG_AA_MIN_CONTRAST:.1f}:1; "
                                f"valores {root_tokens[fg_token]} sobre {root_tokens[bg_token]})."
                            ),
                        )
                    )

    # 6. Higiene visual e anti-slop estático.
    if not root_tokens:
        warnings.append(
            PrototypeIssue(
                code="PROTO_MISSING_DESIGN_TOKENS",
                severity="warning",
                check="craft_hygiene",
                message="Nenhum bloco :root com tokens CSS (--*) encontrado no protótipo.",
            )
        )

    if surface_mode == "operate" and "tabular-nums" not in css_text.lower():
        warnings.append(
            PrototypeIssue(
                code="PROTO_MISSING_TABULAR_NUMS",
                severity="warning",
                check="craft_hygiene",
                message=(
                    "Propriedade 'tabular-nums' ausente no CSS; recomendada em modo 'operate' "
                    "para alinhamento vertical de valores numéricos e monetários."
                ),
            )
        )

    important_count = len(_IMPORTANT_RE.findall(css_text))
    if important_count > 5:
        warnings.append(
            PrototypeIssue(
                code="PROTO_EXCESSIVE_IMPORTANT",
                severity="warning",
                check="craft_hygiene",
                message=f"Uso excessivo de '!important' no CSS do protótipo ({important_count} ocorrências).",
            )
        )

    if _OUTLINE_NONE_RE.search(css_text) and not _FOCUS_ALTERNATIVE_RE.search(css_text):
        warnings.append(
            PrototypeIssue(
                code="PROTO_OUTLINE_NONE_WITHOUT_FOCUS",
                severity="warning",
                check="accessibility_wcag",
                message=(
                    "Declaração 'outline: none' detectada sem substituto visível de foco "
                    "(:focus-visible ou :focus com box-shadow/border-color)."
                ),
            )
        )

    design_doc_exists = False
    if reforge_dir is not None:
        expected_design_rel = design_system_ref or "reimagine/DESIGN.md"
        design_doc_path = reforge_dir / expected_design_rel
        design_doc_exists = design_doc_path.is_file()
        if not design_doc_exists:
            warnings.append(
                PrototypeIssue(
                    code="PROTO_MISSING_DESIGN_SYSTEM_DOC",
                    severity="warning",
                    check="design_system",
                    message=(
                        f"Contrato de sistema visual '{expected_design_rel}' não encontrado em "
                        f"{reforge_dir} (recomendado antes da prototipação)."
                    ),
                )
            )

    # 7. Integração opcional read-only com pbakaus/impeccable (quando solicitada).
    impeccable_payload: dict[str, Any] | None = None
    if with_impeccable:
        imp_report = run_impeccable_detect(prototype_path, allow_npx=allow_npx)
        impeccable_payload = imp_report.to_dict()
        if not imp_report.available:
            warnings.append(
                PrototypeIssue(
                    code="IMPECCABLE_UNAVAILABLE",
                    severity="warning",
                    check="impeccable",
                    source="impeccable",
                    message=imp_report.error or "Detector Impeccable não disponível no ambiente.",
                )
            )
        elif imp_report.error:
            warnings.append(
                PrototypeIssue(
                    code="IMPECCABLE_EXECUTION_WARNING",
                    severity="warning",
                    check="impeccable",
                    source="impeccable",
                    message=imp_report.error,
                )
            )
        else:
            for finding in imp_report.findings:
                target_list = errors if finding.severity == "error" else warnings
                target_list.append(
                    PrototypeIssue(
                        code=f"IMPECCABLE_{finding.rule_id.upper().replace('-', '_')}",
                        severity=finding.severity,
                        check="impeccable",
                        source="impeccable",
                        message=finding.message,
                        detail=(
                            f"linha {finding.line}"
                            if finding.line is not None
                            else finding.element
                        ),
                    )
                )

    if strict and warnings:
        promoted = [
            PrototypeIssue(
                code=item.code,
                severity="error",
                check=item.check,
                message=f"[strict] {item.message}",
                source=item.source,
                detail=item.detail,
            )
            for item in warnings
        ]
        errors.extend(promoted)
        warnings = []

    metrics: dict[str, Any] = {
        "exists": True,
        "bytes": len(html_text.encode("utf-8")),
        "external_resources_count": len(external_hits),
        "root_tokens_count": len(root_tokens),
        "contrast_pairs_checked": contrast_checked,
        "has_compact": has_compact,
        "has_comfortable": has_comfortable,
        "has_tabindex": has_tabindex,
        "has_aria_grid_or_table": has_aria_grid,
        "has_prevent_default": has_prevent_default,
        "has_beforeunload": has_beforeunload,
        "shadow_it_expected": shadow_ids,
        "shadow_it_missing": missing_shadow_ids,
        "important_count": important_count,
        "design_system_doc_present": design_doc_exists,
    }

    return PrototypeCheckReport(
        passed=len(errors) == 0,
        prototype_path=str(prototype_path),
        surface_mode=surface_mode,
        errors=errors,
        warnings=warnings,
        metrics=metrics,
        impeccable=impeccable_payload,
    )


def _build_parser() -> argparse.ArgumentParser:
    """Constrói o parser CLI standalone para execução direta do script."""
    parser = argparse.ArgumentParser(
        prog="prototype_check.py",
        description="Audita deterministicamente .reforge/prototype/index.html.",
    )
    parser.add_argument(
        "target",
        nargs="?",
        default=".",
        help="Diretório do projeto, pasta .reforge ou caminho direto para prototype/index.html.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Promove alertas (warnings) de higiene visual para erros bloqueantes.",
    )
    parser.add_argument(
        "--with-impeccable",
        action="store_true",
        help="Adiciona achados read-only do detector pbakaus/impeccable quando instalado.",
    )
    parser.add_argument(
        "--json",
        dest="as_json",
        action="store_true",
        help="Emite o relatório estruturado em JSON.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Ponto de entrada standalone do validador determinístico de protótipo."""
    configure_utf8_stdio()
    args = _build_parser().parse_args(argv)
    report = check_prototype(
        Path(args.target),
        strict=args.strict,
        with_impeccable=args.with_impeccable,
    )

    if args.as_json:
        print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    else:
        status = "PASS" if report.passed else "FAIL"
        print(
            f"[{status}] Protótipo: {report.prototype_path} "
            f"(surface_mode={report.surface_mode}, errors={len(report.errors)}, warnings={len(report.warnings)})"
        )
        for err in report.errors:
            print(f"  ERROR [{err.code}] ({err.source}): {err.message}")
        for warn in report.warnings:
            print(f"  WARN  [{warn.code}] ({warn.source}): {warn.message}")

    return 0 if report.passed else 2


if __name__ == "__main__":
    raise SystemExit(main())
