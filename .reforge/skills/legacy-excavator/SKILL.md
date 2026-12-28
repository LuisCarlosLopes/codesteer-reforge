---
name: legacy-excavator
description: Fase 1 (Discovery As-Is) — Consolida mapeamento estrutural e escavacao de regras, formulas, maquinas de estado, RBAC, integracoes e catalogo estatico de banco de dados (SQL/DDL/migrations/ORM) em discovery/rule-ledger.yaml, discovery/data-catalog.yaml e discovery/system-overview.md.
---

# `legacy-excavator` — Escavador de Domínio, Regras e Dados Legados (Fase 1)

> Herda todos os guardrails globais de `reforge-orchestrator` (imutabilidade do legado `P3`, 3 fontes locais sem profiling/APM em produção `P2`, agnosticismo de modelo/harness e leitura neutra sob orçamento de 32 KiB). Projetada para rodar como subagente isolado por módulo.

## 1. Entradas

Consuma primeiro a extração determinística já gravada por `codesteer-reforge init --repo . --write-inventory`:
1. `.reforge/discovery/legacy-screens.yaml` — telas, formulários e bindings de UI detectados pelo `SourceAdapter`.
2. `.reforge/discovery/data-catalog.yaml` — rascunho estático de tabelas, colunas, FKs, índices, views, procedures e SQL embutido.
3. `.reforge/discovery/surface.json` — mapa estrutural de módulos, entry points e binários ilegíveis (quando presentes).
4. Consultas de leitura: use `codesteer-reforge inspect . --view <summary|screens|data|unknowns>` e leitura cirúrgica dos trechos relevantes. Se **CodeSteer Atlas MCP** estiver ativo, use `atlas_brief`, `atlas_graph`, `atlas_search`, `atlas_context` e `atlas_expand` como acelerador opcional.

---

## 2. Saídas Exatas

1. **`.reforge/discovery/rule-ledger.yaml`** — aderente 100% a `schemas/rule-ledger.schema.json`:
   - `rules[]` (`BR-NNN`): regras de negócio, validações de *Smart UI*, travas de permissão, regras de triggers/procedures e invariantes, com escala única `confidence: CONFIRMED | INFERRED | GAP`;
   - `calculations[]` (`CALC-NNN`): fórmulas intermediárias e políticas explícitas de arredondamento (`HALF_UP`, `HALF_EVEN`, `FLOOR`, `CEIL`, `NONE`, `decimal_places`);
   - `state_machines[]`: entidades, `state_field`, `initial_state`, `states[]` e `transitions[]` (`from`, `to`, `command`, `allowed_roles`, `guard`, `rule_ids`);
   - `actors_and_roles[]`: perfis de acesso e permissões observados no código/DDL;
   - `integrations[]` (`INT-NNN`): integrações inbound/outbound, eventos, arquivos batch e jobs.
2. **`.reforge/discovery/data-catalog.yaml`** — enriquecido e 100% aderente a `schemas/data-catalog.schema.json`:
   - Confirmar tipos SQL exatos (`raw_type`, `canonical_type`, `length`, `precision`, `scale`, `nullable`, `default`), `primary_key`, `foreign_keys`, `unique_constraints`, `check_constraints`, `indexes`, `views`, `programmables` e `embedded_queries`.
3. **`.reforge/discovery/system-overview.md`** — resumo conciso (em Português) dos módulos, fluxos principais, acoplamentos de *Smart UI*, hotspots de banco e lista objetiva de lacunas `INFERRED` / `GAP` para pautar o `context-interviewer`.

---

## 3. Protocolo Passo a Passo

1. **Ler a superfície determinística:** inspecione `surface.json`, `legacy-screens.yaml` e o rascunho de `data-catalog.yaml` antes de abrir arquivos-fonte.
2. **Escavar código, UI e banco estático por módulo:**
   - Rastreie eventos de formulário (`OnExit`, `OnBlur`, `Click`, `Submit`), serviços de domínio, triggers/procedures SQL, migrations e modelos ORM.
   - Para cada regra encontrada, cite `origin.location` exato (`caminho/arquivo:linha`) quando `confidence: CONFIRMED`.
   - Use `confidence: INFERRED` para comportamento deduzido indiretamente e `confidence: GAP` para regras inacessíveis (ex.: binário compilado sem fonte, regra externa não documentada).
3. **Capturar cálculos, estados e RBAC sem omissões:**
   - Toda fórmula de margem, imposto, desconto, juros ou saldo entra em `calculations[]` com `rounding_mode` e `decimal_places`.
   - Toda coluna de status entra em `state_machines[]` com todas as transições válidas e comandos responsáveis (evitando estados órfãos).
   - Todo perfil de usuário/alçada entra em `actors_and_roles[]`.
4. **Enriquecer `data-catalog.yaml`:** preencha descrições funcionais, FKs implícitas descobertas em joins/ORM (`confidence: INFERRED`) e precisão numérica observada.

---

## 4. Exemplo Mínimo Válido (`discovery/rule-ledger.yaml`)

```yaml
version: 1
project: order-release-legacy
rules:
  - id: BR-001
    domain: credit-control
    title: Bloquear liberacao de pedido acima do credito disponivel
    statement: Pedido so pode ser liberado se net_total <= available_credit ou houver aprovacao de MANAGER.
    confidence: CONFIRMED
    ui_impact: true
    origin:
      source: code
      location: src/services/credit.py:42
      legacy_screens: ["SCR-001", "SCR-003"]
    invariants:
      - "order.status == 'APPROVED' => order.net_total <= customer.available_credit or approval.role == 'MANAGER'"
calculations:
  - id: CALC-001
    rule_id: BR-001
    name: Credito disponivel do cliente
    formula: credit_limit - open_receivables
    inputs: ["credit_limit", "open_receivables"]
    output_field: available_credit
    rounding_mode: HALF_UP
    decimal_places: 2
    origin_location: src/services/credit.py:18
state_machines:
  - entity: Order
    state_field: status
    initial_state: DRAFT
    states: ["DRAFT", "PENDING_RELEASE", "APPROVED", "REJECTED"]
    transitions:
      - from: PENDING_RELEASE
        to: APPROVED
        command: ApproveOrder
        allowed_roles: ["ANALYST", "MANAGER"]
        guard: "net_total <= available_credit or actor.role == 'MANAGER'"
        rule_ids: ["BR-001"]
actors_and_roles:
  - role: MANAGER
    display_name: Gerente Comercial
    permissions: ["order:approve_override", "order:view"]
integrations:
  - id: INT-001
    name: Faturamento ERP
    direction: outbound
    protocol: event_outbox
    contract_summary: Publica OrderApproved apos liberacao confirmada.
    payload_fields: ["order_id", "customer_id", "net_total", "approved_at"]
```

---

## 5. Validação Obrigatória

Execute antes de encerrar:
```bash
codesteer-reforge check --phase discovery --repo .
```
Corrija qualquer erro de schema em `rule-ledger.yaml` ou `data-catalog.yaml` antes de passar o controle ao `context-interviewer`.
