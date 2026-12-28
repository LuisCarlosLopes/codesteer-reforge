# Oráculo de Paridade de Resultado, Dados e Auditoria Adversarial (v2)

Quando um sistema legado passa por reengenharia real — mudando de stack, normalizando o banco de dados e consolidando **N telas antigas em M workspaces modernos** — comparar screenshots 1:1 (*Screen Parity*) quebra imediatamente.

Por isso, o **CodeSteer Reforge v2** adota **Outcome, Calculation & Data Parity (Paridade de Resultado, Cálculos, Invariantes e Dados)** combinada com:
- **5 Vereditos de Curadoria** e **Registro de Divergência Intencional (`DIV-NNN`)**;
- **8 Invariantes Determinísticas** validadas em `scripts/ledger_check.py` (incluindo linhagem 100% de banco de dados, integridade de FKs/índices, cobertura 100% em fatias e existência física dos cenários `.feature`);
- **2 Juízes Adversariais 100% Read-Only** (`chesterton-sentinel` e `ux-quality-judge`) com registro auditado via `codesteer-reforge record-judgement`.

---

## 1. Os 5 Vereditos de Curadoria (`system-architect`)

Cada regra extraída em `discovery/rule-ledger.yaml` (`BR-NNN`) e cada item de *Shadow IT* (`SH-NNN`) recebe exatamente um veredito em `reimagine/rule-decisions.yaml`:

| Veredito | Quando usar | Exige `DIV-NNN` em `intended-divergence-log.md`? | Exige cobertura em `parity-matrix.yaml`? |
| --- | --- | :---: | :---: |
| **`PRESERVE`** | Regra de negócio, cálculo fiscal/contábil, arredondamento ou trava de segurança com comportamento idêntico. | Não | **Sim (obrigatório)** |
| **`EVOLVE`** | Regra preservada na essência, mas aprimorada ou simplificada (ex.: nova faixa de alçada ou validação refinada). | **Sim (obrigatório)** | **Sim (novo critério aprovado)** |
| **`AUTOMATE`** | Etapa antes executada manualmente pelo operador que passa a rodar automaticamente no backend ou fluxo. | **Sim (obrigatório)** | **Sim (prova de execução automática)** |
| **`ABSORB_SHADOW`** | Regra ou cálculo que vivia fora do sistema (planilha Excel, macro, conferência manual) e passa a ser nativo. | **Sim (origem Shadow IT)** | **Sim (prova da nova capacidade)** |
| **`RETIRE`** | Código morto confirmado pelo usuário, regra extinta ou artifício exclusivo do paradigma legado. | Justificativa obrigatória na decisão | **Não** (proibido em `parity-matrix` e em fatias ativas) |

---

## 2. O *Intended Divergence Registry* (`reimagine/intended-divergence-log.md`)

Todo item classificado como `EVOLVE`, `AUTOMATE` ou `ABSORB_SHADOW` — bem como qualquer aposentadoria intencional de tabela/coluna legada em `target-data-model.yaml` — gera uma entrada `DIV-NNN` contendo:
1. Regra, tela ou tabela/coluna de origem no legado (`BR-*` / `SH-*` / `tabela.coluna`);
2. Comportamento antigo vs. comportamento novo desejado;
3. Motivo de negócio, dados ou usabilidade;
4. Aprovação humana explícita (Gate 1 ou Gate 2).

O `parity-architect` usa esse registro para testar o comportamento novo aprovado (sem pedir regressão ao legado), e o `slice_exporter.py` divide automaticamente cada `DIV-NNN` em um ADR independente (`adrs/ADR-reforge-DIV-NNN-*.md`) no handoff.

---

## 3. Fechamento Matemático: As 8 Invariantes de `scripts/ledger_check.py`

Antes do Gate 2 e do `codesteer-reforge export`, o validador determinístico `scripts/ledger_check.py` valida todos os artefatos YAML contra os **9 JSON Schemas Draft 2020-12** e aplica as **8 Invariantes** (mais as guardas epistêmicas e transitivas):

1. **Invariante 1 — Cobertura de Decisão (`rule-ledger` ↔ `rule-decisions`):** `100%` dos IDs `BR-*` / `SH-*` possuem exatamente uma decisão correspondente (`UNDECIDED_RULE`, `ORPHAN_DECISION`, `DUPLICATE_RULE_ID`, `DUPLICATE_DECISION_ID`).
2. **Invariante 2 — Zero `GAP` / `unknown_lifecycle` Ativo + Autoridade Epistêmica e `depends_on`:**
   - Nenhuma regra ativa pode permanecer com `confidence: GAP` (`UNRESOLVED_GAP`) nem com `unknown_lifecycle.status` em `open`/`reopened` (`OPEN_UNKNOWN`, `INCONSISTENT_UNKNOWN_STATE`);
   - Regra `CONFIRMED` não pode declarar `evidence_authority: inferred` nem apontar para registro `inferred` em `discovery/evidence-bundle.yaml` (`INVALID_EVIDENCE_AUTHORITY`, `EVIDENCE_DIGEST_MISMATCH`, `MISSING_EVIDENCE_REF`);
   - Fecho transitivo seguro contra ciclos em `depends_on` (`DEPENDENCY_UNRESOLVED_GAP`, `DEPENDENCY_RETIRED_CONFLICT`, `ORPHAN_RULE_DEPENDENCY`, `SELF_RULE_DEPENDENCY`).
