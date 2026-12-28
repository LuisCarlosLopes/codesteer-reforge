# Registro de Divergências Intencionais (*Intended Divergence Log*)

Este documento registra todas as evoluções, automações e absorções de *Shadow IT* deliberadamente aprovadas durante a modernização do módulo de **Liberação de Pedidos B2B** (`legacy-b2b-erp`). O `parity-architect` e o `chesterton-sentinel` utilizam este registro para distinguir melhorias aprovadas de regressões silenciosas.

---

## DIV-001 — Exibição Inline de Inadimplência (> 15 dias) com Slide-Over Drawer

- **Status:** Aprovado (`human_gate_1`)
- **Regra de Origem:** `BR-002` (`db/procedures/sp_check_overdue.sql:12-39`)
- **Telas Legadas Afetadas:** `SCR-003`, `SCR-005`
- **Veredito:** `EVOLVE`
- **Comportamento Legado (As-Is):**
  - O operador precisava sair da tela de pedidos, abrir `SCR-003` (Consulta de Títulos), verificar manualmente se havia título vencido há mais de 15 dias e retornar para `SCR-005` para descobrir o bloqueio somente após submeter a liberação.
- **Comportamento Alvo Aprovado (To-Be):**
  - A regra de bloqueio acima de 15 dias permanece **intacta** no domínio e na UI (`customer.max_overdue_days > 15` exige justificativa financeira obrigatória com no mínimo 10 caracteres).
  - Contudo, o resumo de inadimplência é exibido **em tempo real** na fila de pedidos e o detalhamento dos títulos vencidos abre em um **Slide-Over Drawer** no próprio `WS-001`, sem trocar de tela ou perder contexto.
- **Motivo de Negócio / Usabilidade:**
  - Elimina trocas de tela por pedido e antecipa a visibilidade do risco antes da ação de aprovar, mantendo o controle financeiro intacto.
- **Aprovação Humana:** Aprovado no **Gate 1** por Gerência Comercial & Financeiro (`human_gate_1`).

---

## DIV-002 — Absorção Nativa da Planilha de Margem Líquida (`SH-001`)

- **Status:** Aprovado (`human_gate_1`)
- **Regra de Origem:** `SH-001` (`interview:operacao-comercial`)
- **Telas Legadas Afetadas:** `SCR-001`, `SCR-004`
- **Veredito:** `ABSORB_SHADOW`
- **Comportamento Legado (As-Is):**
  - O sistema legado não calculava margem líquida descontando frete e comissão. O analista exportava os itens de `SCR-004` para uma planilha Excel externa a cada pedido com desconto antes de liberar.
- **Comportamento Alvo Aprovado (To-Be):**
  - O **Read Model** do `WS-001` e a camada de domínio passam a calcular e exibir nativamente o total líquido (`CALC-001`), a comissão (`CALC-002`) e a margem líquida (`CALC-003`) em tempo real usando a fórmula exata da planilha de referência:
    `net_margin_pct = round(((net_total - cost_total - freight - commission) / net_total) * 100, 2)`
  - Ao ajustar o desconto diretamente no painel lateral de decisão do pedido, a margem líquida recalcula instantaneamente e o valor final é congelado no snapshot auditável da tabela `orders` no momento da aprovação.
- **Motivo de Negócio / Usabilidade:**
  - Elimina *Shadow IT*, evita erros de cópia/cola no Excel e garante rastreabilidade auditável da margem no momento exato da liberação.
- **Aprovação Humana:** Aprovado no **Gate 1** por Diretoria Comercial & Controladoria (`human_gate_1`).
