---
name: target-architect
description: Fase 2 (Re-imagination To-Be) — Define paradigma alvo, Bounded Contexts, arquitetura e contratos orientados aos Read Models da nova UX (proibida decomposicao 1:1 sem justificativa), modelo de dados alvo e fatiamento em Thin Slices, validando a Fase 2 com codesteer-reforge check --phase reimagine.
---

# `target-architect` — Arquitetura Alvo, Modelo de Dados e *Thin Slices* (Fase 2)

## Objetivo

Projetar a arquitetura alvo, os *Bounded Contexts*, o modelo de dados e o plano de fatiamento incremental em **Thin Slices** que dão sustentação real às regras curadas e aos *Read Models* da nova UX consolidada — fechando a **Fase 2** com validação determinística completa (`codesteer-reforge check --phase reimagine`) antes da entrada na Fase 3 (Juízes Adversariais + `parity-architect`).

---

## Pré-condições e Entradas

1. `.reforge/discovery/surface.json`, `.reforge/discovery/modules.md`, `.reforge/discovery/decision-flows.md` e `.reforge/discovery/invariants.yaml`.
2. `.reforge/reimagine/rule-decisions.yaml` e `.reforge/reimagine/intended-divergence-log.md`.
3. `.reforge/reimagine/ux-consolidation-map.yaml`, `.reforge/reimagine/information-architecture.md`, `.reforge/reimagine/workspaces/*.md` e `.reforge/reimagine/klm-budget.yaml`.
4. Opcional: consultas pontuais a `atlas_graph` via **CodeSteer Atlas MCP** para confirmar dependências *downstream* e contratos de integração que não podem quebrar.

> **Proibição absoluta:** não peça profiling de banco de dados em produção nem métricas de APM ao vivo; baseie o modelo de dados e a estratégia de convivência exclusivamente no DDL estático, regras e contexto validado no Gate 1.

---

## Saídas Exatas

1. **`.reforge/reimagine/target-architecture.md`** — decisão de paradigma, *Bounded Contexts*, fronteiras de módulos/serviços, contratos API/BFF orientados aos *Read Models* dos workspaces, proteção de integrações *downstream* e ADRs de arquitetura.
2. **`.reforge/reimagine/target-data-model.md`** — modelo de dados alvo (entidades de escrita/invariantes + projeções/Read Models), mapeamento de migração a partir do DDL estático legado e estratégia de convivência incremental (*Strangler Fig* / *Anti-Corruption Layer* quando aplicável).
3. **`.reforge/reimagine/thin-slices.yaml`** — catálogo ordenado de fatias verticais (*Thin Slices*) prontas para futura verificação e empacotamento pelo `slice-packager` para implementação em qualquer harness ou equipe de engenharia.
4. Validação determinística executada com `codesteer-reforge check --phase reimagine --repo .` (`scripts/ledger_check.py`) e registro no `scripts/trace.py`.

---

## Protocolo Passo a Passo

### Passo 1 — Conferir contratos *downstream* e escolher paradigma alvo

1. Se o **CodeSteer Atlas MCP** estiver ativo, consulte `atlas_graph` para checar integrações de saída, consumidores externos, filas ou relatórios que dependem das entidades em modernização (evitando quebras silenciosas da *Lei de Hyrum*).
2. Escolha o paradigma alvo proporcional ao domínio (ex.: **Monólito Modular** com *Bounded Contexts* claros + BFF/API dedicada aos *Read Models*, ou serviços focados somente quando houver fronteira real de escalabilidade/deploy).
3. **Regra contra decomposição 1:1 cega:** é proibido propor 1 microsserviço ou 1 endpoint CRUD por tabela/tela do legado sem justificativa arquitetural explícita. Os contratos de leitura devem servir diretamente aos **Read Models** da UX consolidada (`WS-*`), eliminando múltiplas chamadas em cascata no frontend.

### Passo 2 — Escrever `.reforge/reimagine/target-architecture.md`

Documente em Português com rigor de ADR/ARD:
1. **Paradigma Alvo e Stack Recomendada** (justificando trade-offs e simplicidade operacional);
2. **Mapa de *Bounded Contexts*** com diagrama Mermaid (`flowchart TB` ou `flowchart LR`) ligando Workspaces (`WS-*`) → Contratos/BFF (*Read Models* & *Commands*) → Domínio/Invariantes → Persistência/Integrações;
3. **Camada de Invariantes e *State Guards* no Domínio:** comprove que **nenhuma** `state_guard` de `ux-consolidation-map.yaml` depende apenas do frontend — toda trava crítica (`BR-*`, `INV-*`) é reforçada autoritativamente no domínio/backend;
4. **Preservação de Contratos *Downstream*:** como consumidores externos identificados em `surface.json` / `atlas_graph` continuam atendidos sem regressão;
5. **Resumo de Divergências Intencionais (`DIV-*`)** com impacto arquitetural.

### Passo 3 — Escrever `.reforge/reimagine/target-data-model.md`