3. **Invariante 3 — Alocação de UX Consolidada (`ux-consolidation-map.yaml`):** toda regra `PRESERVE`, `EVOLVE` ou `ABSORB_SHADOW` com `ui_impact: true` está alocada em ao menos um workspace (`MISSING_UX_ALLOCATION`, `ORPHAN_UX_RULE`, `RETIRED_IN_UX`, `MISSING_SHADOW_ABSORPTION`).
4. **Invariante 4 — Cobertura de Paridade + Existência Física de `.feature` (`parity-matrix.yaml`):**
   - Toda regra ativa (`PRESERVE`, `EVOLVE`, `AUTOMATE`, `ABSORB_SHADOW`) possui entrada em `parity-matrix.yaml` (`MISSING_PARITY_COVERAGE`, `ORPHAN_PARITY_RULE`, `RETIRED_IN_PARITY`, `PARITY_VERDICT_MISMATCH`);
   - **Validação física de cenários Gherkin:** todo arquivo `.feature` referenciado em `parity-matrix.yaml` deve existir fisicamente em `verification/parity-tests/` (`MISSING_FEATURE_FILE`) e cada nome de cenário listado deve existir literalmente como `Scenario:` / `Scenario Outline:` / `Cenário:` dentro do arquivo (`MISSING_FEATURE_SCENARIO`).
5. **Invariante 5 — Registro de Divergências Intencionais (`DIV-NNN`):** todo veredito `EVOLVE`, `AUTOMATE` ou `ABSORB_SHADOW` referencia um `intended_divergence_id` (`DIV-NNN`) válido e existente em `reimagine/intended-divergence-log.md` (`MISSING_DIVERGENCE_ID`, `UNDOCUMENTED_DIVERGENCE`, `MISSING_DIVERGENCE_LOG`, `PARITY_DIVERGENCE_MISMATCH`).
6. **Invariante 6 — Linhagem 100% de Banco de Dados (`discovery/data-catalog.yaml` → `reimagine/target-data-model.yaml`):**
   - 100% das tabelas e colunas extraídas do banco legado devem estar mapeadas na linhagem do modelo alvo (`UNMAPPED_LEGACY_COLUMN`, `INVALID_LINEAGE_TARGET`);
   - Qualquer tabela ou coluna aposentada exige justificativa e divergência intencional aprovada `DIV-NNN` (`UNAPPROVED_DATA_RETIREMENT`);
   - Redução silenciosa de tamanho, precisão ou escala numérica (ex.: `DECIMAL(14,2)` para `DECIMAL(10,0)` ou `FLOAT`) é sinalizada e bloqueada sem divergência explícita (`DATA_PRECISION_LOSS`).
7. **Invariante 7 — Integridade Referencial do Banco Alvo (`reimagine/target-data-model.yaml`):**
   - Nomes de tabela únicos (`DUPLICATE_TARGET_TABLE`);
   - Todas as `foreign_keys` (exceto fronteiras explícitas `external_boundary: true`) devem apontar para tabelas e colunas existentes no modelo alvo (`ORPHAN_FOREIGN_KEY`);
   - Todas as colunas citadas em `primary_key`, `unique_constraints`, `indexes` e `views_and_projections` devem existir nas respectivas tabelas (`INVALID_MODEL_COLUMN_REF`, `ORPHAN_VIEW_SOURCE`).
8. **Invariante 8 — Cobertura 100% nas *Thin Slices* (`reimagine/thin-slices.yaml`) e Máquinas de Estado:**
   - Exige presença da fatia fundacional `000-foundation` (`MISSING_FOUNDATION_SLICE`) e DAG acíclico de dependências (`SLICE_DEPENDENCY_CYCLE`, `SLICE_DEPENDENCY_INVALID`, `DUPLICATE_SLICE_ID`);
   - Exige que 100% das regras ativas (tanto UI quanto backend), 100% das tabelas alvo e 100% dos workspaces estejam atribuídos a pelo menos uma fatia (`RULE_UNASSIGNED_TO_SLICE`, `TABLE_UNASSIGNED_TO_SLICE`, `WORKSPACE_UNASSIGNED_TO_SLICE`, `ORPHAN_SLICE_RULE`, `ORPHAN_SLICE_TABLE`, `ORPHAN_SLICE_WORKSPACE`, `RETIRED_RULE_IN_SLICE`);
   - Valida máquinas de estado declaradas garantindo que não existam estados órfãos ou inalcançáveis (`ORPHAN_STATE_IN_MACHINE`).

