# Exemplo Ponta-a-Ponta: Consolidação de 6 Telas + Shadow IT em 1 Workspace

Este exemplo concreto mostra como os artefatos do **CodeSteer Reforge** se conectam desde a descoberta até a exportação de uma *Thin Slice* agnóstica pronta para implementação em qualquer harness ou equipe.

**Cenário:** módulo legado de **Liberação de Pedidos B2B** composto por 6 telas separadas (`SCR-001` a `SCR-006`) e 1 planilha paralela de conferência manual (`SH-001`).

---

## 1. Descoberta (`discovery/rule-ledger.yaml`)

```yaml
version: 1
project: legacy-b2b-erp
rules:
  - id: BR-001
    domain: credit_control
    title: "Exigir alcada gerencial acima do limite disponivel"
    statement: "Se pedido.total > cliente.limite_disponivel, somente usuario com papel MANAGER pode aprovar."
    confidence: CONFIRMED
    ui_impact: true
    origin:
      source: code
      location: "src/orders/approval.ts:48-73"
      legacy_screens: ["SCR-005"]
    invariants:
      - "order.status == 'APPROVED' => (order.total <= customer.available_credit OR order.approved_by_role == 'MANAGER')"

  - id: BR-002
    domain: credit_control
    title: "Bloquear aprovacao automatica com titulo vencido ha mais de 15 dias"
    statement: "Clientes com qualquer titulo vencido > 15 dias ficam impedidos de liberacao normal."
    confidence: CONFIRMED
    ui_impact: true
    origin:
      source: sql_static
      location: "db/procedures/sp_check_overdue.sql:12-39"
      legacy_screens: ["SCR-003", "SCR-005"]
    invariants:
      - "customer.max_overdue_days > 15 => order.requires_financial_override == true"

  - id: BR-003
    domain: UX_workaround
    title: "Confirmacao manual em popup triplo antes de gravar"
    statement: "Operador precisa confirmar 3 caixas modais sequenciais apos clicar em Liberar."
    confidence: CONFIRMED
    ui_impact: true
    origin:
      source: code
      location: "src/ui/ReleaseModal.tsx:110-145"
      legacy_screens: ["SCR-005"]
    invariants: []

  - id: SH-001
    domain: pricing_margin
    title: "Planilha paralela de margem liquida por pedido"
    statement: "Operador exporta itens e calcula margem liquida descontando comissao e frete no Excel antes de aprovar."
    confidence: CONFIRMED
    ui_impact: true
    origin:
      source: shadow_it
      location: "interview:operacao-comercial"
      legacy_screens: ["SCR-001", "SCR-004"]
    invariants:
      - "order.net_margin_pct == ((order.net_total - order.cost_total - order.freight - order.commission) / order.net_total) * 100"
```

---

## 2. Curadoria em 5 Vereditos (`reimagine/rule-decisions.yaml`)

```yaml
version: 1
decisions:
  - rule_id: BR-001
    verdict: PRESERVE
    rationale: "Regra financeira critica de alcada deve permanecer identica."
    approved_by: "human_gate_1"

  - rule_id: BR-002
    verdict: EVOLVE
    rationale: "Manter bloqueio de 15 dias, mas exibir resumo de titulos vencidos diretamente no painel de risco sem abrir tela separada."
    intended_divergence_id: DIV-001
    approved_by: "human_gate_1"

  - rule_id: BR-003
    verdict: RETIRE
    rationale: "Popups redundantes criados por limitacao antiga; substituidos por atalho explicito com resumo inline."
    approved_by: "human_gate_1"

  - rule_id: SH-001
    verdict: ABSORB_SHADOW
    rationale: "Absorver calculo de margem liquida nativamente no Read Model de aprovacao, eliminando planilha Excel externa."
    intended_divergence_id: DIV-002
    approved_by: "human_gate_1"
```

---

