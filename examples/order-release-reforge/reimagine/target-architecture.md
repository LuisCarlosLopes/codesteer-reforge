# Arquitetura Alvo — Módulo de Liberação de Pedidos (`legacy-b2b-erp`)

## 1. Paradigma e Estilo Arquitetural

- **Estilo escolhido:** **Monólito Modular com CQRS leve (Read Model dedicado por Workspace)** e separação estrita entre **Domínio Puro** (sem dependências de UI/framework) e **Camada de Apresentação**.
- **Bounded Context:** `OrderRelease` (consome projeções de `CreditRisk` e `CatalogPricing`, publica eventos de domínio para `BillingDispatch`).
- **Eliminação de *Smart UI*:** toda lógica antes espalhada em `src/ui/ReleaseModal.tsx`, `src/orders/approval.ts` e `db/procedures/sp_check_overdue.sql` migra para o serviço de domínio `OrderApprovalPolicy` + máquina de estados explícita no agregado `Order`.

---

## 2. Fluxo de Comandos, Read Model e Eventos

```mermaid
flowchart LR
    UI["WS-001 Workspace UI - Keyboard-First"] --> Q["GET /api/v1/order-release/queue - Read Model Unificado"]
    UI --> C1["PATCH /api/v1/orders/{id}/discount - Recalcula SH-001"]
    UI --> C2["POST /api/v1/orders/{id}/approve - Comando ApproveOrder"]
    C2 --> DOM["OrderApprovalPolicy - Guardas BR-001 e BR-002"]
    DOM -->|Valido| DB["PostgreSQL - Transacao Atomica + Snapshot Margem"]
    DB --> EVT["Evento OrderApproved - Consumido por BillingDispatch"]
    DOM -->|Violacao| ERR["403 ERR_MANAGER_APPROVAL_REQUIRED / 422 ERR_FINANCIAL_OVERRIDE_REQUIRED"]
```

---

## 3. Defesa em Profundidade contra Transições Ilegais (`state_guard`)

1. **Camada de Domínio (Autoritativa):**
   - `Order.approve(actor, financialOverrideReason)` valida deterministicamente:
     - `status == PENDING_RELEASE` (caso contrário `409 Conflict` / `ERR_INVALID_ORDER_STATE`);
     - `BR-001`: se `netTotal > customer.availableCredit` e `actor.role != MANAGER` → rejeita com `403 Forbidden` (`ERR_MANAGER_APPROVAL_REQUIRED`);
     - `BR-002`: se `customer.maxOverdueDays > 15` e `financialOverrideReason.trim().length < 10` → rejeita com `422 Unprocessable Entity` (`ERR_FINANCIAL_OVERRIDE_REQUIRED`).
   - Calcula e congela o snapshot de margem líquida (`SH-001`) no momento da aprovação.
2. **Camada de UI (`WS-001`):**
   - Recebe `guardEvaluation` pré-calculado no Read Model (`canApprove`, `requiresManagerRole`, `requiresFinancialOverride`) para feedback imediato sem round-trip desnecessário.

---

## 4. Compatibilidade *Downstream* (Lei de Hyrum)

- O evento `OrderApproved` preserva todos os campos consumidos pelo sistema de faturamento legado (`orderId`, `customerId`, `approvedBy`, `approvedByRole`, `approvedAt`, `netTotal`) e adiciona `netMarginPct` e `financialOverrideReason` de forma estritamente aditiva (zero quebra de contrato *downstream*).
