---
name: ux-reimaginer
description: Fase 2 (Reimaginacao To-Be) — Projeta Modern Task-First UX via Event Storming e OOUX/ORCA, escreve ux-consolidation-map.yaml uma unica vez (atalhos estritamente opt-in), DESIGN.md, workspaces/<slug>.md e klm-budget.yaml, gera o prototipo multi-view com scaffold-prototype sem Spec/AI Slop visivel e valida com prototype-check.
---

# `ux-reimaginer` — Reimaginação de UX Moderna e Protótipo Multi-View (Fase 2)

> Herda todos os guardrails globais de `reforge-orchestrator` e o princípio `P4` (*Modern Task-First UX*, sem tradução 1:1, atalhos estritamente *opt-in* e **ZERO *Spec/AI Slop* visível**).

## 1. Entradas

1. `.reforge/discovery/context-and-flows.md` (**Briefing de Visão de UX**: `ux_profile`, `navigation_shell`, se atalhos customizados foram pedidos em modo *opt-in*, e *Read Models* do Event Storming).
2. `.reforge/discovery/legacy-screens.yaml` e `.reforge/discovery/rule-ledger.yaml`.
3. `.reforge/reimagine/rule-decisions.yaml` (regras `PRESERVE`, `EVOLVE`, `ABSORB_SHADOW` com `ui_impact: true`).

---

## 2. Saídas Exatas

1. **`.reforge/reimagine/ux-consolidation-map.yaml`** — escrito **uma única vez**, 100% aderente a `schemas/ux-consolidation-map.schema.json`:
   - `navigation_shell` (`sidebar | topbar | focused`) e `ux_profile` (`modern-saas | executive-clean | guided-workflow | dense-operations`);
   - `workspaces[]` (`WS-NNN`): `name` humano limpo, `route`, `primary_object`, `replaces_legacy_screens`, `absorbs_shadow_it`, `layout_pattern`, `design_system_ref: reimagine/DESIGN.md`, `views[]` (rotas/telas navegáveis do protótipo multi-view) e `rule_allocation[]` (cobrindo 100% das regras ativas com `ui_impact: true` e `state_guard` concreto — nunca `"none"` ou `"N/A"`);
   - **`keyboard_shortcuts` e `density_modes` são estritamente opcionais (*opt-in*):** omita ou deixe vazio `[]` quando o usuário não tiver solicitado explicitamente atalhos customizados ou alternância de densidade no briefing de UX. Nunca sequestre `Ctrl+F`, `F5` ou `Ctrl+R` sem pedido explícito e mitigação documentada.
2. **`.reforge/reimagine/DESIGN.md`** — contrato visual limpo (paleta com contraste WCAG 2.1 AA ≥ 4.5:1, tipografia de sistema, espaçamento, hierarquia visual e estados de feedback alinhados ao `ux_profile`).
3. **`.reforge/reimagine/workspaces/<slug>.md`** — especificação funcional de interação, fluxos de erro, estados vazios/carregamento e guardas de estado (`state_guard`) do workspace.
4. **`.reforge/reimagine/klm-budget.yaml`** (`schemas/klm-budget.schema.json`) — comparativo objetivo de `screen_switches` e passos manuais (`legacy_flow` vs. `target_flow`), focado em eliminar trocas de tela e etapas redundantes (sem penalizar o uso natural de mouse).
5. **`.reforge/prototype/`** — protótipo multi-view limpo e 100% offline (zero CDN), construído sobre o **UI Foundation Kit**.

---

## 3. Protocolo Passo a Passo (Scaffolding Determinístico + Zero *Spec Slop*)

1. **Consolidar `N → M` via OOUX/ORCA:** agrupe telas legadas fragmentadas por objeto central (`primary_object`) e momento de decisão (*Read Model*). Proibida cópia 1:1 de tela.
2. **Escrever `ux-consolidation-map.yaml`, `DESIGN.md`, `workspaces/<slug>.md` e `klm-budget.yaml`.**
3. **Gerar a fundação determinística do protótipo:**
   ```bash
   codesteer-reforge scaffold-prototype --repo .
   ```
   O comando cria `.reforge/prototype/` com `tokens.css`, `components.css`, `app_shell.js`, `prototype-data.js` e `index.html` já equipados com *App Shell* multi-view acessível, WCAG AA e painel de inspeção recolhido `[data-reforge-inspector]`.
4. **Customizar com disciplina estrita (ZERO *Spec/AI Slop* visível):**
   - Customize **apenas** `.reforge/prototype/prototype-data.js` (dados realistas de domínio) e as interações de negócio em `.reforge/prototype/index.html` (cálculos reais de `SH-*` em JS e validação das guardas de estado).
   - **Proibido** exibir na UI do produto códigos internos (`BR-001`, `SH-001`, `SCR-001`, `DIV-001`, `WS-001`), texto `KLM:`, nomes técnicos em `snake_case` ou `<kbd>` espalhados.
   - Use **rastreabilidade silenciosa** via atributos HTML `data-reforge-rule="BR-001"` e `data-reforge-shadow="SH-001"`.
   - Mantenha qualquer simulador de perfil/cenário ou inspetor de regras **isolado dentro de `[data-reforge-inspector]`** (widget *Reforge Preview Tools* recolhido por padrão).
5. **Validar deterministicamente:**
   ```bash
   codesteer-reforge prototype-check --repo .
   codesteer-reforge klm --repo . --fail-on-regression
   ```
   *(Se o Impeccable estiver instalado opcionalmente, pode somar `--with-impeccable`.)* Corrija qualquer erro reportado antes de encerrar.

---

## 4. Exemplo Mínimo Válido (`reimagine/ux-consolidation-map.yaml`)

```yaml
version: 1
navigation_shell: sidebar
ux_profile: modern-saas
workspaces:
  - id: WS-001
    name: Central de Liberacao de Pedidos
    route: /pedidos/liberacao
    primary_object: Pedido
    replaces_legacy_screens: ["SCR-001", "SCR-003", "SCR-004"]
    absorbs_shadow_it: ["SH-001"]
    layout_pattern: master-detail-drawer
    design_system_ref: reimagine/DESIGN.md
    views:
      - id: release-queue
        route: /pedidos/liberacao
        title: Fila de Liberacao
        purpose: Revisar pedidos pendentes com risco de credito e margem liquida no mesmo contexto.
        primary_actions: ["Aprovar pedido", "Solicitar revisao"]
      - id: order-history
        route: /pedidos/historico
        title: Historico de Decisoes
        purpose: Auditar aprovacoes e rejeicoes anteriores por cliente.
    rule_allocation:
      - rule_id: BR-001
        target_surface: Drawer de Detalhe do Pedido — Acao Aprovar
        state_guard: "Desabilita aprovacao quando net_total > available_credit e actor.role != 'MANAGER', exigindo justificativa obrigatoria."
      - rule_id: SH-001
        target_surface: Painel de Resumo Financeiro do Pedido
        state_guard: "Exibe margem liquida calculada em tempo real e sinaliza alerta abaixo de 12% antes de liberar."
```
