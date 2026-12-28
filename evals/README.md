# Suíte de Calibração Adversarial (`evals/`) — CodeSteer Reforge v2

Esta suíte calibra os validadores determinísticos (`ledger_check.py`, `klm_calc.py`, `prototype_check.py`) e os dois Juízes Independentes *read-only* (`chesterton-sentinel` e `ux-quality-judge`) contra **1 caso válido completo** e **6 cenários com defeitos plantados intencionalmente** (total: **7 casos**).

> **Critério de qualidade (P6 / `docs/oraculo-de-paridade.md`):** detectar e bloquear **100% dos defeitos plantados** sem gerar falsos bloqueios em casos válidos.

---

## Catálogo de Cenários (v2)

| Caso | Veredito Esperado | Detectores Esperados | Defeito Plantado / Objetivo |
| --- | :---: | --- | --- |
| [`00-valid-order-release`](cases/00-valid-order-release/eval.yaml) | **`PASS`** | `[]` *(nenhum bloqueio)* | Baseline completo v2 (`rule-ledger`, `data-catalog`, `target-data-model`, `thin-slices`, `ux-consolidation-map` *modern-saas* sem atalhos forçados, protótipo multi-view limpo, KLM `-62.83%`). Garante zero falso positivo. |
| [`01-planted-missing-preserve-rule`](cases/01-planted-missing-preserve-rule/eval.yaml) | **`BLOCK`** | `ledger_check`, `chesterton-sentinel` | Regra crítica `PRESERVE` (`BR-001`, `ui_impact: true`) silenciosamente omitida de `ux-consolidation-map.yaml` na consolidação `6 → 1`. |
| [`02-planted-illegal-transition-and-gap`](cases/02-planted-illegal-transition-and-gap/eval.yaml) | **`BLOCK`** | `ledger_check`, `chesterton-sentinel` | Combinação de 3 defeitos críticos: botão "Emitir Fatura / Aprovar" exposto com `state_guard: "none"`, item `BR-004` com `confidence: GAP` aberto e `BR-002` (`EVOLVE`) referenciando `DIV-001` ausente em `intended-divergence-log.md`. |
| [`03-planted-klm-regression-and-shortcut-conflict`](cases/03-planted-klm-regression-and-shortcut-conflict/eval.yaml) | **`BLOCK`** | `klm_calc`, `ux-quality-judge` | Redesenho em cards dependentes de mouse que dobra o tempo KLM (`29.78s → 61.90s`), aumenta `screen_switches` (`6 → 8`) e declara atalhos opt-in reservados (`F2`, `Ctrl+F`) com `browser_conflict_mitigation: "nenhuma"`. |
| [`04-planted-inferred-authority-and-reopened-unknown`](cases/04-planted-inferred-authority-and-reopened-unknown/eval.yaml) | **`BLOCK`** | `ledger_check`, `chesterton-sentinel` | Defeitos epistêmicos: promoção ilegal de `evidence_authority: inferred` para `CONFIRMED` (`BR-001`), `unknown_lifecycle` reaberto (`BR-002`) e dependência transitiva em `depends_on` (`SH-001 → BR-002`). |
| [`05-planted-prototype-slop-and-accessibility-defect`](cases/05-planted-prototype-slop-and-accessibility-defect/eval.yaml) | **`BLOCK`** | `prototype_check`, `ux-quality-judge` | Defeitos plantados no protótipo (com ledger e KLM válidos): CDN externa (`PROTO_EXTERNAL_ASSET`), contraste WCAG AA `< 4.5:1` (`PROTO_CONTRAST_FAILURE`), *Spec Slop* visível (`PROTO_VISIBLE_SPEC_SLOP`: `BR-001`, `WS-001`, `KLM: 29.78s`) e ausência de `data-reforge-shadow` (`PROTO_MISSING_SHADOW_IT`). |
| [`06-planted-database-lineage-and-fk-defect`](cases/06-planted-database-lineage-and-fk-defect/eval.yaml) | **`BLOCK`** | `ledger_check`, `chesterton-sentinel` | Defeitos críticos de banco de dados (Invariantes 6 e 7): coluna legada `ped_item.item_desc_pct` omitida de `column_lineage` (`UNMAPPED_LEGACY_COLUMN`), estreitamento silencioso de precisão/tamanho sem `DIV-*` (`DATA_PRECISION_LOSS`) e chave estrangeira apontando para tabela inexistente (`ORPHAN_FOREIGN_KEY`). |

---

## Como Executar a Calibração

### 1. Verificação Determinística (CLI / Scripts)
```bash
# Suíte completa (7/7 casos)
codesteer-reforge eval

# Caso válido (deve retornar exit 0)
codesteer-reforge check evals/cases/00-valid-order-release --phase all
codesteer-reforge klm evals/cases/00-valid-order-release/reimagine/klm-budget.yaml
codesteer-reforge prototype-check evals/cases/00-valid-order-release --strict

# Casos com defeito plantado (devem acusar falha/regressão)
codesteer-reforge check evals/cases/01-planted-missing-preserve-rule --phase all
codesteer-reforge check evals/cases/02-planted-illegal-transition-and-gap --phase all
codesteer-reforge klm evals/cases/03-planted-klm-regression-and-shortcut-conflict/reimagine/klm-budget.yaml
codesteer-reforge prototype-check evals/cases/05-planted-prototype-slop-and-accessibility-defect
codesteer-reforge check evals/cases/06-planted-database-lineage-and-fk-defect --phase all
```

### 2. Calibração dos Juízes Adversariais (`.reforge/agents/`)
Execute `chesterton-sentinel` (para `00`, `01`, `02`, `04`, `06`) e `ux-quality-judge` (para `00`, `03`, `05`) apontando para cada diretório de caso em modo estritamente *read-only* e compare o veredito emitido com `expected_verdict` no respectivo `eval.yaml`.
