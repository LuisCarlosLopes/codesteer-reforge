---
name: flow-synthesizer
description: Fase 1 (Discovery As-Is) — Aplica Event Storming leve em 4 blocos (Eventos de Dominio, Comandos, Politicas/Invariantes e Read Models de decisao) sobre rule-ledger.yaml e user-context.md, gerando decision-flows.md, invariants.yaml e o pacote de triagem para o Gate 1 HITL.
---

# `flow-synthesizer` — *Event Storming* Leve, *Read Models* e Pacote do Gate 1 (Fase 1)

## Objetivo

Esquecer temporariamente a divisão histórica de menus, telas e tabelas do sistema legado e sintetizar o domínio em ordem cronológica de negócio através de **Event Storming leve em 4 blocos**, revelando os **Read Models de decisão** que permitirão à Fase 2 consolidar `N` telas antigas em `M` workspaces sem perder invariantes. Ao final, preparar o pacote objetivo de triagem para o **Gate 1 HITL**.

---

## Pré-condições e Entradas

1. `.reforge/discovery/rule-ledger.yaml` (com `BR-*` e `SH-*`).
2. `.reforge/discovery/state-machines.md`.
3. `.reforge/discovery/user-context.md`.
4. `.reforge/discovery/shadow-it.yaml`.
5. `.reforge/discovery/legacy-screens.yaml`.
6. Leitura cirúrgica de Markdown recomendada via **CodeSteer File Reader MCP**.

---

## Saídas Exatas

1. **`.reforge/discovery/decision-flows.md`** — especificação de *Event Storming* leve em Português contendo:
   - Mapeamento dos **4 blocos** (*Eventos de Domínio*, *Comandos*, *Políticas / Invariantes*, *Read Models de decisão*);
   - Diagramas Mermaid (`flowchart LR`) conectando Telas Legadas + *Shadow IT* → Read Model Unificado → Comando → Invariante → Evento de Domínio;
   - **Pacote Resumido de Triagem do Gate 1 HITL** destacando todos os itens 🟡 `INFERRED`, 🔴 `GAP`, regras candidatas à aposentadoria e itens `SH-*` de *Shadow IT*.
2. **`.reforge/discovery/invariants.yaml`** — catálogo consolidado de invariantes de domínio e estado rastreáveis aos IDs `BR-*` / `SH-*`.
3. Validação determinística executada via `codesteer-reforge check --phase discovery --repo .` (`scripts/ledger_check.py`) e registro no `scripts/trace.py`.

---

## Protocolo Passo a Passo

### Passo 1 — Aplicar *Event Storming* Leve nos 4 Blocos Obrigatórios

Para cada jornada operacional identificada em `user-context.md` e `rule-ledger.yaml`, modele exatamente os 4 blocos:

| Bloco | Pergunta-guia | Convenção |
| --- | --- | --- |
| **1. Evento de Domínio** *(passado)* | O que mudou de relevante no negócio? | Verbo no passado (ex.: `PedidoCriado`, `CreditoVerificado`, `PedidoAprovado`) |
| **2. Comando** *(intenção/ação)* | Qual ação do operador ou gatilho do sistema dispara essa mudança? | Verbo no imperativo (ex.: `AprovarPedido`, `RejeitarPedido`, `AjustarDesconto`) |
| **3. Política / Invariante** *(regra)* | Qual regra `BR-*` ou `SH-*` autoriza, bloqueia ou reage automaticamente? | Sempre referenciar IDs exatos (`BR-001`, `SH-001`) |
| **4. Read Model de Decisão** *(visão)* | **Qual o conjunto mínimo e completo de dados que o operador precisa enxergar no instante do Comando para decidir sem abrir outras telas?** | Listar campos vindos de todas as telas legadas `SCR-*` e planilhas `SH-*` envolvidas |

> **Princípio-chave:** quando o operador hoje abre 6 telas e 1 planilha Excel para executar **1 Comando**, o *Read Model* unifica todos os dados de suporte àquela decisão — fornecendo a matéria-prima direta para o `ux-consolidator` (OOUX/ORCA) na Fase 2.

### Passo 2 — Gerar `.reforge/discovery/decision-flows.md`

Estruture o arquivo em Português com as seções obrigatórias:
1. **Mapa de Jornadas e Fluxos de Decisão** — para cada jornada, inclua:
   - Telas legadas e *Shadow IT* atualmente fragmentados (`SCR-*`, `SH-*`);
   - Tabela dos 4 blocos (*Read Model*, *Comando*, *Políticas/Invariantes*, *Eventos de Domínio*);
   - Diagrama Mermaid `flowchart LR` ilustrando o colapso de `N` telas legadas no fluxo de decisão unificado (use aspas em rótulos com parênteses ou símbolos especiais).