## 3. Consolidação OOUX (`reimagine/ux-consolidation-map.yaml`)

```yaml
version: 1
workspaces:
  - id: WS-001
    name: "Workspace de Liberacao de Pedidos"
    primary_object: "Order"
    replaces_legacy_screens: ["SCR-001", "SCR-002", "SCR-003", "SCR-004", "SCR-005", "SCR-006"]
    absorbs_shadow_it: ["SH-001"]
    layout_pattern: "master-detail-with-risk-drawer"
    density_modes: ["compact", "comfortable"]
    keyboard_shortcuts:
      - key: "F2"
        action: "inline_edit_discount"
        browser_conflict_mitigation: "preventDefault dentro da celula da grade"
      - key: "Ctrl+Enter"
        action: "approve_order"
        browser_conflict_mitigation: "escopo restrito ao workspace ativo"
    rule_allocation:
      - rule_id: BR-001
        target_surface: "WS-001.RiskPanel + ApproveCommand"
        state_guard: "Botao/Atalho Ctrl+Enter exige role MANAGER se total > available_credit"
      - rule_id: BR-002
        target_surface: "WS-001.OverdueBadge + RiskPanel"
        state_guard: "Bloqueia comando Aprovar sem justificativa financeira quando max_overdue_days > 15"
      - rule_id: SH-001
        target_surface: "WS-001.MarginBreakdownColumn"
        state_guard: "Calculo read-only em tempo real a partir dos custos da linha"
```

---

## 4. Orçamento KLM-GOMS (`reimagine/klm-budget.yaml`)

```yaml
version: 1
workspace_id: WS-001
operator_profile:
  keystroke_sec: 0.22
  point_sec: 1.10
  homing_sec: 0.40
  mental_prep_sec: 1.35
tasks:
  - id: TASK-001
    name: "Conferir risco, margem e aprovar 1 pedido"
    legacy_flow:
      screen_switches: 6
      operators:
        M: 6
        P: 11
        H: 5
        K: 14
        W_sec: 4.5
    target_flow:
      screen_switches: 0
      operators:
        M: 2
        P: 1
        H: 0
        K: 6
        W_sec: 0.3
```

Resultado esperado do `klm_calc.py`: queda de **~29,8s e 6 trocas de tela** no legado para **~5,4s e 0 trocas de tela** no novo workspace (**redução de ~82% no tempo operacional**), sem sacrificar atalhos de teclado nem regras de alçada.

---

## 5. Oráculo de Paridade (`verification/parity-matrix.yaml`)

```yaml
version: 1
coverage:
  - rule_id: BR-001
    verdict: PRESERVE
    oracle_type: domain_characterization_and_invariant
    feature_file: "verification/parity-tests/01-credit-control.feature"
    scenarios: ["Bloquear operador comum acima do limite", "Permitir aprovacao por MANAGER acima do limite"]

  - rule_id: BR-002
    verdict: EVOLVE
    oracle_type: outcome_parity_with_divergence
    intended_divergence_id: DIV-001
    feature_file: "verification/parity-tests/01-credit-control.feature"
    scenarios: ["Exibir inadimplencia > 15 dias no workspace e exigir justificativa"]

  - rule_id: SH-001
    verdict: ABSORB_SHADOW
    oracle_type: domain_calculation_parity
    intended_divergence_id: DIV-002
    feature_file: "verification/parity-tests/02-margin-absorption.feature"
    scenarios: ["Calcular margem liquida identica a planilha de referencia"]
```

Quando o `ledger_check.py` confirma fechamento 100% e os Juízes (`chesterton-sentinel` e `ux-ergonomics-judge`) retornam `PASS`, o `slice-packager` e `codesteer-reforge export` materializam a fatia `001-order-release` em `reforge-handoff/slices/001-order-release/` (ou no `--output-dir` / `--format` escolhido) pronta para implementação em qualquer harness ou fluxo de engenharia.
