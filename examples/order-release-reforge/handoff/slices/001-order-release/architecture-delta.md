# Delta Arquitetural da Fatia — `001-order-release`

## 1. Bounded Context e Fronteiras

- **Contexto:** `OrderRelease` (Monólito Modular com Read Model dedicado).
- **Dependências de Leitura:** projeções locais `customers_credit_projection` e `receivables_overdue_projection`.
- **Evento Publicado (*Downstream*):** `OrderApproved` (contrato estritamente retrocompatível com `BillingDispatch`, adicionando `netMarginPct` e `financialOverrideReason` de modo aditivo).

---

## 2. Componentes da Fatia

1. **Domínio Puro (`domain/order_approval.py` ou equivalente na stack alvo):**
   - `calculate_net_margin(net_total, cost_total, freight, commission) -> Decimal` (`SH-001`, arredondamento `ROUND_HALF_UP` para 2 casas).
   - `OrderApprovalPolicy.evaluate(order, customer_credit, actor_role, override_reason)` implementando `INV-001` (`BR-001`) e `INV-002` (`BR-002`) independentemente da UI.
2. **Camada de Aplicação / API (`api/order_release`):**
   - `GET /api/v1/order-release/queue` — retorna lista ordenada de pedidos pendentes + Read Model completo (`risk`, `margin`, `items`, `overdue_invoices`, `guards`).
   - `PATCH /api/v1/orders/{id}/discount` — valida intervalo `[0, 40]`, persiste desconto e devolve novo cálculo `SH-001` + reavaliação de `BR-001`.
   - `POST /api/v1/orders/{id}/approve` — executa transação atômica com controle de concorrência otimista (`version`), congela `net_margin_pct` e publica `OrderApproved` via *Transactional Outbox*.
3. **Camada de Apresentação (`WS-001`):**
   - Implementa `workspace-spec.md` e segue fielmente a ergonomia validada no protótipo `prototype/index.html`.

---

## 3. Mapeamento de Erros de Domínio → HTTP

| Erro de Domínio | HTTP Status | Regra | Causa |
| --- | :---: | :---: | --- |
| `ERR_MANAGER_APPROVAL_REQUIRED` | `403` | `BR-001` | `net_total > available_credit` e `actor.role != 'MANAGER'` |
| `ERR_FINANCIAL_OVERRIDE_REQUIRED` | `422` | `BR-002` | `max_overdue_days > 15` e justificativa vazia ou < 10 caracteres |
| `ERR_INVALID_ORDER_STATE` | `409` | `INV-001` | Pedido já aprovado ou rejeitado (ou conflito de `version`) |
| `ERR_INVALID_DISCOUNT_RANGE` | `422` | `SH-001` | Desconto fora do intervalo `[0.00, 40.00]` |
