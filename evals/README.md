# Suíte de Calibração Adversarial (`evals/`) — CodeSteer Reforge

Esta suíte calibra os validadores determinísticos (`ledger_check.py`, `klm_calc.py`, `prototype_check.py`) e os dois Juízes Independentes *read-only* (`chesterton-sentinel` e `ux-ergonomics-judge`) contra **1 caso válido completo** e **5 cenários com defeitos plantados intencionalmente**.

> **Critério de qualidade (P6 / `docs/oraculo-de-paridade.md`):** detectar e bloquear **100% dos defeitos plantados** sem gerar falsos bloqueios em casos válidos.

---

## Catálogo de Cenários

| Caso | Veredito Esperado | Detectores Esperados | Defeito Plantado / Objetivo |
| --- | :---: | --- | --- |
| [`00-valid-order-release`](cases/00-valid-order-release/eval.yaml) | **`PASS`** | `[]` *(nenhum bloqueio)* | Baseline completo válido (6 telas + `SH-001` → `WS-001`), 100% fechado nos 5 schemas e KLM `-81.8%`. Garante zero falso positivo. |
| [`01-planted-missing-preserve-rule`](cases/01-planted-missing-preserve-rule/eval.yaml) | **`BLOCK`** | `ledger_check`, `chesterton-sentinel` | Regra crítica `PRESERVE` (`BR-001`, `ui_impact: true`) silenciosamente omitida de `ux-consolidation-map.yaml` na consolidação `6 → 1`. |
| [`02-planted-illegal-transition-and-gap`](cases/02-planted-illegal-transition-and-gap/eval.yaml) | **`BLOCK`** | `ledger_check`, `chesterton-sentinel` | Combinação de 3 defeitos críticos: botão "Emitir Fatura / Aprovar" exposto com `state_guard: "none"`, item `BR-004` com `confidence: GAP` aberto e `BR-002` (`EVOLVE`) referenciando `DIV-001` ausente em `intended-divergence-log.md`. |
| [`03-planted-klm-regression-and-shortcut-conflict`](cases/03-planted-klm-regression-and-shortcut-conflict/eval.yaml) | **`BLOCK`** | `klm_calc`, `ux-ergonomics-judge` | Redesenho em cards dependentes de mouse que dobra o tempo KLM (`29.78s → 61.90s`), aumenta `H`/`P`, remove modo `compact` e declara `browser_conflict_mitigation: "nenhuma"` em `F2` e `Ctrl+F`. |
| [`04-planted-inferred-authority-and-reopened-unknown`](cases/04-planted-inferred-authority-and-reopened-unknown/eval.yaml) | **`BLOCK`** | `ledger_check`, `chesterton-sentinel` | Defeitos epistêmicos: promoção ilegal de `evidence_authority: inferred` para `CONFIRMED` (`BR-001`), `unknown_lifecycle` reaberto (`BR-002`) e dependência transitiva em `depends_on` (`SH-001 → BR-002`). |
| [`05-planted-prototype-slop-and-accessibility-defect`](cases/05-planted-prototype-slop-and-accessibility-defect/eval.yaml) | **`BLOCK`** | `prototype_check`, `ux-ergonomics-judge` | Defeitos plantados no protótipo clicável (com ledger e KLM válidos): CSS externo via CDN, contraste WCAG AA abaixo de `4.5:1` nos tokens `:root`, ausência de `compact`/`tabindex`/`preventDefault()` em modo `operate` e omissão de `SH-001`. |

---

## Como Executar a Calibração

### 1. Verificação Determinística (CLI / Scripts)
```bash
# Suíte completa
codesteer-reforge eval

# Caso válido (deve retornar exit 0)
codesteer-reforge check evals/cases/00-valid-order-release --phase all
codesteer-reforge klm evals/cases/00-valid-order-release/reimagine/klm-budget.yaml

# Casos com defeito plantado (devem acusar falha/regressão)
codesteer-reforge check evals/cases/01-planted-missing-preserve-rule --phase all
codesteer-reforge check evals/cases/02-planted-illegal-transition-and-gap --phase all
codesteer-reforge klm evals/cases/03-planted-klm-regression-and-shortcut-conflict/reimagine/klm-budget.yaml
codesteer-reforge prototype-check evals/cases/05-planted-prototype-slop-and-accessibility-defect
```

### 2. Calibração dos Juízes Adversariais (`.reforge/agents/`)
Execute `chesterton-sentinel` (para `00`, `01`, `02`, `04`) e `ux-ergonomics-judge` (para `00`, `03`, `05`) apontando para cada diretório de caso em modo estritamente *read-only* e compare o veredito emitido com `expected_verdict` no respectivo `eval.yaml`.