Qualquer violação faz `ledger_check.py` retornar código não-zero e bloquear o avanço de fase e o `codesteer-reforge export`.

---

## 4. Os 2 Juízes Independentes (*100% Read-Only* via `record-judgement`)

Na Fase 3, dois subagentes juízes independentes operam em modo **estritamente somente leitura** (reforçado nativamente no instalador por `readonly: true` no Cursor, `disallowedTools: Write, Edit, MultiEdit` no Claude Code, `sandbox_mode = "read-only"` no Codex e `tools: ["read"]` no Kiro):

- Os juízes **nunca gravam arquivos em disco**. Eles retornam o parecer Markdown estruturado ao `reforge-orchestrator`, que o persiste e registra na trilha `trace.jsonl` com hash SHA-256 via:
  ```bash
  codesteer-reforge record-judgement --judge chesterton-sentinel --repo . --file /tmp/chesterton.md
  codesteer-reforge record-judgement --judge ux-quality-judge --repo . --file /tmp/ux.md
  ```

### Juiz 1 — `chesterton-sentinel` (Veredito: `PASS` / `BLOCK`)
1. **Regras e cálculos perdidos:** verifica se alguma regra `PRESERVE`/`EVOLVE`/`ABSORB_SHADOW`, fórmula intermediária ou regra de arredondamento desapareceu na consolidação de telas ou no recorte das fatias.
2. **Fidelidade de dados (`data-catalog.yaml` vs. `target-data-model.yaml`):** audita tabelas/colunas omitidas, perda de precisão/escala SQL, FKs/índices quebrados e triggers/procedures migradas sem cobertura equivalente.
3. **Transições de estado ilegais e cobertura total:** identifica ações expostas no workspace sem `state_guard` autoritativo na API/domínio e confirma cobertura completa em `thin-slices.yaml` e `parity-matrix.yaml`.
4. **Poder de veto:** qualquer `BLOCK` impede o avanço no Gate 2 e bloqueia `codesteer-reforge export`.

### Juiz 2 — `ux-quality-judge` (Veredito: `PASS` / `WARN` / `BLOCK`)
1. **Consolidação real `N → M`:** confirma redução concreta de `screen_switches` e ganho operacional sem punir uso natural de mouse.
2. **Qualidade do *App Shell* e navegação multi-view:** audita coerência do protótipo gerado sobre o *UI Foundation Kit* e aderência ao `DESIGN.md`.
3. **Zero *Spec/AI Slop* visível:** exige `prototype-check --strict` limpo (sem `BR-*`/`SH-*`/`KLM:`/`snake_case` no texto visível da UI do produto, rastreabilidade em `data-reforge-*` e controles de simulação recolhidos em `[data-reforge-inspector]`).
4. **Acessibilidade nativa WCAG AA e atalhos *opt-in*:** verifica foco visível, landmarks, contraste e garante que nenhum atalho do browser (`Ctrl+F`, `F5`, `Ctrl+R`) seja sequestrado sem solicitação explícita no Briefing de UX.

---

## 5. Artefatos do Oráculo Gerados pelo `parity-architect`

Os artefatos em `.reforge/verification/` são compilados automaticamente para cada fatia em `slices/<id>/` durante o `export`:

1. **`verification/characterization-cases.yaml`:** casos de fronteira travando `Comando + Estado Inicial → Estado Final + Cálculos + Eventos + Erros` (incluindo arredondamentos e exceções históricas).
2. **`verification/parity-tests/*.feature`:** cenários Gherkin verificáveis organizados por tags semânticas:
   - `@outcome-parity` — mesmo resultado de negócio/cálculo do legado;
   - `@invariant` — trava inviolável de domínio, estado ou integridade de dados;
   - `@intended-divergence` — comportamento deliberadamente evoluído/automatizado/absorvido (vinculado a `DIV-NNN`).
   *(Na v2, `@keyboard-ergonomics` deixa de ser tag obrigatória; só entra se o usuário tiver solicitado atalhos customizados opt-in no Briefing de UX.)*
3. **`verification/parity-matrix.yaml`:** matriz 100% sincronizada entre cada `rule_id` ativa, o arquivo `.feature` físico e o nome literal de cada `Scenario:` correspondente.

---

## 6. Calibração Determinística via `evals/`

O comando `codesteer-reforge eval` executa casos com **defeitos plantados intencionalmente** (regras perdidas, regressão KLM, autoridade epistêmica `inferred` promovida indevidamente, *Spec Slop* ou acessibilidade quebrada no protótipo, perda de coluna/precisão de dados ou cobertura incompleta de fatias), garantindo bloqueio de **100% dos defeitos plantados** e **zero falsos positivos** no caso válido de referência.