2. **Catálogo de *Read Models* de Decisão** — listando explicitamente para cada *Read Model* (`RM-001`, `RM-002`, ...):
   - Objeto central de negócio;
   - Campos críticos (visíveis imediatamente na decisão);
   - Campos de apoio/detalhe (candidatos a *Progressive Disclosure* / *Drawer*);
   - Regras `BR-*` e itens `SH-*` que dependem deste *Read Model*.
3. **Pacote de Triagem para o Gate 1 HITL** — tabela obrigatória contendo:
   - **Resumo quantitativo:** total de regras `BR-*`, total de `SH-*`, contagem por selo (🟢 `CONFIRMED`, 🟡 `INFERRED`, 🔴 `GAP`);
   - **Lista completa de itens 🟡 `INFERRED`** exigindo confirmação humana;
   - **Lista completa de itens 🔴 `GAP`** que **bloqueiam** geração de fatia até decisão humana explícita (resolver, isolar ou aposentar);
   - **Candidatos a `RETIRE` / `ABSORB_SHADOW` / `AUTOMATE`** para validação de intenção no Gate 1.

### Passo 3 — Gerar `.reforge/discovery/invariants.yaml`

Consolide todas as travas invioláveis de negócio e de máquina de estado extraídas em `rule-ledger.yaml` e `state-machines.md`:

```yaml
version: 1
invariants:
  - id: INV-001
    rule_ids: ["BR-001"]
    aggregate: "Order"
    statement: "order.status == 'APPROVED' => (order.total <= customer.available_credit OR order.approved_by_role == 'MANAGER')"
    enforcement_as_is: "code_and_ui"
    modal_sequence_dependency: false
    confidence: CONFIRMED

  - id: INV-002
    rule_ids: ["BR-002"]
    aggregate: "Order"
    statement: "customer.max_overdue_days > 15 => order.requires_financial_override == true"
    enforcement_as_is: "sql_static_and_modal_sequence"
    modal_sequence_dependency: true
    state_guard_needed_on_merge: "Exigir justificativa financeira explicita no comando Aprovar quando max_overdue_days > 15."
    confidence: CONFIRMED
```

> Atenção especial ao campo `modal_sequence_dependency`: sempre que uma trava no legado dependia de o usuário abrir a Tela A antes da Tela B, sinalize `true` e descreva `state_guard_needed_on_merge` para proteger a fusão `N → M` na Fase 2 e na auditoria do `chesterton-sentinel`.

### Passo 4 — Validar Discovery e acionar parada do Gate 1 HITL

Execute a validação determinística da Fase 1:

```bash
codesteer-reforge check --phase discovery --repo .
```

Atualize o trace via `scripts/trace.py` e confirme com `codesteer-reforge status --repo .`. Em seguida, entregue o **Pacote de Triagem do Gate 1 HITL** ao usuário (via `reforge-orchestrator`) e **pare** aguardando decisão humana explícita antes de qualquer trabalho da Fase 2.

---

## Guardrails Anti-Alucinação e Invariantes

1. **Zero regra inventada na síntese:** todo `BR-*` e `SH-*` citado em `decision-flows.md` e `invariants.yaml` deve existir exatamente em `.reforge/discovery/rule-ledger.yaml`.
2. **Não antecipar vereditos definitivos nem layout final:** o `flow-synthesizer` prepara o mapa de decisão e sinaliza candidatos para o Gate 1; a atribuição formal dos 5 vereditos pertence ao `value-curator` e o desenho de workspaces ao `ux-consolidator`/`interaction-designer` (somente após Gate 1 aprovado).
3. **Destaque obrigatório de incertezas:** jamais oculte ou suavize itens 🟡 `INFERRED` ou 🔴 `GAP` no resumo do Gate 1.
4. **Imutabilidade:** escreva somente em `.reforge/discovery/`.

---

## Critérios de Pronto (Definition of Done)

- [ ] Todos os fluxos relevantes mapeados nos 4 blocos de *Event Storming* (Eventos, Comandos, Políticas/Invariantes, Read Models).
- [ ] `.reforge/discovery/decision-flows.md` gerado em Português com diagramas Mermaid e Pacote de Triagem do Gate 1 destacando 100% dos 🟡 `INFERRED` e 🔴 `GAP`.
- [ ] `.reforge/discovery/invariants.yaml` gerado com rastreabilidade aos `BR-*`/`SH-*` e sinalização de dependências de sequência modal.
- [ ] `codesteer-reforge check --phase discovery --repo .` executado com código de saída `0`.
- [ ] Trace atualizado via `scripts/trace.py` e fluxo pausado para aprovação humana no **Gate 1 HITL**.
