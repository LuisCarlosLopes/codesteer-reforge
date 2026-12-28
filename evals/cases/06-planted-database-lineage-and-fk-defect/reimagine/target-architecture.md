# Arquitetura Alvo — Central de Liberação de Pedidos (`legacy-b2b-erp`)

## 1. Stack Alvo e Estilo Arquitetural

- **Stack alvo:** Python 3.11+ (`FastAPI` + `SQLAlchemy` + `Pydantic`), frontend `React 19 + TypeScript + Vite`, banco de dados `PostgreSQL 16`, testes com `pytest`, `Vitest` e `Playwright`.
- **Estilo arquitetural:** **Monólito Modular com CQRS leve (Read Model dedicado por Workspace)** e separação estrita entre **Domínio Puro** (sem dependências de UI ou framework web) e **Camada de Apresentação**.
- **Bounded Contexts:**
  - `foundation`: autenticação JWT (`BearerAuth`), controle de acesso RBAC (`ANALYST`, `MANAGER`), cadastro de usuários (`users`) e mensageria transacional (`domain_outbox`).
  - `credit_risk`: gestão de limites de crédito (`customers`), títulos a receber (`receivables`) e projeções de leitura (`customers_credit_projection`, `receivables_overdue_projection`).
  - `order_release`: agregado `Order` (`orders`, `order_items`), motor determinístico de precificação/margem (`CALC-001`, `CALC-002`, `CALC-003`), política de aprovação (`OrderApprovalPolicy`) e máquina de estados (`PENDING_RELEASE -> APPROVED | REJECTED`).
- **Eliminação de *Smart UI*:** toda lógica antes dispersa em `src/ui/ReleaseModal.tsx`, `src/orders/approval.ts`, `db/procedures/sp_check_overdue.sql` e na planilha Excel (`SH-001`) passa a residir exclusivamente na camada de domínio com validação autoritativa na API.

---

## 2. Fluxo de Comandos, Read Model e Outbox Transacional

```mermaid
flowchart LR
    UI["WS-001 App Shell Multi-View"] --> Q["GET /api/v1/order-release/queue"]
    UI --> C1["PATCH /api/v1/orders/{orderId}/discount"]
    UI --> C2["POST /api/v1/orders/{orderId}/approve"]
    UI --> C3["POST /api/v1/orders/{orderId}/reject"]
    C2 --> DOM["OrderApprovalPolicy (BR-001, BR-002, SH-001)"]
    C3 --> DOM
    DOM -->|Valido| DB["PostgreSQL (orders + domain_outbox em transacao atomica)"]
    DB --> EVT["Outbox Relay -> Evento OrderApproved (INT-001)"]
    DOM -->|Violacao| ERR["403 / 409 / 422 DomainError"]
```

---

## 3. Autenticação, RBAC e Defesa em Profundidade (`state_guard`)

1. **Autenticação e RBAC (`BearerAuth`):**
   - Todos os endpoints `/api/v1/*` exigem token Bearer válido contendo `user_id` e `role` (`ANALYST` ou `MANAGER`).
   - Permissões granulares mapeadas a partir de `discovery/rule-ledger.yaml` (`actors_and_roles`) e exportadas em `blueprint/shared-contracts/auth-rbac.yaml`.
2. **Camada de Domínio (Autoritativa):**
   - `Order.update_discount(discount_pct, expected_version)` exige `status == PENDING_RELEASE`, `0 <= discount_pct <= 40` e controle otimista (`version == expected_version`), recalculando `net_total` (`CALC-001`), `commission` (`CALC-002`) e `net_margin_pct` (`CALC-003`) com arredondamento `HALF_UP` (2 casas decimais).
   - `Order.approve(actor, financial_override_reason, expected_version)` valida deterministicamente:
     - `status == PENDING_RELEASE` (caso contrário `409 ERR_INVALID_ORDER_STATE`);
     - `version == expected_version` (caso contrário `409 ERR_OPTIMISTIC_LOCK_CONFLICT`);
     - `BR-001`: se `net_total > customer.available_credit` e `actor.role != 'MANAGER'` → `403 ERR_MANAGER_APPROVAL_REQUIRED`;
     - `BR-002`: se `customer.max_overdue_days > 15` e `length(trim(financial_override_reason)) < 10` → `422 ERR_FINANCIAL_OVERRIDE_REQUIRED`.
     - Congela o snapshot de `net_margin_pct` (`SH-001`) e insere o evento `OrderApproved` em `domain_outbox` na mesma transação ACID.
   - `Order.reject(actor, rejection_reason, expected_version)` valida `status == PENDING_RELEASE`, `version == expected_version` e `length(trim(rejection_reason)) >= 10` (caso contrário `422 ERR_REJECTION_REASON_REQUIRED`).
3. **Camada de UI (`WS-001`):**
   - Recebe `guards` pré-calculados no Read Model (`requires_manager_role`, `requires_financial_override`, `can_approve`) para orientar o operador imediatamente sem substituir a autoridade da API.

---

## 4. Compatibilidade *Downstream* (Lei de Hyrum) e Outbox

- O evento `OrderApproved` (`INT-001`) é gravado atomicamente em `domain_outbox` com contrato formal em `reimagine/contracts/events.schema.json`, preservando todos os campos esperados pelo faturamento legado (`order_id`, `order_number`, `customer_id`, `approved_by_user_id`, `approved_by_role`, `approved_at`, `net_total`) e adicionando `net_margin_pct`, `requires_financial_override` e `financial_override_reason` de forma estritamente aditiva.
