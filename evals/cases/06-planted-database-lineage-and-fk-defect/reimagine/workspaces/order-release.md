# Especificação de Workspace — WS-001: Central de Liberação de Pedidos

- **ID:** `WS-001`
- **Objeto Central (OOUX Object Hub):** `Order`
- **Perfil de Experiência (`ux_profile`):** `modern-saas` (`navigation_shell: sidebar`)
- **Telas Legadas Consolidadas (`6 → 1` workspace multi-view):** `SCR-001`, `SCR-002`, `SCR-003`, `SCR-004`, `SCR-005`, `SCR-006`
- **Shadow IT Absorvido:** `SH-001` (Planilha paralela de margem líquida)
- **Padrão Estrutural:** `master-detail-with-risk-drawer`
- **Atalhos de Teclado Customizados:** Nenhum (*opt-in* vazio — operação natural com mouse + teclado padrão do navegador)

---

## 1. Arquitetura de Informação Multi-View (OOUX / ORCA)

1. **Visão Geral (`#/visao-geral`):**
   - Indicadores executivos de fila pendente, volume total em revisão, pedidos com alerta financeiro e margem líquida média.
   - Resumo dos pedidos prioritários com acesso direto ao painel de liberação.
2. **Liberação de Pedidos (`#/pedidos`):**
   - Barra de busca por cliente ou número do pedido e filtro por situação (`Todos`, `Aguardando alçada`, `Pendência financeira`, `Apto para liberação`).
   - Tabela consolidada com colunas `#Pedido`, `Cliente`, `Situação`, `Valor Líquido`, `Crédito Disponível`, `Margem Líquida` e ação `Analisar`.
   - **Slide-Over Drawer de Decisão (sem troca de tela):**
     - Resumo de exposição de crédito (`Valor Líquido` vs. `Limite Disponível`) com indicador claro de alçada gerencial (`BR-001`).
     - Alerta de inadimplência e listagem dos títulos vencidos do cliente quando `max_overdue_days > 15` (`BR-002`, `DIV-001`), com campo de justificativa financeira (mínimo 10 caracteres).
     - Painel de composição financeira (`SH-001`, `DIV-002`) exibindo `Valor Bruto`, campo editável de `Desconto (%)` (0%–40%), `Total Líquido`, `Custo`, `Frete`, `Comissão (5%)` e `Margem Líquida (%)` recalculada em tempo real.
     - Tabela de itens do pedido com quantidade, desconto por item e saldo de estoque disponível (substituindo `SCR-004`).
     - Ações finais claras: **Aprovar Pedido** e **Rejeitar Pedido** (com motivo obrigatório >= 10 caracteres).
3. **Clientes & Crédito (`#/clientes`):**
   - Visão consolidada por cliente com limite total, limite consumido, limite disponível, quantidade de títulos em atraso e maior atraso em dias.

---

## 2. Guardas de Estado na UI (*Defense in Depth*)

| Regra | Superfície | Comportamento da Guarda na UI |
| --- | --- | --- |
| `BR-001` | `WS-001.RiskDrawer + ApproveAction` | Quando `net_total > available_credit` e o perfil ativo não é `MANAGER`, desabilita o botão `Aprovar Pedido` e informa claramente que o pedido exige aprovação gerencial. |
| `BR-002` | `WS-001.OverdueAlert + RiskDrawer` | Quando `max_overdue_days > 15`, exige preenchimento de justificativa financeira com ao menos 10 caracteres antes de habilitar `Aprovar Pedido`. |
| `SH-001` | `WS-001.MarginBreakdownPanel` | Margem líquida exibida somente para leitura, recalculada instantaneamente sempre que o desconto do pedido é ajustado. |

---

## 3. Orçamento KLM-GOMS (`TASK-001`)

- **Baseline legado (`SCR-001` → `SCR-006` + Excel):** `29.78s` | `6` trocas de tela | `5` homings (`H`) | `11` apontamentos (`P`).
- **Workspace alvo (`WS-001` — mouse + teclado natural):** `11.07s` | `0` trocas de tela | `2` homings (`H`) | `4` apontamentos (`P`).
- **Ganho líquido:** **-62.83%** no tempo operacional por pedido e **-100%** nas trocas de tela.
- **Protótipo multi-view de referência:** `prototype/index.html`.
