# Modelo de Dados da Fatia — `001-order-release`

Recorte exato das tabelas e projeções necessárias para entregar o workspace `WS-001` e as regras `BR-001`, `BR-002` e `SH-001`.

## 1. Tabelas Transacionais

- **`orders`**: `id`, `order_number`, `customer_id`, `status`, `gross_total`, `discount_pct`, `net_total`, `cost_total`, `freight`, `commission`, `net_margin_pct`, `requires_financial_override`, `financial_override_reason`, `approved_by_user_id`, `approved_by_role`, `approved_at`, `version`.
- **`order_items`**: `id`, `order_id`, `sku`, `description`, `quantity`, `unit_price`, `unit_cost`, `stock_available`.
- **`domain_outbox`**: `id`, `event_type` (`OrderApproved`), `aggregate_id`, `payload_json`, `created_at`, `published_at`.

## 2. Projeções de Leitura

- **`customers_credit_projection`**: `customer_id`, `name`, `document`, `credit_limit`, `credit_used`, `available_credit`, `max_overdue_days`.
- **`receivables_overdue_projection`**: `id`, `customer_id`, `document_number`, `due_date`, `overdue_days`, `amount`.

## 3. Restrições de Integridade em Banco

1. `CHECK (status IN ('PENDING_RELEASE', 'APPROVED', 'REJECTED'))`.
2. `CHECK (discount_pct >= 0 AND discount_pct <= 40)`.
3. `CHECK (net_total > 0)` garantindo denominador não-zero na fórmula `SH-001`.
4. Índice composto em `orders (status, created_at)` para carregamento sub-100ms da fila do `WS-001`.
