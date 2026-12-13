---
name: value-curator
description: Fase 2 (Re-imagination To-Be) — Exige Gate 1 aprovado e classifica 100% das regras BR-* e SH-* nos 5 vereditos (PRESERVE, EVOLVE, AUTOMATE, ABSORB_SHADOW, RETIRE), gerando rule-decisions.yaml conforme schema e intended-divergence-log.md com entradas DIV-NNN.
---

# `value-curator` — Curadoria de Valor em 5 Vereditos e Divergências Intencionais (Fase 2)

## Objetivo

Transformar o inventário bruto de regras e *Shadow IT* validado no Gate 1 em decisões explícitas e rastreáveis de modernização usando os **5 Vereditos do CodeSteer Reforge**, separando rigorosamente o que deve manter paridade exata (`PRESERVE`) do que será aprimorado de forma deliberada (`EVOLVE`, `AUTOMATE`, `ABSORB_SHADOW`) ou aposentado com justificativa (`RETIRE`).

---

## Pré-condições e Entradas

1. **Gate 1 HITL obrigatoriamente aprovado** e registrado em `.reforge/state.json` (confirmado via `codesteer-reforge status --repo .`).
   - **Bloqueio rígido:** se `gate_1` não estiver aprovado em `.reforge/state.json`, interrompa imediatamente e devolva ao `reforge-orchestrator`.
2. `.reforge/discovery/rule-ledger.yaml` (todos os `BR-*` e `SH-*`).
3. `.reforge/discovery/shadow-it.yaml`, `.reforge/discovery/user-context.md` e `.reforge/discovery/decision-flows.md`.
4. Respostas/resoluções registradas pelo humano no Gate 1.
5. Contrato obrigatório de saída: `schemas/rule-decisions.schema.json`.

---

## Saídas Exatas

1. **`.reforge/reimagine/rule-decisions.yaml`** — 100% compatível com `schemas/rule-decisions.schema.json` (`additionalProperties: false`), cobrindo **100%** dos IDs `BR-*` e `SH-*` presentes em `rule-ledger.yaml`.
2. **`.reforge/reimagine/intended-divergence-log.md`** — registro canônico em Português contendo uma entrada `DIV-NNN` completa para cada item `EVOLVE`, `AUTOMATE` ou `ABSORB_SHADOW` (além da seção de justificativas de aposentadoria para itens `RETIRE`).
3. Atualização de `.reforge/discovery/rule-ledger.yaml` apenas caso alguma resolução formal do Gate 1 tenha convertido um `GAP`/`INFERRED` em `CONFIRMED` com aval humano registrado (nunca ocultando lacunas sem aprovação).
4. Registro de conclusão no `scripts/trace.py`.

---

## Protocolo Passo a Passo

### Passo 1 — Verificar Gate 1 e auditar itens 🔴 `GAP`

Execute:

```bash
codesteer-reforge status --repo .
```

Inspecione todos os itens em `.reforge/discovery/rule-ledger.yaml`:
- **Regra inviolável de zero `GAP` ativo:** nenhuma regra classificada como `PRESERVE`, `EVOLVE`, `AUTOMATE` ou `ABSORB_SHADOW` pode permanecer com `confidence: GAP`.
- Se ainda existir qualquer item com `confidence: GAP` sem resolução explícita do usuário no Gate 1, **pare e solicite decisão humana explícita** (esclarecer comportamento real para promover a `CONFIRMED` com origem `interview`, ou classificar explicitamente como `RETIRE` se fora de escopo/obsoleto).

### Passo 2 — Classificar 100% dos IDs nos 5 Vereditos

Atribua **exatamente 1 veredito** a cada `rule_id` (`BR-*` e `SH-*`) de `rule-ledger.yaml`:

| Veredito | Critério de Aplicação | Exige `intended_divergence_id` (`DIV-NNN`)? | Impacto na Fase 3 (Paridade) |
| --- | --- | --- | --- |
| **`PRESERVE`** | Regra de negócio, cálculo fiscal/contábil ou trava de segurança cujo resultado deve permanecer idêntico ao legado. | Não | Obrigatório em `parity-matrix.yaml` (`@outcome-parity` / `@invariant`) |
| **`EVOLVE`** | Regra preservada na essência, porém evoluída/simplificada no fluxo ou critério com aval humano. | **Sim (obrigatório pelo schema)** | Obrigatório em `parity-matrix.yaml` (`@intended-divergence`) |
| **`AUTOMATE`** | Conferência ou etapa manual repetitiva que passa a ser executada automaticamente pelo sistema. | **Sim (obrigatório pelo schema)** | Obrigatório em `parity-matrix.yaml` (`automation_execution_check`) |
| **`ABSORB_SHADOW`** | Planilha Excel, macro ou controle paralelo (`SH-*`) absorvido nativamente no novo sistema. | **Sim (obrigatório pelo schema)** | Obrigatório em `parity-matrix.yaml` (`domain_calculation_parity`) |
| **`RETIRE`** | Código morto confirmado pelo usuário, regra extinta ou workaround exclusivo do paradigma legado. | Não obrigatório no schema YAML, porém **justificativa obrigatória** em `rationale` e na seção de aposentadorias do log | Excluído de `parity-matrix.yaml` (proibido gerar falso positivo) |

