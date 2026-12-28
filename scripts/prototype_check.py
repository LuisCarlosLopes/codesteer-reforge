"""Linter determinístico do protótipo multi-view HTML/CSS/JS (.reforge/prototype/).

Valida autocontenção offline (0 CDN), suporte multi-arquivo seguro (is_relative_to),
higiene anti-Spec-Slop (PROTO_VISIBLE_SPEC_SLOP e PROTO_EXCESSIVE_KBD_CLUTTER),
rastreabilidade invisível via data-reforge-shadow / data-reforge-rule,
atalhos de teclado estritamente opt-in (PROTO_UNREQUESTED_BROWSER_HIJACK),
contraste WCAG 2.1 AA em :root e em regras CSS fora de :root, landmarks semânticos
e navegação multi-view. Opcionalmente agrega achados read-only de pbakaus/impeccable.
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
VALID_UX_PROFILES: tuple[str, ...] = (
    "modern-saas",
    "executive-clean",
    "guided-workflow",
    "dense-operations",
)
DEFAULT_SURFACE_MODE: str = "operate"
DEFAULT_UX_PROFILE: str = "modern-saas"

# Pares canônicos (foreground, background) verificados segundo WCAG 2.1 AA (>= 4.5:1).
WCAG_AA_MIN_CONTRAST: float = 4.5
SEMANTIC_CONTRAST_PAIRS: tuple[tuple[str, str], ...] = (
    ("--text-primary", "--bg-surface"),
    ("--text-primary", "--bg-app"),
    ("--text-secondary", "--bg-surface"),
    ("--text-muted", "--bg-surface"),
    ("--accent-text", "--accent"),
    ("--accent", "--accent-soft"),
    ("--ok-text", "--ok-bg"),
    ("--warn-text", "--warn-bg"),
    ("--danger-text", "--danger-bg"),
    ("--info-text", "--info-bg"),
    ("--text", "--bg"),
    ("--fg", "--bg"),
    ("--color-text", "--color-bg"),
)

# Atalhos que disputam diretamente com o navegador quando solicitados em modo opt-in.
CONFLICTING_BROWSER_KEYS: frozenset[str] = frozenset(
    {"f2", "ctrl+f", "cmd+f", "ctrl+k", "cmd+k", "ctrl+enter", "cmd+enter"}
)
DIRTY_GUARD_KEYS: frozenset[str] = frozenset({"f5", "ctrl+r", "cmd+r"})

_VOID_HTML_TAGS: frozenset[str] = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)
_EXTERNAL_URL_ATTRS: frozenset[str] = frozenset({"src", "href", "poster", "action"})
_EXTERNAL_URL_TAGS: frozenset[str] = frozenset(
    {"script", "link", "img", "iframe", "source", "video", "audio"}
)
_EXTERNAL_SCHEME_RE: re.Pattern[str] = re.compile(r"^\s*(https?:)?//", re.IGNORECASE)
_CSS_EXTERNAL_URL_RE: re.Pattern[str] = re.compile(
    r"(?:@import\s+(?:url\()?['\"]?\s*(?:https?:)?//|url\(\s*['\"]?\s*(?:https?:)?//)",
    re.IGNORECASE,
)
_CSS_COMMENT_RE: re.Pattern[str] = re.compile(r"/\*.*?\*/", re.DOTALL)
_ROOT_BLOCK_RE: re.Pattern[str] = re.compile(r":root\s*\{([^}]*)\}", re.DOTALL | re.IGNORECASE)
_CSS_VAR_DECL_RE: re.Pattern[str] = re.compile(r"(--[a-zA-Z0-9_-]+)\s*:\s*([^;]+);")
_CSS_VAR_REF_RE: re.Pattern[str] = re.compile(r"^var\(\s*(--[a-zA-Z0-9_-]+)\s*(?:,[^)]+)?\)$")
_HEX_COLOR_RE: re.Pattern[str] = re.compile(r"^#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
_RGB_COLOR_RE: re.Pattern[str] = re.compile(
    r"^rgb\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*\)$",
    re.IGNORECASE,
)
_INLINE_HEX_OR_RGB_RE: re.Pattern[str] = re.compile(
    r"(#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b|rgb\(\s*\d{1,3}\s*,\s*\d{1,3}\s*,\s*\d{1,3}\s*\)|var\(\s*--[a-zA-Z0-9_-]+\s*\))",
    re.IGNORECASE,
)
_OUTLINE_NONE_RE: re.Pattern[str] = re.compile(r"outline\s*:\s*(?:none|0)\b", re.IGNORECASE)
_FOCUS_ALTERNATIVE_RE: re.Pattern[str] = re.compile(
    r"(?::focus-visible|:focus\s*\{[^}]*(?:box-shadow|border-color|outline\s*:\s*[1-9]))",
    re.DOTALL | re.IGNORECASE,
)
_IMPORTANT_RE: re.Pattern[str] = re.compile(r"!important\b", re.IGNORECASE)
_DATA_DENSITY_RE: re.Pattern[str] = re.compile(r"data-density", re.IGNORECASE)
_HTML_COMMENT_RE: re.Pattern[str] = re.compile(r"<!--.*?-->", re.DOTALL)
_JS_BLOCK_COMMENT_RE: re.Pattern[str] = re.compile(r"/\*.*?\*/", re.DOTALL)
_JS_LINE_COMMENT_RE: re.Pattern[str] = re.compile(r"(?<!:)//[^\n]*")

# Padrões determinísticos de Spec Slop que NÃO podem vazar para o texto visível da UI do produto.
_VISIBLE_SPEC_SLOP_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("código interno Reforge", re.compile(r"\b(?:BR|SH|SCR|DIV|WS)-\d{3,}\b")),
    ("jargão KLM", re.compile(r"\bKLM\s*:", re.IGNORECASE)),
    ("jargão Roving Tabindex", re.compile(r"\bRoving\s+Tabindex\b", re.IGNORECASE)),
    ("jargão state_guard", re.compile(r"\bstate_guard\b")),
    ("jargão beforeunload", re.compile(r"\bbeforeunload\b")),
    ("código de erro interno", re.compile(r"\bERR_[A-Z0-9_]+\b")),
    (
        "identificador técnico de coluna/variável",
        re.compile(
            r"\b(?:net_total|cost_total|gross_total|discount_pct|net_margin_pct|financial_override_reason)\b"
        ),
    ),
    (
        "identificador snake_case entre parênteses",
        re.compile(r"\([a-z][a-z0-9]*(?:_[a-z0-9]+)+\)"),
    ),
)

# Detectores de sequestro não solicitado de atalhos nativos do navegador (Ctrl+F, F5, Ctrl+R).
_HIJACK_CTRL_F_RE: re.Pattern[str] = re.compile(
    r"(?:ctrlKey|metaKey)[\s\S]{0,180}?(?:['\"]f['\"]|['\"]KeyF['\"])[\s\S]{0,180}?preventDefault\s*\("
    r"|(?:['\"]f['\"]|['\"]KeyF['\"])[\s\S]{0,180}?(?:ctrlKey|metaKey)[\s\S]{0,180}?preventDefault\s*\(",
    re.IGNORECASE,
)
_HIJACK_CTRL_R_RE: re.Pattern[str] = re.compile(
    r"(?:ctrlKey|metaKey)[\s\S]{0,180}?(?:['\"]r['\"]|['\"]KeyR['\"])[\s\S]{0,180}?preventDefault\s*\("
    r"|(?:['\"]r['\"]|['\"]KeyR['\"])[\s\S]{0,180}?(?:ctrlKey|metaKey)[\s\S]{0,180}?preventDefault\s*\(",
    re.IGNORECASE,
)
_HIJACK_F5_RE: re.Pattern[str] = re.compile(
    r"(?:key|code)\s*===?\s*['\"]F5['\"][\s\S]{0,180}?preventDefault\s*\("
    r"|['\"]f5['\"][\s\S]{0,120}?preventDefault\s*\(",
    re.IGNORECASE,
)


def _strip_comments(text: str, *, is_js: bool = False) -> str:
    """Remove comentários HTML ou JS para impedir que comentários mascarem ou distorçam checagens."""
    cleaned = _HTML_COMMENT_RE.sub("", text)
    if is_js:
        cleaned = _JS_BLOCK_COMMENT_RE.sub("", cleaned)
        cleaned = _JS_LINE_COMMENT_RE.sub("", cleaned)
    return cleaned


def _normalize_route_value(raw_route: str) -> str:
    """Normaliza rotas para comparação consistente (sem '#' inicial, sempre com '/')."""
    cleaned = raw_route.strip().lstrip("#").strip()
    if not cleaned:
        return ""
    return cleaned if cleaned.startswith("/") else f"/{cleaned}"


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


@dataclass(frozen=True)
class _UxContext:
    """Contexto consolidado extraído de reimagine/ux-consolidation-map.yaml."""

    surface_mode: str
    ux_profile: str
    explicit_dual_density: bool
    shadow_ids: list[str]
    opt_in_shortcut_keys: set[str]
    conflicting_keys: list[str]
    dirty_keys: list[str]
    design_system_ref: str | None
    declared_view_routes: list[str]


class _PrototypeHtmlExtractor(HTMLParser):
    """Parser HTML stdlib que extrai recursos, CSS/JS locais, rastreabilidade e texto visível."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.external_resources: list[str] = []
        self.local_stylesheets: list[str] = []
        self.local_scripts: list[str] = []
        self.style_blocks: list[str] = []
        self.script_blocks: list[str] = []
        self.inline_styles: list[tuple[str, str]] = []
        self.density_attr_values: set[str] = set()
        self.shadow_attr_ids: set[str] = set()
        self.rule_attr_ids: set[str] = set()
        self.visible_text_chunks: list[str] = []
        self.inspector_text_chunks: list[str] = []
        self.visible_kbd_count: int = 0
        self.has_h1: bool = False
        self.landmarks_found: set[str] = set()
        self.nav_routes: set[str] = set()
        self._in_style: bool = False
        self._in_script: bool = False
        self._buf: list[str] = []
        self._inspector_depth: int = 0

    def _collect_id_tokens(self, raw_value: str, target: set[str]) -> None:
        for token in re.split(r"[\s,;]+", raw_value.strip()):
            if token:
                target.add(token)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._process_open_tag(tag, attrs, self_closing=tag.lower() in _VOID_HTML_TAGS)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._process_open_tag(tag, attrs, self_closing=True)

    def _process_open_tag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
        *,
        self_closing: bool,
    ) -> None:
        tag_lower = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        attr_names = {k.lower() for k, _ in attrs}

        is_inspector_root = "data-reforge-inspector" in attr_names
        if self._inspector_depth > 0:
            if not self_closing:
                self._inspector_depth += 1
        elif is_inspector_root and not self_closing:
            self._inspector_depth = 1

        in_inspector = self._inspector_depth > 0 or is_inspector_root

        if tag_lower in _EXTERNAL_URL_TAGS:
            for attr_name in _EXTERNAL_URL_ATTRS:
                val = attr_map.get(attr_name, "").strip()
                if val and _EXTERNAL_SCHEME_RE.match(val):
                    self.external_resources.append(f'<{tag_lower} {attr_name}="{val}">')

        # Coleta stylesheets e scripts locais para auditoria multi-arquivo segura.
        if tag_lower == "link":
            rel = attr_map.get("rel", "").lower()
            href = attr_map.get("href", "").strip()
            if "stylesheet" in rel and href and not _EXTERNAL_SCHEME_RE.match(href):
                self.local_stylesheets.append(href)
        elif tag_lower == "script":
            src = attr_map.get("src", "").strip()
            if src and not _EXTERNAL_SCHEME_RE.match(src):
                self.local_scripts.append(src)

        if "style" in attr_map and attr_map["style"].strip():
            style_val = attr_map["style"]
            self.inline_styles.append((tag_lower, style_val))
            if _CSS_EXTERNAL_URL_RE.search(style_val):
                self.external_resources.append(f'<{tag_lower} style="...">')

        if "data-density" in attr_map and attr_map["data-density"].strip():
            self.density_attr_values.add(attr_map["data-density"].strip().lower())

        if "data-reforge-shadow" in attr_map and attr_map["data-reforge-shadow"].strip():
            self._collect_id_tokens(attr_map["data-reforge-shadow"], self.shadow_attr_ids)
        if "data-reforge-rule" in attr_map and attr_map["data-reforge-rule"].strip():
            self._collect_id_tokens(attr_map["data-reforge-rule"], self.rule_attr_ids)

        # Rotas de navegação multi-view (href="#/...", data-nav-link, data-view-route).
        for route_attr in ("data-nav-link", "data-view-route"):
            if route_attr in attr_map and attr_map[route_attr].strip():
                norm = _normalize_route_value(attr_map[route_attr])
                if norm:
                    self.nav_routes.add(norm)
        if tag_lower == "a":
            href = attr_map.get("href", "").strip()
            if href.startswith(("#/", "/")):
                norm = _normalize_route_value(href)
                if norm:
                    self.nav_routes.add(norm)

        if not in_inspector:
            if tag_lower == "kbd":
                self.visible_kbd_count += 1
            if tag_lower == "h1":
                self.has_h1 = True
            if tag_lower in {"main", "nav", "header"}:
                self.landmarks_found.add(tag_lower)
            role = attr_map.get("role", "").strip().lower()
            if role in {"main", "navigation", "banner"}:
                self.landmarks_found.add(f"role={role}")

        if tag_lower == "style" and not self_closing:
            self._in_style = True
            self._buf = []
        elif tag_lower == "script" and not self_closing:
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

        if self._inspector_depth > 0 and tag_lower not in _VOID_HTML_TAGS:
            self._inspector_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._in_style or self._in_script:
            self._buf.append(data)
            return
        if self._inspector_depth > 0:
            self.inspector_text_chunks.append(data)
        else:
            self.visible_text_chunks.append(data)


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
    clean_css = _CSS_COMMENT_RE.sub("", css_text)
    tokens: dict[str, str] = {}
    for block in _ROOT_BLOCK_RE.findall(clean_css):
        for name, value in _CSS_VAR_DECL_RE.findall(block):
            tokens[name.strip().lower()] = value.strip()
    return tokens


