"""Gerador determinístico (scaffolder) do protótipo multi-view sobre o UI Foundation Kit."""

from __future__ import annotations

import json
import re
import unicodedata
from html import escape
from pathlib import Path
from typing import Any

import yaml

from codesteer_reforge.ui_kit.icons import render_icon

UI_KIT_DIR: Path = Path(__file__).resolve().parent
VALID_UX_PROFILES: frozenset[str] = frozenset(
    {"modern-saas", "executive-clean", "guided-workflow", "dense-operations"}
)
VALID_NAV_SHELLS: frozenset[str] = frozenset({"sidebar", "topbar", "focused"})
DEFAULT_UX_PROFILE: str = "modern-saas"
DEFAULT_NAV_SHELL: str = "sidebar"

_CONFLICTING_OPT_IN_KEYS: frozenset[str] = frozenset(
    {"f2", "ctrl+f", "cmd+f", "ctrl+k", "cmd+k", "ctrl+enter", "cmd+enter"}
)
_DIRTY_OPT_IN_KEYS: frozenset[str] = frozenset({"f5", "ctrl+r", "cmd+r"})
_INTERNAL_ID_PREFIX_RE: re.Pattern[str] = re.compile(
    r"\b(?:BR|SH|SCR|DIV|WS)-\d{3,}\b\s*[-—:]*\s*",
    re.IGNORECASE,
)
_NON_SLUG_RE: re.Pattern[str] = re.compile(r"[^a-z0-9]+")

_KIT_STATIC_FILES: tuple[str, ...] = ("tokens.css", "components.css", "app_shell.js")
_NAV_ICON_CYCLE: tuple[str, ...] = (
    "home",
    "inbox",
    "layers",
    "file-text",
    "bar-chart",
    "users",
    "shield",
    "sliders",
)


def _resolve_reforge_root(reforge_dir: Path) -> Path:
    """Resolve o diretório .reforge/ alvo sem modificar o repositório legado."""
    resolved = reforge_dir.expanduser().resolve()
    if (resolved / "reimagine" / "ux-consolidation-map.yaml").is_file():
        return resolved
    nested = resolved / ".reforge"
    if (nested / "reimagine" / "ux-consolidation-map.yaml").is_file():
        return nested
    if nested.is_dir():
        return nested
    return resolved


def _sanitize_human_label(raw_text: str, fallback: str) -> str:
    """Remove códigos internos (WS-001, BR-001, SH-001, etc.) de textos visíveis ao usuário."""
    cleaned = _INTERNAL_ID_PREFIX_RE.sub("", raw_text).strip(" -—:|")
    return cleaned if cleaned else fallback


def _slugify(value: str, fallback: str = "visao-geral") -> str:
    """Converte texto livre em segmento de rota URL limpo e previsível."""
    normalized = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    slug = _NON_SLUG_RE.sub("-", normalized.lower()).strip("-")
    return slug if slug else fallback


def _normalize_route(raw_route: str) -> str:
    """Normaliza rotas para iniciar sempre com '/'."""
    cleaned = raw_route.strip().lstrip("#").strip()
    if not cleaned:
        return "/visao-geral"
    return cleaned if cleaned.startswith("/") else f"/{cleaned}"


def _load_yaml_dict(path: Path) -> dict[str, Any] | None:
    """Carrega um arquivo YAML como dicionário usando yaml.safe_load."""
    if not path.is_file():
        return None
    parsed = yaml.safe_load(path.read_text(encoding="utf-8"))
    return parsed if isinstance(parsed, dict) else None


def _collect_ledger_rules(reforge_root: Path) -> dict[str, str]:
    """Lê discovery/rule-ledger.yaml (quando presente) para enriquecer metadados no inspetor."""
    ledger = _load_yaml_dict(reforge_root / "discovery" / "rule-ledger.yaml")
    if not ledger:
        return {}
    rules_map: dict[str, str] = {}
    for entry in ledger.get("rules") or []:
        if not isinstance(entry, dict):
            continue
        rule_id = str(entry.get("id") or "").strip()
        summary = str(entry.get("title") or entry.get("description") or "").strip()
        if rule_id:
            rules_map[rule_id] = summary
    return rules_map


