# Brief da Fatia — `001-order-release`

- **Projeto Legado de Origem:** `legacy-b2b-erp`
- **Slug da Fatia:** `001-order-release`
- **Track Sugerida no CodeSteer Squad AI:** `FEATURE`
- **Workspace Consolidado:** `WS-001 — Workspace de Liberação de Pedidos`
- **Telas Legadas Aposentadas (`6 → 1`):** `SCR-001`, `SCR-002`, `SCR-003`, `SCR-004`, `SCR-005`, `SCR-006`
- **Shadow IT Absorvido:** `SH-001` (Planilha paralela de margem líquida)

---

## 1. Contexto e *Job-to-be-Done* (JTBD)

> *"Quando um pedido B2B entra na fila de liberação, quero enxergar em uma única superfície o limite disponível do cliente, títulos vencidos, estoque dos itens e a margem líquida real (mesmo após ajustar desconto), para aprovar ou bloquear o pedido pelo teclado em poucos segundos sem trocar de tela nem abrir o Excel."*

No legado, a tarefa `TASK-001` consumia **29.78s**, **6 trocas de tela/modal**, **5 alternâncias teclado↔mouse** e exportação manual para planilha Excel (`SH-001`). O workspace `WS-001` reduz esse fluxo para **5.42s (-81.8%)** com **0 trocas de tela**.

---

## 2. Escopo da Fatia

### Dentro do Escopo (In)
- API de Read Model unificado (`GET /api/v1/order-release/queue`) agregando pedido, itens/estoque, crédito disponível, títulos vencidos e margem líquida (`SH-001`).
- Comando de edição inline de desconto (`PATCH /api/v1/orders/{id}/discount`) com recálculo imediato de `net_margin_pct`.
- Comando de aprovação (`POST /api/v1/orders/{id}/approve`) com guardas autoritativas `BR-001` (alçada `MANAGER`), `BR-002` (override financeiro para atraso > 15 dias) e publicação aditiva de `OrderApproved`.
- Interface `WS-001` sob Postura Soberana (`compact`/`comfortable`, Roving Tabindex, atalhos `F2`, `Ctrl+Enter`, `Ctrl+K`/`Alt+K`, `Ctrl+F`, `?`, Drawer de títulos vencidos).
- Cobertura 100% de `acceptance.feature` e `characterization-cases.yaml`.

### Fora do Escopo (Out)
- Emissão fiscal / XML de NF-e (permanece no contexto *downstream* `BillingDispatch` consumindo `OrderApproved`).
- Regras de cadastro de clientes ou renegociação de títulos vencidos.
- Popups triplos de confirmação legados (`BR-003` — oficialmente `RETIRE`).

---

## 3. Critérios de Aceite (Gate 3)

1. Todos os cenários de `acceptance.feature` (`@outcome-parity`, `@invariant`, `@intended-divergence`, `@keyboard-ergonomics`) verdes na suíte automatizada.
2. Todos os casos de fronteira em `characterization-cases.yaml` verdes na camada de domínio.
3. Conformidade visual e ergonômica com `workspace-spec.md` e `prototype/index.html` aprovados no Gate 2.
