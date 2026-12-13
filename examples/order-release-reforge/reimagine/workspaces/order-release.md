# Especificação de Workspace — WS-001: Workspace de Liberação de Pedidos

- **ID:** `WS-001`
- **Objeto Central (OOUX Object Hub):** `Order`
- **Telas Legadas Consolidadas (`6 → 1`):** `SCR-001`, `SCR-002`, `SCR-003`, `SCR-004`, `SCR-005`, `SCR-006`
- **Shadow IT Absorvido:** `SH-001` (Planilha paralela de margem líquida)
- **Padrão Estrutural:** `master-detail-with-risk-drawer`
- **Modos de Densidade (Postura Soberana):** `compact` (padrão) e `comfortable`

---

## 1. Arquitetura de Informação (OOUX / ORCA)

1. **Painel Master (Esquerda — Grade Densa de Pedidos Pendentes):**
   - Grade tabular com cabeçalho fixo, busca estruturada (`Ctrl+F`) e navegação por **WAI-ARIA Roving Tabindex** (`j`/`k` ou `ArrowUp`/`ArrowDown`).
   - Colunas visíveis imediatamente: `#Pedido`, `Cliente`, `Total Líq.`, `Crédito Disp.`, `Atraso Máx.`, `Margem % (SH-001)`, `Status / Guarda`.
2. **Painel Detail (Direita — Contexto de Decisão Unificado):**
   - **Cabeçalho do Pedido:** número, cliente, papel atual do operador (`ANALYST` / `MANAGER`), badges de risco (`OverdueBadge`, `CreditBadge`) e botão de ação principal `Aprovar Pedido (Ctrl+Enter)`.
   - **Risk Panel (`BR-001` + `BR-002`):**
     - Barra de exposição de crédito (`order.total` vs. `customer.available_credit`) indicando imediatamente se exige alçada `MANAGER` (`BR-001`).
     - Alerta de inadimplência quando `max_overdue_days > 15` (`BR-002`), botão para abrir o **Slide-Over Drawer de Títulos Vencidos** e campo de **Justificativa Financeira Obrigatória** (mínimo 10 caracteres).
   - **Margin Breakdown (`SH-001`):**
     - Painel read-only em tempo real exibindo `Valor Bruto`, `Desconto (%)` (editável inline via `F2`), `Total Líquido`, `Custo`, `Frete`, `Comissão` e **Margem Líquida (%)** calculada exatamente por:
       `((net_total - cost_total - freight - commission) / net_total) * 100`.
   - **Grade de Itens e Estoque:** tabela compacta substituindo `SCR-004`, com saldo de estoque visível sem modal.
3. **Slide-Over Drawer — Títulos Vencidos (`DIV-001`):**
   - Substitui `SCR-003` sem sair do workspace, exibindo duplicatas em aberto, vencimento, dias de atraso e valor total vencido.

---

## 2. Guardas de Estado na UI (*Defense in Depth*)

| Regra | Superfície | Comportamento da Guarda na UI |
| --- | --- | --- |
| `BR-001` | `WS-001.RiskPanel + ApproveCommand` | Quando `order.total > customer.available_credit` e papel != `MANAGER`, desabilita aprovação direta, exibe motivo explícito e bloqueia `Ctrl+Enter` com alerta de alçada. |
| `BR-002` | `WS-001.OverdueBadge + RiskPanel` | Quando `customer.max_overdue_days > 15`, exige preenchimento de justificativa financeira (≥ 10 caracteres) antes de habilitar `Aprovar` / `Ctrl+Enter`. |
| `SH-001` | `WS-001.MarginBreakdownColumn` | Campo estritamente `read-only`, recalculado em tempo real sempre que o desconto (`F2`) é alterado. |

---

## 3. Mapa de Teclado (*Keyboard-First*) e Mitigação de Conflitos de Browser

| Atalho | Ação | Mitigação de Conflito de Browser |
| --- | --- | --- |
| `j` / `k` ou `↓` / `↑` | Navegar pedidos na grade com WAI-ARIA Roving Tabindex | `preventDefault()` nas setas dentro do `role="grid"`; `j`/`k` ignorados quando foco está em `<input>`/`<textarea>`. |
| `F2` | Entrar em edição inline de desconto do pedido ativo | `preventDefault()` no listener do workspace; `Enter` confirma e recalcula `SH-001`, `Esc` cancela. |
| `Ctrl+Enter` | Executar comando `ApproveOrder` no pedido selecionado | `preventDefault()` restrito ao workspace ativo; respeita rigorosamente os `state_guard` de `BR-001` e `BR-002`. |
| `Ctrl+K` / `Alt+K` | Abrir Command Palette contextual | `preventDefault()` impedindo foco na barra de pesquisa do browser; `Alt+K` como fallback universal. |
| `Ctrl+F` | Focar busca estruturada de pedidos | `preventDefault()` redirecionando para o filtro da grade em vez do find nativo do DOM. |
| `?` | Abrir/fechar cola rápida de atalhos | Ignorado quando foco está em campo de texto. |
| `F5` / `Ctrl+R` | Proteção contra perda de edição inline | `beforeunload` ativo enquanto houver desconto em edição não confirmada (*dirty state*). |

---

## 4. Orçamento KLM-GOMS (`TASK-001`)

- **Baseline legado (`SCR-001` → `SCR-006` + Excel):** `29.78s` | `6` trocas de tela | `5` homings (`H`) | `11` apontamentos (`P`).
- **Workspace alvo (`WS-001`):** `5.42s` | `0` trocas de tela | `0` homings (`H`) | `1` apontamento (`P`).
- **Ganho líquido:** **-81.8%** no tempo operacional por pedido.
- **Protótipo clicável de referência:** `prototype/index.html`.