def _resolve_color_value(raw_value: str, root_tokens: dict[str, str]) -> tuple[tuple[int, int, int] | None, str]:
    """Resolve valor CSS de cor (hex, rgb ou var(--token)) em tupla RGB."""
    cleaned = raw_value.replace("!important", "").strip()
    lower = cleaned.lower()
    if any(skip in lower for skip in ("transparent", "gradient(", "rgba(", "hsla(", "inherit", "currentcolor")):
        return None, cleaned

    var_match = _CSS_VAR_REF_RE.match(cleaned)
    if var_match:
        token_name = var_match.group(1).lower()
        resolved_token = root_tokens.get(token_name)
        if resolved_token:
            return parse_css_color(resolved_token), f"{cleaned} ({resolved_token})"
        return None, cleaned

    direct = parse_css_color(cleaned)
    if direct is not None:
        return direct, cleaned

    # Para shorthand `background: #fff url(...) no-repeat`, extrai o primeiro token de cor válido.
    for match in _INLINE_HEX_OR_RGB_RE.finditer(cleaned):
        candidate = match.group(1)
        rgb, label = _resolve_color_value(candidate, root_tokens)
        if rgb is not None:
            return rgb, label
    return None, cleaned


def _iter_css_rule_blocks(css_text: str) -> list[tuple[str, str]]:
    """Extrai blocos de regras CSS (seletor, declarações), desembrulhando @media/@supports."""
    clean_css = _CSS_COMMENT_RE.sub("", css_text)
    blocks: list[tuple[str, str]] = []
    idx = 0
    length = len(clean_css)

    while idx < length:
        brace_open = clean_css.find("{", idx)
        if brace_open == -1:
            break
        selector = clean_css[idx:brace_open].strip()
        depth = 1
        cursor = brace_open + 1
        while cursor < length and depth > 0:
            ch = clean_css[cursor]
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
            cursor += 1
        body = clean_css[brace_open + 1 : cursor - 1].strip()
        idx = cursor

        if not selector:
            continue
        lower_sel = selector.lower()
        if lower_sel.startswith(("@keyframes", "@font-face")):
            continue
        if lower_sel.startswith("@"):
            blocks.extend(_iter_css_rule_blocks(body))
            continue
        if ":root" in lower_sel:
            continue
        blocks.append((selector, body))

    return blocks