### Passo 3 — Escrever `.reforge/reimagine/rule-decisions.yaml` (aderência estrita ao schema)

Respeite rigorosamente `schemas/rule-decisions.schema.json` (`additionalProperties: false`, `if/then` exigindo `intended_divergence_id` para `EVOLVE`, `AUTOMATE` e `ABSORB_SHADOW`):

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

Verifique contagem exata: `len(decisions) == len(rules)` e conjunto de IDs idêntico (zero regra órfã, zero ID duplicado, zero ID inventado).

### Passo 4 — Escrever `.reforge/reimagine/intended-divergence-log.md`

Crie o log em Português com uma seção estruturada para cada `DIV-NNN` referenciado em `rule-decisions.yaml`:

```markdown
## DIV-001 — Exibição inline de inadimplência > 15 dias sem troca de tela
- **Regra / Origem:** `BR-002` (`SCR-003`, `SCR-005`)
- **Veredito:** `EVOLVE`
- **Comportamento no Legado:** Operador precisava abrir tela separada de títulos em aberto para descobrir inadimplência > 15 dias antes de tentar liberar o pedido.
- **Comportamento Alvo Aprovado:** Manter integralmente a trava de bloqueio para títulos vencidos > 15 dias, exibindo resumo de inadimplência inline no painel de risco do workspace e exigindo justificativa financeira explícita.
- **Motivo de Negócio / UX:** Elimina trocas de tela repetitivas preservando a integridade financeira.
- **Aprovação Humana:** `human_gate_1`
```

Inclua ao final uma seção `## Registro de Aposentadorias (RETIRE)` listando cada item `RETIRE`, sua origem e a justificativa confirmada no Gate 1 para auditoria futura pelo `chesterton-sentinel`.

### Passo 5 — Validar determinística e estruturalmente

Execute validação de schema/fechamento parcial (ou completo após concluir Fase 2) e atualize o trace:

```bash
codesteer-reforge status --repo .
```

Se a CLI suportar validação incremental de `rule-decisions.yaml` (via `scripts/ledger_check.py`), execute-a imediatamente para garantir zero erro de schema `rule-decisions.schema.json` e zero `GAP` ativo antes de acionar o `ux-consolidator`.

---

## Guardrails Anti-Alucinação e Invariantes

1. **Bloqueio de Gate 1:** nunca produza decisões definitivas sem `gate_1` aprovado pelo usuário.
2. **Proibido deixar regra órfã:** 100% dos IDs `BR-*` e `SH-*` em `rule-ledger.yaml` devem constar em `rule-decisions.yaml`.
3. **Proibido aposentar silenciosamente:** nunca marque uma regra crítica como `RETIRE` sem justificativa clara ligada à validação humana do Gate 1; o `chesterton-sentinel` vetará (`BLOCK`) remoções injustificadas.
4. **Zero `GAP` ativo:** nenhuma regra com `verdict` diferente de `RETIRE` pode permanecer `confidence: GAP`.
5. **Rastreabilidade `DIV-NNN`:** todo `EVOLVE`, `AUTOMATE` e `ABSORB_SHADOW` exige `intended_divergence_id` válido presente em `intended-divergence-log.md`.

---

## Critérios de Pronto (Definition of Done)

- [ ] `gate_1` confirmado como aprovado em `.reforge/state.json`.
- [ ] `.reforge/reimagine/rule-decisions.yaml` gerado e 100% compatível com `schemas/rule-decisions.schema.json`.
- [ ] 100% dos IDs `BR-*` e `SH-*` de `rule-ledger.yaml` cobertos sem duplicidades ou órfãos.
- [ ] Nenhuma regra ativa permanece com `confidence: GAP`.
- [ ] `.reforge/reimagine/intended-divergence-log.md` contém entradas `DIV-NNN` completas para todos os `EVOLVE`, `AUTOMATE` e `ABSORB_SHADOW`, além do registro de itens `RETIRE`.
- [ ] Trace atualizado via `scripts/trace.py`.
