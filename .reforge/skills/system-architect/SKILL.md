---
name: system-architect
description: Fase 2 (Reimaginacao To-Be) — Consolida curadoria de regras (5 vereditos + intended-divergence-log.md), arquitetura alvo, modelo de dados tipado (target-data-model.yaml com integridade referencial e 100% de linhagem coluna-a-coluna), contratos OpenAPI/RBAC/erros/eventos e DAG completo de fatias (thin-slices.yaml com 000-foundation ate NNN).
---

# `system-architect` — Curadoria de Valor, Dados, Contratos e Arquitetura Alvo (Fase 2)

> Herda todos os guardrails globais de `reforge-orchestrator`. Executa somente após aprovação explícita do **Gate 1** em `.reforge/state.json`.

## 1. Entradas

1. `.reforge/discovery/rule-ledger.yaml` (`rules`, `calculations`, `state_machines`, `actors_and_roles`, `integrations`).
2. `.reforge/discovery/data-catalog.yaml` (todas as tabelas, colunas, tipos SQL, precisões, FKs e índices do legado).
3. `.reforge/discovery/context-and-flows.md` (Event Storming, Read Models, Briefing de UX e **Stack Alvo**).

---

## 2. Saídas Exatas

1. **`.reforge/reimagine/rule-decisions.yaml`** (`schemas/rule-decisions.schema.json`):
   - Mapeamento 1:1 de cada `BR-*` e `SH-*` para um dos 5 vereditos: `PRESERVE`, `EVOLVE`, `AUTOMATE`, `ABSORB_SHADOW`, `RETIRE`.
   - `EVOLVE`, `AUTOMATE` e `ABSORB_SHADOW` exigem `intended_divergence_id: DIV-NNN`.
   - Todo `RETIRE` exige `rationale` sólido e aprovação humana explícita (`approved_by`).
2. **`.reforge/reimagine/intended-divergence-log.md`**:
   - Uma seção `## DIV-NNN — <título>` para cada `DIV-*` referenciado em `rule-decisions.yaml` ou `target-data-model.yaml`, contendo origem legada, comportamento antigo vs. novo, justificativa e gate de aprovação.
3. **`.reforge/reimagine/target-architecture.md`**:
   - Paradigma alvo, *Bounded Contexts*, fronteiras de módulos, estratégia de autenticação/RBAC (a partir de `actors_and_roles`), estratégia transacional/outbox e mapeamento explícito da **Stack Alvo** informada no Gate 1.
4. **`.reforge/reimagine/target-data-model.yaml`** (`schemas/target-data-model.schema.json`):
   - `tables[]`: tabelas normalizadas em `snake_case`, 100% tipadas (`logical_type`, `sql_type`, `length`/`precision`/`scale`, `nullable`, `primary_key`, `foreign_keys`, `unique_constraints`, `check_constraints`, `indexes`);
   - **Integridade referencial fechada:** toda FK deve apontar para tabela e coluna existentes em `tables[]` (exceto quando marcada com `external_boundary: true`), e toda coluna de `primary_key`, `unique_constraints` e `indexes` deve existir em `columns[]`;
   - `views_and_projections[]`: views SQL ou projeções de leitura que alimentam os *Read Models* da UX;
   - `column_lineage[]`: fecha **100% de todas as tabelas e colunas de `discovery/data-catalog.yaml`** (`MAP_DIRECT`, `TRANSFORM`, `MERGE_SPLIT`, `PROJECTION_ONLY`, `RETIRE_DATA` com `approved_by`, além de `NEW_FIELD`), sem redução silenciosa de tamanho/precisão (toda redução exige `intended_divergence_id: DIV-NNN`);
   - `seed_datasets[]`: dados iniciais determinísticos (perfis RBAC, catálogos e massa de validação).
5. **`.reforge/reimagine/thin-slices.yaml`** (`schemas/thin-slices.schema.json`):
   - `target_stack`: stack alvo escolhida (`profile`, `backend`, `frontend`, `database`, `test_framework`);
   - Fatia obrigatória **`000-foundation`** (`order: 0`, `kind: foundation`, `delivery_scope: foundation`, `dependencies: []`) entregando bootstrap de projeto, schema/migrations base, auth/RBAC e observabilidade;
   - DAG ordenado **`001..NNN`** (sem ciclos!) cobrindo **100%** de: regras ativas (UI **e** backend), `workspace_ids`, `owned_tables` (todas as tabelas de `target-data-model.yaml`) e `state_transitions`.
