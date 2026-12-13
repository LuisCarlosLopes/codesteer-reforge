# Modelo de Dados Alvo — Liberação de Pedidos (`OrderRelease`)

## 1. Entidades Persistidas (Escrita)

### `orders`
| Coluna | Tipo | Restrições | Descrição |
| --- | --- | --- | --- |
| `id` | `UUID` | `PK` | Identificador interno do pedido |
| `order_number` | `VARCHAR(32)` | `UNIQUE NOT NULL` | Número comercial legível (ex.: `PED-2026-1042`) |
| `customer_id` | `UUID` | `FK -> customers.id NOT NULL` | Cliente comprador |
| `status` | `VARCHAR(24)` | `NOT NULL CHECK (status IN ('PENDING_RELEASE','APPROVED','REJECTED'))` | Estado na máquina de estados |
| `gross_total` | `NUMERIC(14,2)` | `NOT NULL CHECK (gross_total > 0)` | Total bruto dos itens |
| `discount_pct` | `NUMERIC(5,2)` | `NOT NULL DEFAULT 0 CHECK (discount_pct >= 0 AND discount_pct <= 40)` | Percentual de desconto comercial |
| `net_total` | `NUMERIC(14,2)` | `NOT NULL CHECK (net_total > 0)` | Total líquido após desconto |
| `cost_total` | `NUMERIC(14,2)` | `NOT NULL CHECK (cost_total >= 0)` | Custo total das mercadorias |
| `freight` | `NUMERIC(14,2)` | `NOT NULL CHECK (freight >= 0)` | Custo de frete alocado |
| `commission` | `NUMERIC(14,2)` | `NOT NULL CHECK (commission >= 0)` | Comissão comercial calculada |
| `net_margin_pct` | `NUMERIC(6,2)` | `NOT NULL` | Margem líquida calculada (`SH-001`) |
| `requires_financial_override` | `BOOLEAN` | `NOT NULL DEFAULT FALSE` | Flag derivada de `BR-002` |
| `financial_override_reason` | `TEXT` | `NULL` | Justificativa obrigatória quando `max_overdue_days > 15` |
| `approved_by_user_id` | `UUID` | `NULL` | Usuário que aprovou |
| `approved_by_role` | `VARCHAR(24)` | `NULL` | Papel no momento da aprovação (`ANALYST` ou `MANAGER`) |
| `approved_at` | `TIMESTAMPTZ` | `NULL` | Timestamp UTC da aprovação |
| `version` | `INTEGER` | `NOT NULL DEFAULT 1` | Controle de concorrência otimista |

### `order_items`
| Coluna | Tipo | Restrições | Descrição |
| --- | --- | --- | --- |
| `id` | `UUID` | `PK` | Identificador do item |
| `order_id` | `UUID` | `FK -> orders.id NOT NULL` | Pedido dono do item |
| `sku` | `VARCHAR(40)` | `NOT NULL` | Código do produto |
| `description` | `VARCHAR(180)` | `NOT NULL` | Descrição comercial |
| `quantity` | `INTEGER` | `NOT NULL CHECK (quantity > 0)` | Quantidade solicitada |
| `unit_price` | `NUMERIC(14,2)` | `NOT NULL` | Preço unitário bruto |
| `unit_cost` | `NUMERIC(14,2)` | `NOT NULL` | Custo unitário |
| `stock_available` | `INTEGER` | `NOT NULL` | Saldo de estoque projetado |

### `receivables_overdue_projection` (Read Projection de `CreditRisk`)
| Coluna | Tipo | Restrições | Descrição |
| --- | --- | --- | --- |
| `id` | `UUID` | `PK` | Identificador da duplicata |
| `customer_id` | `UUID` | `INDEX NOT NULL` | Cliente |
| `document_number` | `VARCHAR(40)` | `NOT NULL` | Número da duplicata/boleto |
| `due_date` | `DATE` | `NOT NULL` | Data de vencimento |
| `overdue_days` | `INTEGER` | `NOT NULL CHECK (overdue_days >= 0)` | Dias em atraso |
| `amount` | `NUMERIC(14,2)` | `NOT NULL` | Valor em aberto |

---

## 2. Read Model Unificado (`OrderReleaseQueueReadModel`)

Projeção única servida ao `WS-001` eliminando os 6 round-trips do legado:
- Dados do pedido + itens + estoque (`SCR-001`, `SCR-004`);
- Limite disponível e exposição do cliente (`SCR-002`);
- Resumo de inadimplência (`max_overdue_days`, `overdue_count`, `overdue_total`) + lista de títulos para o Slide-Over Drawer (`SCR-003`, `DIV-001`);
- Breakdown de margem líquida em tempo real (`SH-001`, `DIV-002`);
- Avaliação de guardas (`requires_manager_role`, `requires_financial_override`).