def _check_declarations_contrast(
    selector: str,
    declarations_text: str,
    root_tokens: dict[str, str],
) -> tuple[str, float, str, str] | None:
    """Verifica contraste quando `color` e `background`/`background-color` coexistem no mesmo bloco."""
    fg_raw: str | None = None
    bg_raw: str | None = None
    for part in declarations_text.split(";"):
        if ":" not in part:
            continue
        prop, val = part.split(":", 1)
        prop_norm = prop.strip().lower()
        val_norm = val.strip()
        if prop_norm == "color":
            fg_raw = val_norm
        elif prop_norm in {"background-color", "background"}:
            bg_raw = val_norm

    if fg_raw is None or bg_raw is None:
        return None

    fg_rgb, fg_label = _resolve_color_value(fg_raw, root_tokens)
    bg_rgb, bg_label = _resolve_color_value(bg_raw, root_tokens)
    if fg_rgb is None or bg_rgb is None:
        return None

    ratio = round(compute_wcag_contrast_ratio(fg_rgb, bg_rgb), 2)
    return selector, ratio, fg_label, bg_label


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


def _resolve_ux_context(ux_data: dict[str, Any] | None) -> _UxContext:
    """Extrai perfil UX, surface_mode, shadow_it, atalhos opt-in, views e design_system_ref."""
    if not ux_data:
        return _UxContext(
            surface_mode=DEFAULT_SURFACE_MODE,
            ux_profile=DEFAULT_UX_PROFILE,
            explicit_dual_density=False,
            shadow_ids=[],
            opt_in_shortcut_keys=set(),
            conflicting_keys=[],
            dirty_keys=[],
            design_system_ref=None,
            declared_view_routes=[],
        )

    workspaces = [w for w in (ux_data.get("workspaces") or []) if isinstance(w, dict)]
    root_profile = str(ux_data.get("ux_profile") or "").strip().lower()
    if root_profile not in VALID_UX_PROFILES:
        root_profile = ""

    if not workspaces:
        return _UxContext(
            surface_mode=DEFAULT_SURFACE_MODE,
            ux_profile=root_profile or DEFAULT_UX_PROFILE,
            explicit_dual_density=False,
            shadow_ids=[],
            opt_in_shortcut_keys=set(),
            conflicting_keys=[],
            dirty_keys=[],
            design_system_ref=None,
            declared_view_routes=[],
        )

    modes: list[str] = []
    profiles: list[str] = []
    density_modes_found: set[str] = set()
    shadow_ids: list[str] = []
    opt_in_shortcut_keys: set[str] = set()
    conflicting_keys: list[str] = []
    dirty_keys: list[str] = []
    design_system_ref: str | None = None
    declared_view_routes: list[str] = []

    for ws in workspaces:
        raw_profile = str(ws.get("ux_profile") or root_profile or DEFAULT_UX_PROFILE).strip().lower()
        profiles.append(raw_profile if raw_profile in VALID_UX_PROFILES else DEFAULT_UX_PROFILE)

        raw_mode = str(ws.get("surface_mode") or "").strip().lower()
        if raw_mode in VALID_SURFACE_MODES:
            modes.append(raw_mode)

        for mode in ws.get("density_modes") or []:
            mode_str = str(mode).strip().lower()
            if mode_str in {"compact", "comfortable"}:
                density_modes_found.add(mode_str)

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
            if norm_key:
                opt_in_shortcut_keys.add(norm_key)
            if norm_key in CONFLICTING_BROWSER_KEYS and raw_key not in conflicting_keys:
                conflicting_keys.append(raw_key)
            if norm_key in DIRTY_GUARD_KEYS and raw_key not in dirty_keys:
                dirty_keys.append(raw_key)

        for view in ws.get("views") or []:
            if not isinstance(view, dict):
                continue
            route = _normalize_route_value(str(view.get("route") or ""))
            if route and route not in declared_view_routes:
                declared_view_routes.append(route)

    ux_profile = "dense-operations" if "dense-operations" in profiles else profiles[0]
    if modes:
        surface_mode = "operate" if "operate" in modes else modes[0]
    else:
        surface_mode = "operate" if ux_profile == "dense-operations" else "read"

    explicit_dual_density = (
        ux_profile == "dense-operations" and {"compact", "comfortable"} <= density_modes_found
    )

    return _UxContext(
        surface_mode=surface_mode,
        ux_profile=ux_profile,
        explicit_dual_density=explicit_dual_density,
        shadow_ids=shadow_ids,
        opt_in_shortcut_keys=opt_in_shortcut_keys,
        conflicting_keys=conflicting_keys,
        dirty_keys=dirty_keys,
        design_system_ref=design_system_ref,
        declared_view_routes=declared_view_routes,
    )


