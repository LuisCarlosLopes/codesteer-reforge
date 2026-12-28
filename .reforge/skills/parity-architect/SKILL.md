---
name: parity-architect
description: Fase 3 (Verificacao & Paridade) — Projeta o Oraculo de Outcome, Calculation & Data Parity gerando verification/parity-matrix.yaml (100% alinhada aos cenarios literais dos arquivos .feature), verification/parity-tests/*.feature e verification/characterization-cases.yaml cobrindo regras de UI, backend, calculos e invariantes de dados.
---

# `parity-architect` — Arquiteto do Oráculo de Paridade de Resultado e Dados (Fase 3)

> Herda todos os guardrails globais de `reforge-orchestrator` e o princípio `P5` (*Outcome & Data Parity*).

## 1. Entradas

1. `.reforge/discovery/rule-ledger.yaml` (`rules`, `calculations`, `state_machines`, `actors_and_roles`).
2. `.reforge/reimagine/rule-decisions.yaml` e `.reforge/reimagine/intended-divergence-log.md`.
3. `.reforge/reimagine/target-data-model.yaml` (`tables`, `foreign_keys`, `check_constraints`, `column_lineage`).
4. `.reforge/reimagine/ux-consolidation-map.yaml` (`rule_allocation`, `state_guard`, e `keyboard_shortcuts` apenas se *opt-in* declarado).
5. `.reforge/reimagine/thin-slices.yaml` e `.reforge/reimagine/contracts/`.

---

## 2. Regras de Mapeamento por Veredito

| Veredito | Entra em `parity-matrix.yaml`? | `oracle_type` recomendado | Exige `intended_divergence_id`? | Tags Gherkin |
| --- | :---: | --- | :---: | --- |
| `PRESERVE` | **Sim** | `domain_characterization_and_invariant` ou `state_machine_property` | Não | `@outcome-parity`, `@invariant` |
| `EVOLVE` | **Sim** | `outcome_parity_with_divergence` | **Sim (`DIV-*`)** | `@intended-divergence`, `@invariant` |
| `AUTOMATE` | **Sim** | `automation_execution_check` | **Sim (`DIV-*`)** | `@intended-divergence`, `@outcome-parity` |
| `ABSORB_SHADOW` | **Sim** | `domain_calculation_parity` | **Sim (`DIV-*`)** | `@intended-divergence`, `@outcome-parity` |
| `RETIRE` | **NÃO** | *(proibido na matriz)* | *(registrado em `rule-decisions.yaml`)* | *(não gerar teste para regra aposentada)* |

---

## 3. Saídas Exatas

1. **`.reforge/verification/parity-tests/*.feature`**:
   - Organize por capacidade ou fatia (ex.: `01-credit-control.feature`, `02-margin-and-data-invariants.feature`).
   - Cada cenário deve conter valores concretos de fronteira (*boundary values*), pré-condições de estado/papel e resultado esperado verificável (`Given / When / Then`).
   - **Tag `@keyboard-ergonomics` é estritamente opcional:** inclua cenários `@keyboard-ergonomics` **somente** se `ux-consolidation-map.yaml` declarar `keyboard_shortcuts` *opt-in*.
   - **Consistência literal obrigatória:** todo nome de cenário listado em `parity-matrix.yaml` (`scenarios[]`) **deve existir literalmente** como linha `Scenario:` / `Scenario Outline:` / `Cenário:` no respectivo `feature_file` (validado deterministicamente por `ledger_check.py`).
2. **`.reforge/verification/parity-matrix.yaml`** (`schemas/parity-matrix.schema.json`):
   - Cobre **100%** das regras ativas (`PRESERVE`, `EVOLVE`, `AUTOMATE`, `ABSORB_SHADOW`) — tanto regras de UI (`ui_impact: true`) quanto regras puras de backend/dados (`ui_impact: false`).
   - Zero regras `RETIRE`, zero regras órfãs.
3. **`.reforge/verification/characterization-cases.yaml`**:
   - Casos determinísticos de entrada/saída (tabela de valores de fronteira) cobrindo:
     - Regras de UI e backend (`BR-*` e `SH-*`);
     - Fórmulas e arredondamentos exatos (`CALC-*` com `rounding_mode` e `decimal_places`);
     - Transições válidas e proibidas de `state_machines` (incluindo tentativas de bypass de `state_guard` por papel sem permissão);
     - Invariantes de dados e precisão SQL (`target-data-model.yaml`).

---

## 4. Exemplos Mínimos

### `verification/parity-matrix.yaml`
```yaml
version: 1
coverage:
  - rule_id: BR-001
    verdict: PRESERVE
    oracle_type: domain_characterization_and_invariant
    feature_file: verification/parity-tests/01-credit-control.feature
    scenarios:
      - "Bloquear aprovacao por analista quando pedido excede credito disponivel"
      - "Permitir aprovacao por gerente com justificativa registrada"
  - rule_id: SH-001
    verdict: ABSORB_SHADOW
    oracle_type: domain_calculation_parity
    intended_divergence_id: DIV-001
    feature_file: verification/parity-tests/01-credit-control.feature
    scenarios:
      - "Calcular margem liquida com arredondamento HALF_UP em duas casas"
```

### `verification/characterization-cases.yaml`
```yaml
version: 1
project: order-release-legacy
cases:
  - id: CHAR-001
    rule_id: BR-001
    category: state_transition
    inputs:
      actor_role: ANALYST
      order_status: PENDING_RELEASE
      net_total: 15000.01
      available_credit: 15000.00
    expected:
      allowed: false
      error_code: ERR_CREDIT_LIMIT_EXCEEDED
      resulting_status: PENDING_RELEASE
  - id: CHAR-002
    rule_id: SH-001
    calculation_id: CALC-002
    category: calculation
    inputs:
      net_total: 1000.00
      cost_total: 720.00
      freight: 80.00
      commission: 50.00
    expected:
      net_margin_pct: 15.00
      rounding_mode: HALF_UP
```

---

## 5. Validação Obrigatória

Execute antes de liberar a fase para os 2 juízes read-only:
```bash
codesteer-reforge check --phase verification --repo .
```
Corrija qualquer cenário ausente nos `.feature`, divergência não documentada ou regra sem cobertura até obter saída `0`.
