# Especificação do Workspace para Implementação — `WS-001` (`001-order-release`)

- **Protótipo Clicável Aprovado (Gate 2):** `prototype/index.html`
- **Padrão Estrutural:** `master-detail-with-risk-drawer` (substitui `SCR-001` a `SCR-006` + `SH-001`)
- **Postura Soberana:** densidade padrão `compact`, alternância para `comfortable` sem perda de estado.
- **Orçamento KLM-GOMS (`TASK-001`):** máximo alvo `5.42s`, `0` trocas de tela, `0` homings (`H`).

---

## 1. Componentes Obrigatórios

1. **Topbar Operacional:** busca estruturada (`Ctrl+F`), indicador de papel (`ANALYST` / `MANAGER`), density toggle (`compact` / `comfortable`), acionador de Command Palette (`Ctrl+K` / `Alt+K`) e cola de atalhos (`?`).
2. **Master Grid (`role="grid"`):** cabeçalho fixo, números tabulares (`tabular-nums`), **WAI-ARIA Roving Tabindex** (`tabindex="0"` apenas na linha ativa, `tabindex="-1"` nas demais), colunas: Pedido, Cliente, Total Líq., Atraso, Margem % (`SH-001`), Status da Guarda.
3. **Risk Panel (`BR-001` + `BR-002`):** medidor visual de crédito (`net_total` vs `available_credit`), `OverdueBadge`, botão/atalho `D` para Slide-Over Drawer de títulos vencidos, e textarea de justificativa financeira quando `max_overdue_days > 15`.
4. **Margin Breakdown (`SH-001`):** exibição `read-only` da fórmula `((net_total - cost_total - freight - commission) / net_total) * 100`, com edição inline de desconto acionada por `F2` (`Enter` confirma, `Esc` cancela).
5. **Items Table (`SCR-004`):** lista de SKUs e saldo de estoque no mesmo plano visual (sem modal).
6. **Slide-Over Drawer (`DIV-001`):** listagem de duplicatas vencidas substituindo `SCR-003`.

---

## 2. Contrato de Atalhos e Mitigação de Conflitos de Browser (Testável em E2E)

| Tecla | Comportamento Esperado | Mitigação Obrigatória |
| --- | --- | --- |
| `j` / `k` / `ArrowDown` / `ArrowUp` | Move seleção e foco real na grade | `preventDefault()` nas setas; ignora `j`/`k` quando foco está em `input`/`textarea`. |
| `F2` | Abre edição inline de desconto | `event.preventDefault()` no escopo do workspace. |
| `Ctrl+Enter` / `Cmd+Enter` | Dispara `POST /api/v1/orders/{id}/approve` | `event.preventDefault()`; bloqueado se `BR-001` ou `BR-002` não satisfeitos. |
| `Ctrl+K` / `Cmd+K` / `Alt+K` | Abre Command Palette | `event.preventDefault()` bloqueando busca do navegador. |
| `Ctrl+F` / `Cmd+F` | Foca busca estruturada da fila | `event.preventDefault()` substituindo find nativo. |
| `F5` / `Ctrl+R` | Proteção em estado sujo de edição inline | `beforeunload` + aviso explícito enquanto `F2` estiver aberto. |
| `?` | Abre/fecha cola de atalhos | Ignorado dentro de `input`/`textarea`. |