6. **`.reforge/reimagine/contracts/`**:
   - `<slice-id>.openapi.yaml` (contratos REST/HTTP com `components.securitySchemes` e escopos/roles RBAC por operação);
   - `domain-errors.yaml` (catálogo canônico de códigos `ERR_*`, HTTP status e invariantes violadas);
   - `events.schema.json` (contratos dos eventos de domínio e outbox).

---

## 3. Exemplos Mínimos Aderentes aos Schemas v2

### `reimagine/target-data-model.yaml`
```yaml
version: 1
project: order-release-legacy
sql_dialect: postgresql
tables:
  - name: customers
    bounded_context: credit-control
    columns:
      - name: id
        logical_type: uuid
        sql_type: UUID
        nullable: false
      - name: credit_limit
        logical_type: decimal
        sql_type: NUMERIC(14,2)
        precision: 14
        scale: 2
        nullable: false
    primary_key: ["id"]
    indexes:
      - name: idx_customers_credit_limit
        columns: ["credit_limit"]
  - name: orders
    bounded_context: order-release
    columns:
      - name: id
        logical_type: uuid
        sql_type: UUID
        nullable: false
      - name: customer_id
        logical_type: uuid
        sql_type: UUID
        nullable: false
      - name: status
        logical_type: enum
        sql_type: VARCHAR(32)
        length: 32
        nullable: false
        allowed_values: ["DRAFT", "PENDING_RELEASE", "APPROVED", "REJECTED"]
      - name: net_total
        logical_type: decimal
        sql_type: NUMERIC(14,2)
        precision: 14
        scale: 2
        nullable: false
    primary_key: ["id"]
    foreign_keys:
      - name: fk_orders_customer
        columns: ["customer_id"]
        ref_table: customers
        ref_columns: ["id"]
        on_delete: RESTRICT
column_lineage:
  - legacy_table: TB_PEDIDO
    legacy_column: VLR_LIQUIDO
    verdict: MAP_DIRECT
    target_table: orders
    target_column: net_total
    rationale: Preserva valor liquido com mesma precisao NUMERIC(14,2).
seed_datasets:
  - table: customers
    description: Massa inicial de validacao
    rows:
      - id: "00000000-0000-0000-0000-000000000001"
        credit_limit: 50000.00
```

### `reimagine/thin-slices.yaml`
```yaml
version: 1
project: order-release-legacy
target_stack:
  profile: fastapi-react-postgres
  backend: Python 3.11 + FastAPI
  frontend: React + TypeScript
  database: PostgreSQL 16
  test_framework: pytest + Playwright
slices:
  - id: 000-foundation
    order: 0
    kind: foundation
    title: Fundacao da aplicacao, banco base e autenticacao RBAC
    bounded_context: platform
    delivery_scope: foundation
    dependencies: []
    rule_ids: []
    owned_tables: ["customers"]
    definition_of_done:
      - "Migrations de schema.sql aplicadas com sucesso e seeds carregados."
      - "Autenticacao e middlewares de RBAC ativos e testados."
  - id: 001-order-release
    order: 1
    kind: feature
    title: Liberacao de pedidos com credito e margem
    bounded_context: order-release
    delivery_scope: full_stack
    dependencies: ["000-foundation"]
    workspace_ids: ["WS-001"]
    replaces_legacy_screens: ["SCR-001", "SCR-003"]
    rule_ids: ["BR-001", "SH-001"]
    intended_divergence_ids: ["DIV-001"]
    owned_tables: ["orders"]
    state_transitions: ["Order: PENDING_RELEASE -> APPROVED"]
    contracts: ["reimagine/contracts/001-order-release.openapi.yaml"]
    definition_of_done:
      - "100% dos cenarios de paridade de 001-order-release verdes."
```

---

## 4. Validação Obrigatória

Execute após coordenar os `workspace_ids` com o `ux-reimaginer`:
```bash
codesteer-reforge check --phase reimagine --repo .
```
Corrija qualquer erro de integridade referencial, linhagem de colunas ou cobertura de fatias antes de avançar para a Fase 3.