def _load_local_assets(
    prototype_dir: Path,
    relative_refs: list[str],
) -> tuple[list[str], list[str], list[str]]:
    """Carrega ativos locais (CSS/JS) confinados a prototype_dir, bloqueando path traversal."""
    resolved_root = prototype_dir.resolve()
    contents: list[str] = []
    loaded_files: list[str] = []
    unsafe_refs: list[str] = []

    for raw_ref in relative_refs:
        cleaned = raw_ref.split("?", 1)[0].split("#", 1)[0].strip()
        if not cleaned or cleaned.startswith(("data:", "javascript:", "mailto:")):
            continue
        candidate = (resolved_root / cleaned).resolve()
        if not candidate.is_relative_to(resolved_root):
            unsafe_refs.append(raw_ref)
            continue
        if candidate.is_file():
            try:
                contents.append(candidate.read_text(encoding="utf-8"))
                loaded_files.append(str(candidate.relative_to(resolved_root).as_posix()))
            except OSError:
                continue

    return contents, loaded_files, unsafe_refs


def _detect_unrequested_browser_hijacks(
    js_text: str,
    opt_in_shortcut_keys: set[str],
) -> list[str]:
    """Identifica interceptações com preventDefault() em Ctrl+F, F5 ou Ctrl+R sem opt-in."""
    hijacks: list[str] = []
    if _HIJACK_CTRL_F_RE.search(js_text) and not (opt_in_shortcut_keys & {"ctrl+f", "cmd+f"}):
        hijacks.append("Ctrl+F")
    if _HIJACK_F5_RE.search(js_text) and "f5" not in opt_in_shortcut_keys:
        hijacks.append("F5")
    if _HIJACK_CTRL_R_RE.search(js_text) and not (opt_in_shortcut_keys & {"ctrl+r", "cmd+r"}):
        hijacks.append("Ctrl+R")
    return hijacks