def _extract_routes(workspaces: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Extrai as rotas navegáveis multi-view a partir dos workspaces e suas views declaradas."""
    routes: list[dict[str, Any]] = []
    seen_routes: set[str] = set()

    for ws_idx, ws in enumerate(workspaces):
        ws_id = str(ws.get("id") or f"WS-{ws_idx + 1:03d}").strip()
        ws_name = _sanitize_human_label(str(ws.get("name") or ""), f"Workspace {ws_idx + 1}")
        ws_object = _sanitize_human_label(str(ws.get("primary_object") or ""), "Operação")
        raw_views = [v for v in (ws.get("views") or []) if isinstance(v, dict)]

        if raw_views:
            for view_idx, view in enumerate(raw_views):
                route = _normalize_route(str(view.get("route") or f"/{_slugify(str(view.get('title') or ws_name))}"))
                if route in seen_routes:
                    route = f"{route}-{view_idx + 1}"
                seen_routes.add(route)
                title = _sanitize_human_label(str(view.get("title") or ""), ws_name)
                purpose = _sanitize_human_label(
                    str(view.get("purpose") or ""),
                    f"Gestão consolidada de {ws_object}.",
                )
                actions = [
                    _sanitize_human_label(str(act), "Executar ação")
                    for act in (view.get("primary_actions") or [])
                    if str(act).strip()
                ]
                routes.append(
                    {
                        "id": str(view.get("id") or f"view-{len(routes) + 1}"),
                        "workspace_id": ws_id,
                        "workspace_name": ws_name,
                        "primary_object": ws_object,
                        "route": route,
                        "title": title,
                        "purpose": purpose,
                        "primary_actions": actions or ["Novo registro", "Exportar resumo"],
                        "icon": _NAV_ICON_CYCLE[len(routes) % len(_NAV_ICON_CYCLE)],
                    }
                )
        else:
            raw_ws_route = str(ws.get("route") or f"/{_slugify(ws_name)}")
            route = _normalize_route(raw_ws_route)
            if route in seen_routes:
                route = f"{route}-{ws_idx + 1}"
            seen_routes.add(route)
            routes.append(
                {
                    "id": f"view-{len(routes) + 1}",
                    "workspace_id": ws_id,
                    "workspace_name": ws_name,
                    "primary_object": ws_object,
                    "route": route,
                    "title": ws_name,
                    "purpose": f"Fluxo consolidado orientado a {ws_object} com decisão em contexto.",
                    "primary_actions": ["Aprovar selecionado", "Nova solicitação"],
                    "icon": _NAV_ICON_CYCLE[len(routes) % len(_NAV_ICON_CYCLE)],
                }
            )

    return routes


def _build_sample_items(primary_object: str) -> list[dict[str, Any]]:
    """Constrói registros de exemplo realistas e limpos (sem IDs internos ou snake_case)."""
    obj_label = primary_object or "Registro"
    return [
        {
            "id": "item-1",
            "code": "10482",
            "title": f"{obj_label} — Distribuidora Horizonte",
            "subtitle": "Cliente recorrente • Análise prioritária",
            "status": "pendente",
            "statusLabel": "Aguardando revisão",
            "badgeClass": "rf-badge-warn",
            "amount": "R$ 48.920,00",
            "margin": "21,4%",
            "updatedAt": "Hoje, 09:42",
            "summary": "Revisão consolidada em painel único com histórico financeiro e margem calculada automaticamente.",
            "metrics": [
                {"label": "Valor líquido", "value": "R$ 48.920,00"},
                {"label": "Margem estimada", "value": "21,4%"},
                {"label": "Limite disponível", "value": "R$ 65.000,00"},
                {"label": "Títulos em atraso", "value": "Nenhum"},
            ],
        },
        {
            "id": "item-2",
            "code": "10483",
            "title": f"{obj_label} — Comercial Atlântico",
            "subtitle": "Pronto para liberação direta",
            "status": "aprovado",
            "statusLabel": "Apto para liberação",
            "badgeClass": "rf-badge-ok",
            "amount": "R$ 19.350,00",
            "margin": "26,8%",
            "updatedAt": "Hoje, 09:15",
            "summary": "Todos os critérios de crédito e rentabilidade foram atendidos sem pendências.",
            "metrics": [
                {"label": "Valor líquido", "value": "R$ 19.350,00"},
                {"label": "Margem estimada", "value": "26,8%"},
                {"label": "Limite disponível", "value": "R$ 90.000,00"},
                {"label": "Títulos em atraso", "value": "Nenhum"},
            ],
        },
        {
            "id": "item-3",
            "code": "10484",
            "title": f"{obj_label} — Indústria Vale Verde",
            "subtitle": "Requer justificativa financeira",
            "status": "bloqueado",
            "statusLabel": "Pendência financeira",
            "badgeClass": "rf-badge-danger",
            "amount": "R$ 72.400,00",
            "margin": "14,2%",
            "updatedAt": "Ontem, 17:50",
            "summary": "Há pendência financeira identificada; aprovação requer avaliação gerencial com justificativa.",
            "metrics": [
                {"label": "Valor líquido", "value": "R$ 72.400,00"},
                {"label": "Margem estimada", "value": "14,2%"},
                {"label": "Limite disponível", "value": "R$ 40.000,00"},
                {"label": "Títulos em atraso", "value": "1 título (18 dias)"},
            ],
        },
    ]


def _render_prototype_data_js(
    *,
    app_title: str,
    ux_profile: str,
    navigation_shell: str,
    routes: list[dict[str, Any]],
    sample_items: list[dict[str, Any]],
    traceability: list[dict[str, str]],
    opt_in_shortcuts: list[dict[str, str]],
) -> str:
    """Gera o arquivo prototype-data.js enxuto pronto para customização rápida."""
    payload = {
        "appTitle": app_title,
        "uxProfile": ux_profile,
        "navigationShell": navigation_shell,
        "roles": ["Analista", "Gestor"],
        "routes": [
            {
                "id": r["id"],
                "route": r["route"],
                "title": r["title"],
                "purpose": r["purpose"],
            }
            for r in routes
        ],
        "sampleItems": sample_items,
        "traceability": traceability,
        "optInShortcuts": opt_in_shortcuts,
    }
    serialized = json.dumps(payload, ensure_ascii=False, indent=2)

    lines = [
        "/* Dados e rotas do protótipo — edite este arquivo para personalizar cenários do domínio. */",
        f"window.REFORGE_PROTOTYPE_DATA = {serialized};",
    ]

    # Somente gera listeners de atalho quando explicitamente solicitados (opt-in) no mapa UX.
    norm_keys = {"".join(str(s.get("key") or "").lower().split()) for s in opt_in_shortcuts}
    has_conflicting_opt_in = bool(norm_keys & _CONFLICTING_OPT_IN_KEYS)
    has_dirty_opt_in = bool(norm_keys & _DIRTY_OPT_IN_KEYS)

    if has_conflicting_opt_in or has_dirty_opt_in:
        lines.append("")
        lines.append("(function () {")
        lines.append('  "use strict";')
        if has_conflicting_opt_in:
            lines.append('  document.addEventListener("keydown", function (event) {')
            lines.append("    const key = String(event.key || '').toLowerCase();")
            if "f2" in norm_keys:
                lines.append('    if (key === "f2") { event.preventDefault(); }')
            if "ctrl+f" in norm_keys or "cmd+f" in norm_keys:
                lines.append(
                    '    if ((event.ctrlKey || event.metaKey) && key === "f") {'
                    " event.preventDefault();"
                    ' const inp = document.querySelector("[data-table-search]");'
                    " if (inp) { inp.focus(); } }"
                )
            if "ctrl+k" in norm_keys or "cmd+k" in norm_keys:
                lines.append(
                    '    if ((event.ctrlKey || event.metaKey) && key === "k") { event.preventDefault(); }'
                )
            if "ctrl+enter" in norm_keys or "cmd+enter" in norm_keys:
                lines.append(
                    '    if ((event.ctrlKey || event.metaKey) && key === "enter") { event.preventDefault(); }'
                )
            lines.append("  });")
        if has_dirty_opt_in:
            lines.append('  window.addEventListener("beforeunload", function () {});')
        lines.append("})();")

    return "\n".join(lines) + "\n"


def _render_index_html(
    *,
    app_title: str,
    ux_profile: str,
    navigation_shell: str,
    routes: list[dict[str, Any]],
    sample_items: list[dict[str, Any]],
    rule_ids: list[str],
    shadow_ids: list[str],
    enable_density_toggle: bool,
) -> str:
    """Renderiza index.html multi-view limpo, acessível e livre de Spec Slop."""
    safe_title = escape(app_title)
    brand_initials = escape("".join(word[0] for word in app_title.split()[:2]).upper() or "RF")

    # Atributos invisíveis de rastreabilidade anexados a elementos semânticos reais.
    rule_attr = f' data-reforge-rule="{escape(" ".join(rule_ids), quote=True)}"' if rule_ids else ""
    shadow_attr = (
        f' data-reforge-shadow="{escape(" ".join(shadow_ids), quote=True)}"' if shadow_ids else ""
    )

    body_attrs = [
        f'data-ux-profile="{escape(ux_profile, quote=True)}"',
        f'data-nav-shell="{escape(navigation_shell, quote=True)}"',
    ]
    if enable_density_toggle:
        body_attrs.append('data-density="compact"')

    nav_links_html: list[str] = []
    for idx, route_info in enumerate(routes):
        route = route_info["route"]
        active_cls = " is-active" if idx == 0 else ""
        aria_current = ' aria-current="page"' if idx == 0 else ""
        icon_svg = render_icon(route_info["icon"], size=17)
        nav_links_html.append(
            f'          <a class="rf-nav-link{active_cls}" href="#{escape(route, quote=True)}" '
            f'data-nav-link="{escape(route, quote=True)}"{aria_current}>'
            f"{icon_svg}<span>{escape(route_info['title'])}</span></a>"
        )

    views_html: list[str] = []
    for idx, route_info in enumerate(routes):
        route = route_info["route"]
        hidden_attr = "" if idx == 0 else " hidden"
        heading_tag = "h1" if idx == 0 else "h2"
        primary_action = escape(route_info["primary_actions"][0])
        secondary_action = escape(
            route_info["primary_actions"][1]
            if len(route_info["primary_actions"]) > 1
            else "Atualizar visão"
        )

        if idx == 0:
            rows_html: list[str] = []
            for item in sample_items:
                rows_html.append(
                    f'                <tr data-item-row="{escape(item["id"], quote=True)}" '
                    f'data-item-status="{escape(item["status"], quote=True)}">'
                    f'<td><span class="rf-row-title">{escape(item["title"])}</span>'
                    f'<span class="rf-row-sub">Ref. #{escape(item["code"])} • {escape(item["subtitle"])}</span></td>'
                    f'<td><span class="rf-badge {escape(item["badgeClass"], quote=True)}"{rule_attr}>'
                    f"{escape(item['statusLabel'])}</span></td>"
                    f'<td class="is-numeric">{escape(item["amount"])}</td>'
                    f'<td class="is-numeric"{shadow_attr}>{escape(item["margin"])}</td>'
                    f"<td>{escape(item['updatedAt'])}</td>"
                    f'<td><button type="button" class="rf-btn rf-btn-ghost rf-btn-sm">'
                    f"{render_icon('eye', size=15)}<span>Inspecionar</span></button></td>"
                    f"</tr>"
                )
            view_body = f"""          <section class="rf-kpi-grid" aria-label="Indicadores principais">
            <article class="rf-kpi-card">
              <span class="rf-kpi-label">Itens em análise</span>
              <span class="rf-kpi-value">14</span>
              <span class="rf-kpi-note">Fila priorizada por impacto operacional</span>
            </article>
            <article class="rf-kpi-card">
              <span class="rf-kpi-label">Volume em revisão</span>
              <span class="rf-kpi-value">R$ 140.670,00</span>
              <span class="rf-kpi-note">Atualizado em tempo real</span>
            </article>
            <article class="rf-kpi-card"{shadow_attr}>
              <span class="rf-kpi-label">Margem média estimada</span>
              <span class="rf-kpi-value">20,8%</span>
              <span class="rf-kpi-note">Cálculo nativo consolidado sem planilhas paralelas</span>
            </article>
          </section>

          <section class="rf-surface" aria-label="Lista principal">
            <div class="rf-toolbar">
              <div class="rf-toolbar-left">
                <label class="rf-search" aria-label="Buscar registros">
                  <span class="rf-search-icon">{render_icon('search', size=16)}</span>
                  <input class="rf-input" type="search" placeholder="Buscar por cliente ou referência..." data-table-search />
                </label>
                <select class="rf-select" aria-label="Filtrar por situação" data-table-filter>
                  <option value="all">Todas as situações</option>
                  <option value="pendente">Aguardando revisão</option>
                  <option value="aprovado">Apto para liberação</option>
                  <option value="bloqueado">Pendência financeira</option>
                </select>
              </div>
              <div class="rf-toolbar-right">
                <button type="button" class="rf-btn rf-btn-ghost rf-btn-sm" data-clear-filters>
                  {render_icon('refresh', size=15)}<span>Limpar filtros</span>
                </button>
              </div>
            </div>

            <div data-state-region="normal">
              <div class="rf-table-wrap">
                <table class="rf-table">
                  <thead>
                    <tr>
                      <th scope="col">Registro</th>
                      <th scope="col">Situação</th>
                      <th scope="col" class="is-numeric">Valor</th>
                      <th scope="col" class="is-numeric">Margem</th>
                      <th scope="col">Atualizado</th>
                      <th scope="col">Ação</th>
                    </tr>
                  </thead>
                  <tbody>
{chr(10).join(rows_html)}
                  </tbody>
                </table>
              </div>
            </div>

            <div class="rf-state-box" data-state-region="empty" hidden>
              {render_icon('inbox', size=28)}
              <h2 class="rf-state-title">Nenhum registro encontrado</h2>
              <p class="rf-state-desc">Ajuste a busca ou limpe os filtros ativos para visualizar novamente os itens pendentes.</p>
              <button type="button" class="rf-btn" data-clear-filters>Limpar filtros</button>
            </div>

            <div class="rf-skeleton-list" data-state-region="loading" hidden aria-label="Carregando dados">
              <div class="rf-skeleton-row"></div>
              <div class="rf-skeleton-row"></div>
              <div class="rf-skeleton-row"></div>
            </div>

            <div class="rf-state-box" data-state-region="error" hidden>
              <div class="rf-state-error-banner" role="alert">
                <span>Não foi possível carregar os dados mais recentes. Seus filtros foram preservados.</span>
                <button type="button" class="rf-btn rf-btn-sm" data-clear-filters>Tentar novamente</button>
              </div>
            </div>
          </section>"""
        else:
            view_body = f"""          <section class="rf-surface" style="padding: var(--card-pad);">
            <h3 style="margin-top: 0;">Visão dedicada: {escape(route_info['title'])}</h3>
            <p class="rf-page-subtitle">{escape(route_info['purpose'])}</p>
            <div class="rf-detail-grid" style="margin-top: var(--space-4);">
              <div class="rf-detail-item">
                <span class="rf-detail-label">Objeto central</span>
                <span class="rf-detail-value">{escape(route_info['primary_object'])}</span>
              </div>
              <div class="rf-detail-item">
                <span class="rf-detail-label">Fluxo integrado</span>
                <span class="rf-detail-value">Navegação contínua sem janelas bloqueantes</span>
              </div>
            </div>
          </section>"""

        views_html.append(
            f"""        <section class="rf-view" data-view-route="{escape(route, quote=True)}"{hidden_attr}>
          <div class="rf-page-header">
            <div>
              <div class="rf-breadcrumb">
                <span>{safe_title}</span>
                {render_icon('chevron-right', size=14)}
                <span>{escape(route_info['title'])}</span>
              </div>
              <{heading_tag} class="rf-page-title">{escape(route_info['title'])}</{heading_tag}>
              <p class="rf-page-subtitle">{escape(route_info['purpose'])}</p>
            </div>
            <div class="rf-actions">
              <button type="button" class="rf-btn">{secondary_action}</button>
              <button type="button" class="rf-btn rf-btn-primary" data-open-modal{rule_attr}>
                {render_icon('check-circle', size=16)}<span>{primary_action}</span>
              </button>
            </div>
          </div>
{view_body}
        </section>"""
        )

    # Chips técnicos de rastreabilidade vivem EXCLUSIVAMENTE dentro de [data-reforge-inspector].
    inspector_chips = [
        f'<span class="rf-inspector-chip">{escape(rid)}</span>'
        for rid in [*rule_ids, *shadow_ids]
    ]
    inspector_chips_html = (
        "".join(inspector_chips)
        if inspector_chips
        else '<span class="rf-inspector-chip">Sem códigos pendentes</span>'
    )

    density_control_html = ""
    if enable_density_toggle:
        density_control_html = """        <div class="rf-inspector-section">
          <label class="rf-inspector-label" for="rf-inspector-density-select">Densidade da grade</label>
          <select id="rf-inspector-density-select" class="rf-select" data-inspector-density>
            <option value="compact" selected>Compacta (compact)</option>
            <option value="comfortable">Confortável (comfortable)</option>
          </select>
        </div>"""

    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{safe_title}</title>
  <link rel="stylesheet" href="./tokens.css" />
  <link rel="stylesheet" href="./components.css" />
</head>
<body {" ".join(body_attrs)}>
  <div class="rf-shell">
    <aside class="rf-sidebar">
      <div class="rf-brand">
        <span class="rf-brand-mark" aria-hidden="true">{brand_initials}</span>
        <span>{safe_title}</span>
      </div>
      <nav class="rf-nav" aria-label="Navegação principal">
        <span class="rf-nav-group-label">Workspaces</span>
{chr(10).join(nav_links_html)}
      </nav>
      <div class="rf-sidebar-footer">
        Protótipo interativo offline
      </div>
    </aside>

    <div class="rf-main-column">
      <header class="rf-topbar">
        <div class="rf-topbar-meta">
          <span>Ambiente de demonstração</span>
        </div>
        <div class="rf-topbar-meta">
          <span class="rf-role-pill">
            {render_icon('users', size=14)}
            <span>Perfil: <strong id="rf-active-role-label">Analista</strong></span>
          </span>
        </div>
      </header>

      <main class="rf-main">
{chr(10).join(views_html)}
      </main>
    </div>
  </div>

  <div id="rf-backdrop" class="rf-backdrop" hidden></div>

  <aside id="rf-drawer" class="rf-drawer" role="dialog" aria-modal="true" aria-labelledby="rf-drawer-title" hidden>
    <div class="rf-drawer-header">
      <h2 id="rf-drawer-title" class="rf-drawer-title">Detalhes do registro</h2>
      <button type="button" class="rf-btn rf-btn-ghost rf-btn-sm" data-close-drawer aria-label="Fechar painel">
        {render_icon('x', size=16)}
      </button>
    </div>
    <div class="rf-drawer-body">
      <p id="rf-drawer-summary" class="rf-page-subtitle"></p>
      <div id="rf-drawer-details" class="rf-detail-grid"{shadow_attr}></div>
      <div class="rf-field">
        <label class="rf-label" for="rf-justification">Observação ou justificativa</label>
        <textarea id="rf-justification" class="rf-textarea" placeholder="Registre o motivo da decisão quando aplicável..."></textarea>
        <span class="rf-field-hint">Obrigatória apenas para casos com pendência financeira.</span>
      </div>
    </div>
    <div class="rf-drawer-footer">
      <button type="button" class="rf-btn" data-close-drawer>Cancelar</button>
      <button type="button" class="rf-btn rf-btn-primary" data-drawer-primary{rule_attr}>Confirmar decisão</button>
    </div>
  </aside>

  <section id="rf-modal" class="rf-modal" role="dialog" aria-modal="true" aria-labelledby="rf-modal-title" hidden>
    <div class="rf-modal-header">
      <h2 id="rf-modal-title" class="rf-modal-title">Confirmar operação</h2>
      <button type="button" class="rf-btn rf-btn-ghost rf-btn-sm" data-close-modal aria-label="Fechar diálogo">
        {render_icon('x', size=16)}
      </button>
    </div>
    <div class="rf-modal-body">
      <p class="rf-page-subtitle">Deseja confirmar a ação selecionada para o registro atual?</p>
    </div>
    <div class="rf-modal-footer">
      <button type="button" class="rf-btn" data-close-modal>Voltar</button>
      <button type="button" class="rf-btn rf-btn-primary" data-confirm-modal>Confirmar</button>
    </div>
  </section>

  <div id="rf-toast-region" class="rf-toast-region" aria-live="polite" aria-atomic="true"></div>

  <aside data-reforge-inspector data-open="false" aria-label="Reforge Preview Tools">
    <div class="rf-inspector-panel">
      <div class="rf-inspector-header">
        <span>Reforge Preview Tools</span>
        <span>Gate 2</span>
      </div>
      <div class="rf-inspector-section">
        <label class="rf-inspector-label" for="rf-inspector-role-select">Simular perfil</label>
        <select id="rf-inspector-role-select" class="rf-select" data-inspector-role>
          <option value="Analista">Analista</option>
          <option value="Gestor">Gestor</option>
        </select>
      </div>
      <div class="rf-inspector-section">
        <label class="rf-inspector-label" for="rf-inspector-state-select">Simular estado da tela</label>
        <select id="rf-inspector-state-select" class="rf-select" data-inspector-state>
          <option value="normal">Normal</option>
          <option value="empty">Vazio (Empty)</option>
          <option value="loading">Carregando (Loading)</option>
          <option value="error">Erro (Error)</option>
        </select>
      </div>
{density_control_html}
      <div class="rf-inspector-section">
        <label class="rf-inspector-label">
          <input type="checkbox" data-inspector-highlight /> Destacar regras na interface
        </label>
      </div>
      <div class="rf-inspector-section">
        <span class="rf-inspector-label">Rastreabilidade coberta</span>
        <div class="rf-inspector-chips">{inspector_chips_html}</div>
      </div>
    </div>
    <button type="button" class="rf-inspector-toggle" data-inspector-toggle aria-expanded="false">
      {render_icon('sliders', size=14)}<span>Reforge Preview Tools</span>
    </button>
  </aside>

  <script src="./prototype-data.js"></script>
  <script src="./app_shell.js"></script>
</body>
</html>
"""


def scaffold_prototype(
    reforge_dir: Path,
    *,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Gera o esqueleto completo multi-view em .reforge/prototype/ a partir do mapa UX.

    Copia os ativos offline do UI Foundation Kit (tokens.css, components.css, app_shell.js)
    e gera prototype-data.js + index.html limpos, acessíveis e sem Spec Slop visível.
    """
    reforge_root = _resolve_reforge_root(reforge_dir)
    ux_map_path = reforge_root / "reimagine" / "ux-consolidation-map.yaml"
    if not ux_map_path.is_file():
        raise FileNotFoundError(
            f"Mapa de consolidação UX não encontrado em: {ux_map_path}"
        )

    ux_data = _load_yaml_dict(ux_map_path)
    if not ux_data:
        raise ValueError(f"Arquivo ux-consolidation-map.yaml vazio ou inválido: {ux_map_path}")

    workspaces = [w for w in (ux_data.get("workspaces") or []) if isinstance(w, dict)]
    if not workspaces:
        raise ValueError("ux-consolidation-map.yaml deve declarar ao menos um workspace.")

    raw_profile = str(
        ux_data.get("ux_profile")
        or workspaces[0].get("ux_profile")
        or DEFAULT_UX_PROFILE
    ).strip().lower()
    ux_profile = raw_profile if raw_profile in VALID_UX_PROFILES else DEFAULT_UX_PROFILE

    raw_shell = str(ux_data.get("navigation_shell") or DEFAULT_NAV_SHELL).strip().lower()
    navigation_shell = raw_shell if raw_shell in VALID_NAV_SHELLS else DEFAULT_NAV_SHELL

    # Coleta regras, Shadow IT, modos de densidade e atalhos opt-in declarados.
    ledger_rules = _collect_ledger_rules(reforge_root)
    rule_ids: list[str] = []
    shadow_ids: list[str] = []
    opt_in_shortcuts: list[dict[str, str]] = []
    density_modes: set[str] = set()

    for ws in workspaces:
        for sh_id in ws.get("absorbs_shadow_it") or []:
            sh_str = str(sh_id).strip()
            if sh_str and sh_str not in shadow_ids:
                shadow_ids.append(sh_str)

        for alloc in ws.get("rule_allocation") or []:
            if not isinstance(alloc, dict):
                continue
            rid = str(alloc.get("rule_id") or "").strip()
            if rid.startswith("SH-"):
                if rid not in shadow_ids:
                    shadow_ids.append(rid)
            elif rid and rid not in rule_ids:
                rule_ids.append(rid)

        for mode in ws.get("density_modes") or []:
            mode_str = str(mode).strip().lower()
            if mode_str:
                density_modes.add(mode_str)

        for sc in ws.get("keyboard_shortcuts") or []:
            if isinstance(sc, dict) and str(sc.get("key") or "").strip():
                opt_in_shortcuts.append(
                    {
                        "key": str(sc.get("key")).strip(),
                        "action": str(sc.get("action") or "").strip(),
                    }
                )

    routes = _extract_routes(workspaces)
    first_ws_name = _sanitize_human_label(
        str(workspaces[0].get("name") or ""),
        "Aplicação Moderna",
    )
    app_title = first_ws_name if len(workspaces) == 1 else f"{first_ws_name} — Painel Integrado"
    primary_object = _sanitize_human_label(
        str(workspaces[0].get("primary_object") or ""),
        "Registro",
    )
    sample_items = _build_sample_items(primary_object)

    traceability: list[dict[str, str]] = []
    for rid in rule_ids:
        traceability.append(
            {
                "id": rid,
                "kind": "rule",
                "summary": ledger_rules.get(rid, "Regra de domínio alocada"),
            }
        )
    for sh_id in shadow_ids:
        traceability.append(
            {
                "id": sh_id,
                "kind": "shadow_it",
                "summary": ledger_rules.get(sh_id, "Shadow IT absorvido nativamente"),
            }
        )

    enable_density_toggle = (
        ux_profile == "dense-operations" and {"compact", "comfortable"} <= density_modes
    )

    prototype_dir = reforge_root / "prototype"
    prototype_dir.mkdir(parents=True, exist_ok=True)

    written_files: list[str] = []
    skipped_files: list[str] = []

    def _write_asset(filename: str, content: str) -> None:
        target = (prototype_dir / filename).resolve()
        if not target.is_relative_to(prototype_dir.resolve()):
            raise ValueError(f"Caminho de saída fora de prototype/: {target}")
        if target.exists() and not overwrite:
            skipped_files.append(str(target))
            return
        target.write_text(content, encoding="utf-8", newline="\n")
        written_files.append(str(target))

    for static_name in _KIT_STATIC_FILES:
        src_path = UI_KIT_DIR / static_name
        _write_asset(static_name, src_path.read_text(encoding="utf-8"))

    data_js = _render_prototype_data_js(
        app_title=app_title,
        ux_profile=ux_profile,
        navigation_shell=navigation_shell,
        routes=routes,
        sample_items=sample_items,
        traceability=traceability,
        opt_in_shortcuts=opt_in_shortcuts,
    )
    _write_asset("prototype-data.js", data_js)

    index_html = _render_index_html(
        app_title=app_title,
        ux_profile=ux_profile,
        navigation_shell=navigation_shell,
        routes=routes,
        sample_items=sample_items,
        rule_ids=rule_ids,
        shadow_ids=shadow_ids,
        enable_density_toggle=enable_density_toggle,
    )
    _write_asset("index.html", index_html)

    return {
        "prototype_dir": str(prototype_dir),
        "ux_profile": ux_profile,
        "navigation_shell": navigation_shell,
        "routes": [r["route"] for r in routes],
        "written_files": written_files,
        "skipped_files": skipped_files,
    }