Documente em Português:
1. **Diagrama Mermaid `erDiagram`** do modelo alvo por *Bounded Context*;
2. **Separação Escrita vs. Leitura (*Read Models*):**
   - Tabelas/agregados de escrita que garantem atomicidade dos invariantes (`INV-*`);
   - Projeções/views/consultas compostas que alimentam os workspaces consolidados (incluindo campos absorvidos de *Shadow IT* `SH-*`);
3. **Mapa de Migração Legado (DDL Estático) → Modelo Alvo:** tabela de correspondência coluna/entidade, transformações necessárias e estratégia de convivência por fatia (sem exigir acesso a banco de produção).

### Passo 4 — Projetar o Fatiamento Vertical em `.reforge/reimagine/thin-slices.yaml`

Fatie o sistema em **Thin Slices** verticais que entregam valor operacional ponta-a-ponta (Domínio + Dados + Contrato + Workspace + Testes de Paridade) e possam ser entregues de forma incremental e isolada (`1 fatia = 1 branch/PR revisável`) em qualquer harness ou fluxo de desenvolvimento:

```yaml
version: 1
slices:
  - id: "001-order-release"
    order: 1
    title: "Workspace Consolidado de Liberacao de Pedidos e Absorcao de Margem"
    bounded_context: "order_release"
    goal: "Substituir SCR-001..SCR-006 e a planilha SH-001 pelo workspace WS-001 mantendo 100% das travas de credito."
    workspaces: ["WS-001"]
    rule_ids: ["BR-001", "BR-002", "SH-001"]
    retired_rule_ids: ["BR-003"]
    intended_divergence_ids: ["DIV-001", "DIV-002"]
    invariant_ids: ["INV-001", "INV-002"]
    dependencies: []
    delivery_scope: "FEATURE"
    acceptance_focus:
      - "Paridade de alcada gerencial (BR-001) e bloqueio > 15 dias (BR-002)"
      - "Calculo nativo de margem liquida identico a planilha de referencia (SH-001)"
      - "Reducao KLM validada por scripts/klm_calc.py e operacao 100% teclado"
```

Verifique que **100%** das regras ativas (`PRESERVE`, `EVOLVE`, `AUTOMATE`, `ABSORB_SHADOW`) estão distribuídas em pelo menos uma fatia de `thin-slices.yaml`, respeitando ordem lógica de dependências (priorizando a dor principal indicada no `user-context.md`).

### Passo 5 — Executar validação determinística da Fase 2 antes da Fase 3

Execute obrigatoriamente os dois validadores determinísticos:

```bash
codesteer-reforge klm --file .reforge/reimagine/klm-budget.yaml
codesteer-reforge check --phase reimagine --repo .
```

Se `scripts/ledger_check.py` retornar código diferente de `0` (ex.: regra `PRESERVE`/`EVOLVE`/`ABSORB_SHADOW` com `ui_impact: true` sem alocação em `ux-consolidation-map.yaml`, `GAP` aberto, `DIV-*` ausente ou erro de schema), **bloqueie a transição para a Fase 3**, corrija a origem na Fase 2 e reexecute até obter código de saída `0`.

Atualize o trace via `scripts/trace.py` (`codesteer-reforge status --repo .`) e informe ao `reforge-orchestrator` que a Fase 2 está pronta para auditoria independente pelos Juízes Read-Only (`chesterton-sentinel` e `ux-ergonomics-judge`) na Fase 3 (recomendando pausa limpa de contexto antes de invocar os juízes).

---

## Guardrails Anti-Alucinação e Invariantes

1. **Zero decomposição 1:1 gratuita:** não replique tabelas, controllers ou telas antigas 1:1 na arquitetura alvo sem justificativa explícita.
2. **Invariantes autoritativos no domínio:** toda `state_guard` de UI deve ter correspondência obrigatória no domínio/API — nunca confie apenas em botão desabilitado no navegador.
3. **Separação clara entre arquitetura e codificação:** `target-architect` define arquitetura de referência, modelo de dados e *Thin Slices*; ele não escreve plano de diffs arquivo-a-arquivo nem código de produção (executados após o Gate 2 no harness ou fluxo de implementação escolhido).
4. **Validação determinística obrigatória:** proibido encerrar a Fase 2 sem `codesteer-reforge check --phase reimagine --repo .` retornando `0`.

---

## Critérios de Pronto (Definition of Done)

- [ ] `.reforge/reimagine/target-architecture.md` gerado em Português com Bounded Contexts, contratos orientados a *Read Models*, enforcement de *state guards* no domínio e proteção *downstream*.
- [ ] `.reforge/reimagine/target-data-model.md` gerado em Português com `erDiagram`, separação escrita/leitura e estratégia de migração baseada apenas em DDL estático.
- [ ] `.reforge/reimagine/thin-slices.yaml` gerado cobrindo 100% das regras ativas em fatias verticais ordenadas para futuro handoff agnóstico de harness.
- [ ] `codesteer-reforge klm --file .reforge/reimagine/klm-budget.yaml` e `codesteer-reforge check --phase reimagine --repo .` executados com código de saída `0`.
- [ ] Trace atualizado via `scripts/trace.py` e transição sinalizada para a Fase 3 (Juízes Read-Only + `parity-architect`).