def _detect_visible_spec_slop(visible_text: str) -> list[str]:
    """Detecta vazamentos de Spec Slop (IDs internos, jargão KLM ou snake_case) no texto visível."""
    hits: list[str] = []
    seen: set[str] = set()
    for label, pattern in _VISIBLE_SPEC_SLOP_PATTERNS:
        for match in pattern.finditer(visible_text):
            snippet = match.group(0).strip()
            key = f"{label}:{snippet}"
            if key not in seen:
                seen.add(key)
                hits.append(f"{snippet} ({label})")
    return hits


def check_prototype(
    reforge_or_html: Path,
    *,
    strict: bool = False,
    with_impeccable: bool = False,
    allow_npx: bool = False,
) -> PrototypeCheckReport:
    """Executa auditoria determinística v2 sobre .reforge/prototype/ (multi-arquivo)."""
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
    ctx = _resolve_ux_context(ux_data)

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
            surface_mode=ctx.surface_mode,
            errors=errors,
            warnings=warnings,
            metrics={"exists": False, "ux_profile": ctx.ux_profile},
        )

    html_text = prototype_path.read_text(encoding="utf-8")
    extractor = _PrototypeHtmlExtractor()
    extractor.feed(html_text)
    extractor.close()

    prototype_dir = prototype_path.parent
    local_css_contents, loaded_css_files, unsafe_css_refs = _load_local_assets(
        prototype_dir, extractor.local_stylesheets
    )
    local_js_contents, loaded_js_files, unsafe_js_refs = _load_local_assets(
        prototype_dir, extractor.local_scripts
    )

    unsafe_local_refs = [*unsafe_css_refs, *unsafe_js_refs]
    if unsafe_local_refs:
        errors.append(
            PrototypeIssue(
                code="PROTO_UNSAFE_LOCAL_ASSET",
                severity="error",
                check="self_contained",
                message=(
                    "Referência local escapa do diretório do protótipo (path traversal bloqueado): "
                    + ", ".join(unsafe_local_refs)
                ),
                detail="; ".join(unsafe_local_refs),
            )
        )

    css_text = "\n".join([*extractor.style_blocks, *local_css_contents])
    js_text = _strip_comments("\n".join([*extractor.script_blocks, *local_js_contents]), is_js=True)
    effective_html_without_comments = _strip_comments(html_text, is_js=False)
    for raw_script in extractor.script_blocks:
        effective_html_without_comments = effective_html_without_comments.replace(
            raw_script, _strip_comments(raw_script, is_js=True)
        )

    # 1. Autocontenção offline (zero CDN / URLs externas em tags, CSS inline e folhas locais).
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

    # 2. Densidade opcional: só verifica compact/comfortable quando ux_profile == 'dense-operations'
    #    E density_modes declarar ambos explicitamente no ux-consolidation-map.yaml.
    lower_combined = (effective_html_without_comments + "\n" + css_text + "\n" + js_text).lower()
    has_density_attr = bool(_DATA_DENSITY_RE.search(lower_combined))
    has_compact = ("compact" in extractor.density_attr_values) or (
        'data-density="compact"' in lower_combined
        or "data-density='compact'" in lower_combined
        or ('"compact"' in lower_combined and has_density_attr)
        or ("'compact'" in lower_combined and has_density_attr)
    )
    has_comfortable = ("comfortable" in extractor.density_attr_values) or (
        'data-density="comfortable"' in lower_combined
        or "data-density='comfortable'" in lower_combined
        or ('"comfortable"' in lower_combined and has_density_attr)
        or ("'comfortable'" in lower_combined and has_density_attr)
    )

    if ctx.explicit_dual_density:
        if not has_compact:
            errors.append(
                PrototypeIssue(
                    code="PROTO_MISSING_DENSITY_COMPACT",
                    severity="error",
                    check="dense_operations",
                    message=(
                        "Perfil 'dense-operations' com density_modes ['compact', 'comfortable'] "
                        "deve suportar densidade 'compact' (ex.: data-density=\"compact\")."
                    ),
                )
            )
        if not has_comfortable:
            warnings.append(
                PrototypeIssue(
                    code="PROTO_MISSING_DENSITY_COMFORTABLE",
                    severity="warning",
                    check="dense_operations",
                    message=(
                        "Modo de densidade alternativo 'comfortable' declarado em density_modes "
                        "não foi encontrado no protótipo."
                    ),
                )
            )

    # 3. Atalhos de teclado 100% opt-in e prevenção contra sequestro não solicitado do navegador.
    has_prevent_default = "preventdefault" in js_text.lower()
    has_beforeunload = "beforeunload" in js_text.lower()

    if ctx.conflicting_keys and not has_prevent_default:
        errors.append(
            PrototypeIssue(
                code="PROTO_UNMITIGATED_SHORTCUT",
                severity="error",
                check="browser_conflict",
                message=(
                    f"Atalhos opt-in conflitantes declarados no mapa UX ({', '.join(ctx.conflicting_keys)}), "
                    "mas o JavaScript do protótipo não implementa event.preventDefault()."
                ),
            )
        )

    if ctx.dirty_keys and not has_beforeunload:
        warnings.append(
            PrototypeIssue(
                code="PROTO_MISSING_DIRTY_GUARD",
                severity="warning",
                check="browser_conflict",
                message=(
                    f"Atalho opt-in de reload/dirty state declarado ({', '.join(ctx.dirty_keys)}), "
                    "mas listener 'beforeunload' não encontrado no protótipo."
                ),
            )
        )

    unrequested_hijacks = _detect_unrequested_browser_hijacks(js_text, ctx.opt_in_shortcut_keys)
    if unrequested_hijacks:
        warnings.append(
            PrototypeIssue(
                code="PROTO_UNREQUESTED_BROWSER_HIJACK",
                severity="warning",
                check="browser_conflict",
                message=(
                    "JavaScript intercepta atalho(s) nativo(s) do navegador com preventDefault() "
                    f"sem opt-in declarado em keyboard_shortcuts: {', '.join(unrequested_hijacks)}."
                ),
                detail=", ".join(unrequested_hijacks),
            )
        )

    # 4. Cobertura invisível de Shadow IT (SH-* via data-reforge-shadow / referência estruturada).
    inspector_text = " ".join(extractor.inspector_text_chunks)
    structured_trace_corpus = f"{inspector_text}\n{js_text}"
    missing_shadow_ids: list[str] = []
    for sh_id in ctx.shadow_ids:
        covered = (
            sh_id in extractor.shadow_attr_ids
            or sh_id in extractor.rule_attr_ids
            or sh_id in structured_trace_corpus
        )
        if not covered:
            missing_shadow_ids.append(sh_id)

    if missing_shadow_ids:
        errors.append(
            PrototypeIssue(
                code="PROTO_MISSING_SHADOW_IT",
                severity="error",
                check="shadow_it",
                message=(
                    "Item(ns) de Shadow IT declarados em absorbs_shadow_it ausentes da rastreabilidade "
                    "estruturada (use data-reforge-shadow=\"SH-XXX\"): "
                    + ", ".join(missing_shadow_ids)
                ),
                detail=", ".join(missing_shadow_ids),
            )
        )

    # 5. Bloqueio determinístico de Spec Slop visível na UI do produto (exclui [data-reforge-inspector]).
    visible_product_text = " ".join(extractor.visible_text_chunks)
    spec_slop_hits = _detect_visible_spec_slop(visible_product_text)
    if spec_slop_hits:
        errors.append(
            PrototypeIssue(
                code="PROTO_VISIBLE_SPEC_SLOP",
                severity="error",
                check="anti_spec_slop",
                message=(
                    "Spec Slop detectado no texto visível da UI do produto "
                    "(mova IDs internos para data-reforge-rule/data-reforge-shadow ou "
                    f"[data-reforge-inspector]): {', '.join(spec_slop_hits[:5])}."
                ),
                detail="; ".join(spec_slop_hits),
            )
        )

    # Detector de poluição de <kbd> na UI principal quando não há atalhos opt-in declarados.
    if extractor.visible_kbd_count > 2 and not ctx.opt_in_shortcut_keys:
        warnings.append(
            PrototypeIssue(
                code="PROTO_EXCESSIVE_KBD_CLUTTER",
                severity="warning",
                check="anti_spec_slop",
                message=(
                    f"Encontradas {extractor.visible_kbd_count} tags <kbd> visíveis na UI principal "
                    "sem atalhos opt-in declarados em keyboard_shortcuts."
                ),
            )
        )

    # 6. Contraste determinístico WCAG 2.1 AA nos tokens :root e em regras CSS explícitas fora de :root.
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

    for selector, body in _iter_css_rule_blocks(css_text):
        rule_result = _check_declarations_contrast(selector, body, root_tokens)
        if rule_result is None:
            continue
        sel_label, ratio, fg_label, bg_label = rule_result
        contrast_checked[f"rule:{sel_label}"] = ratio
        if ratio < WCAG_AA_MIN_CONTRAST:
            errors.append(
                PrototypeIssue(
                    code="PROTO_CONTRAST_FAILURE",
                    severity="error",
                    check="accessibility_wcag",
                    message=(
                        f"Contraste WCAG 2.1 AA insuficiente na regra CSS '{sel_label}': "
                        f"{ratio:.2f}:1 (mínimo exigido: {WCAG_AA_MIN_CONTRAST:.1f}:1; "
                        f"valores {fg_label} sobre {bg_label})."
                    ),
                )
            )

    for tag_name, inline_style in extractor.inline_styles:
        inline_result = _check_declarations_contrast(f"<{tag_name} style>", inline_style, root_tokens)
        if inline_result is None:
            continue
        sel_label, ratio, fg_label, bg_label = inline_result
        contrast_checked[f"inline:{sel_label}"] = ratio
        if ratio < WCAG_AA_MIN_CONTRAST:
            errors.append(
                PrototypeIssue(
                    code="PROTO_CONTRAST_FAILURE",
                    severity="error",
                    check="accessibility_wcag",
                    message=(
                        f"Contraste WCAG 2.1 AA insuficiente em estilo inline {sel_label}: "
                        f"{ratio:.2f}:1 (mínimo exigido: {WCAG_AA_MIN_CONTRAST:.1f}:1; "
                        f"valores {fg_label} sobre {bg_label})."
                    ),
                )
            )

    # 7. Higiene visual, estrutura acessível e navegação multi-view.
    if not root_tokens:
        warnings.append(
            PrototypeIssue(
                code="PROTO_MISSING_DESIGN_TOKENS",
                severity="warning",
                check="craft_hygiene",
                message="Nenhum bloco :root com tokens CSS (--*) encontrado no protótipo.",
            )
        )

    if not extractor.has_h1:
        warnings.append(
            PrototypeIssue(
                code="PROTO_MISSING_H1",
                severity="warning",
                check="accessibility_wcag",
                message="Nenhum título principal <h1> encontrado na interface do protótipo.",
            )
        )

    if not extractor.landmarks_found:
        warnings.append(
            PrototypeIssue(
                code="PROTO_MISSING_LANDMARKS",
                severity="warning",
                check="accessibility_wcag",
                message=(
                    "Nenhum landmark semântico (<main>, <nav> ou <header>) encontrado "
                    "na interface do protótipo."
                ),
            )
        )

    missing_view_routes: list[str] = []
    if len(ctx.declared_view_routes) >= 2:
        for route in ctx.declared_view_routes:
            if (
                route not in extractor.nav_routes
                and f"#{route}" not in effective_html_without_comments
                and f'"{route}"' not in js_text
                and f"'{route}'" not in js_text
            ):
                missing_view_routes.append(route)
        if missing_view_routes:
            warnings.append(
                PrototypeIssue(
                    code="PROTO_MISSING_VIEW_NAVIGATION",
                    severity="warning",
                    check="multi_view_navigation",
                    message=(
                        "Rotas declaradas em views[] ausentes da navegação do protótipo: "
                        + ", ".join(missing_view_routes)
                    ),
                    detail=", ".join(missing_view_routes),
                )
            )

    if (ctx.ux_profile == "dense-operations" or ctx.surface_mode == "operate") and (
        "tabular-nums" not in css_text.lower()
    ):
        warnings.append(
            PrototypeIssue(
                code="PROTO_MISSING_TABULAR_NUMS",
                severity="warning",
                check="craft_hygiene",
                message=(
                    "Propriedade 'tabular-nums' ausente no CSS; recomendada para alinhamento "
                    "vertical de valores numéricos e monetários."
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
        expected_design_rel = ctx.design_system_ref or "reimagine/DESIGN.md"
        resolved_reforge_root = reforge_dir.resolve()
        unsafe_design_ref = False
        design_doc_path: Path | None = None
        if (
            "\x00" in expected_design_rel
            or "\\" in expected_design_rel
            or Path(expected_design_rel).is_absolute()
        ):
            unsafe_design_ref = True
        else:
            try:
                candidate_design = (resolved_reforge_root / expected_design_rel).resolve()
            except OSError:
                unsafe_design_ref = True
            else:
                if not candidate_design.is_relative_to(resolved_reforge_root):
                    unsafe_design_ref = True
                else:
                    design_doc_path = candidate_design

        if unsafe_design_ref:
            errors.append(
                PrototypeIssue(
                    code="PROTO_UNSAFE_LOCAL_ASSET",
                    severity="error",
                    check="design_system",
                    message=(
                        f"Referência de design_system_ref escapa do diretório Reforge "
                        f"(path traversal bloqueado): '{expected_design_rel}'."
                    ),
                    detail=expected_design_rel,
                )
            )
        else:
            design_doc_exists = design_doc_path is not None and design_doc_path.is_file()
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

    # 8. Integração opcional read-only com pbakaus/impeccable (quando solicitada).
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
        "ux_profile": ctx.ux_profile,
        "loaded_local_css": loaded_css_files,
        "loaded_local_js": loaded_js_files,
        "external_resources_count": len(external_hits),
        "root_tokens_count": len(root_tokens),
        "contrast_pairs_checked": contrast_checked,
        "has_compact": has_compact,
        "has_comfortable": has_comfortable,
        "has_h1": extractor.has_h1,
        "landmarks_found": sorted(extractor.landmarks_found),
        "visible_kbd_count": extractor.visible_kbd_count,
        "visible_spec_slop_hits": spec_slop_hits,
        "unrequested_browser_hijacks": unrequested_hijacks,
        "has_prevent_default": has_prevent_default,
        "has_beforeunload": has_beforeunload,
        "shadow_it_expected": ctx.shadow_ids,
        "shadow_it_missing": missing_shadow_ids,
        "declared_view_routes": ctx.declared_view_routes,
        "missing_view_routes": missing_view_routes,
        "important_count": important_count,
        "design_system_doc_present": design_doc_exists,
    }

    return PrototypeCheckReport(
        passed=len(errors) == 0,
        prototype_path=str(prototype_path),
        surface_mode=ctx.surface_mode,
        errors=errors,
        warnings=warnings,
        metrics=metrics,
        impeccable=impeccable_payload,
    )


def _build_parser() -> argparse.ArgumentParser:
    """Constrói o parser CLI standalone para execução direta do script."""
    parser = argparse.ArgumentParser(
        prog="prototype_check.py",
        description="Audita deterministicamente .reforge/prototype/index.html e ativos locais.",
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
            f"(ux_profile={report.metrics.get('ux_profile', DEFAULT_UX_PROFILE)}, "
            f"errors={len(report.errors)}, warnings={len(report.warnings)})"
        )
        for err in report.errors:
            print(f"  ERROR [{err.code}] ({err.source}): {err.message}")
        for warn in report.warnings:
            print(f"  WARN  [{warn.code}] ({warn.source}): {warn.message}")

    return 0 if report.passed else 2


if __name__ == "__main__":
    raise SystemExit(main())
