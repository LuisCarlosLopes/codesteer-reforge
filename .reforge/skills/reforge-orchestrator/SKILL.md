---
name: reforge-orchestrator
description: Orquestra a maquina de estados fisica do CodeSteer Reforge nas 4 fases (Discovery As-Is, Re-imagination To-Be, Verification e Handoff de Thin Slices) e nos 3 Gates HITL obrigatorios, aplicando validacoes deterministicas via scripts Python e protocolo de higiene de contexto.
---

# `reforge-orchestrator` — Orquestrador das 4 Fases e 3 Gates HITL

## Objetivo

Conduzir o pipeline completo do **CodeSteer Reforge** de forma determinística e auditável, garantindo que:
1. Cada fase só inicie quando as pré-condições físicas da fase anterior forem provadas em `.reforge/state.json` (`scripts/trace.py`);
2. Nenhuma transição viole o fechamento matemático de regras (`scripts/ledger_check.py`) nem o orçamento ergonômico (`scripts/klm_calc.py`);
3. Os **3 Gates Humanos (HITL)** nunca sejam pulados nem autoaprovados pelo agente;
4. O contexto da conversa permaneça limpo entre módulos pesados.

---

## Pré-condições e Entradas

- Repositório legado previamente inicializado com `reforge-init` (presença de `.reforge/state.json` e `.reforge/trace.jsonl`).
- Acesso às skills canônicas dos **10 agentes** e aos **2 juízes independentes read-only** em `.reforge/`.
- Ferramentas operacionais:
  - **CodeSteer Atlas MCP** (`atlas_status`, `atlas_brief`, `atlas_graph`, `atlas_search`, `atlas_context`, `atlas_expand`) — **opcional/sugerido** (não mandatório) na Camada 0 para acelerar bases médias/grandes;
  - **CodeSteer File Reader MCP** (opcional: leitura cirúrgica de especificações Markdown e tarefas);
  - **CodeSteer Reforge CLI** (`codesteer-reforge`: `doctor`, `inspect`, `evidence`, `status`, `check`, `klm`, `gate`, `advance`, `export` / `scripts/trace.py`, `scripts/ledger_check.py`, `scripts/klm_calc.py`, `scripts/adapter_runner.py`, `scripts/evidence.py`);
  - **Destino de handoff agnóstico:** dossiês autossuficientes de *Thin Slices* exportáveis para qualquer harness de implementação, IDE agêntica ou equipe de engenharia.

---

## Mapa Completo de Componentes Orquestrados

| Fase | Agentes / Juízes | Validação Determinística Obrigatória | Gate HITL |
| --- | --- | --- | --- |
| **Camada 0 (Setup)** | `reforge-init` | `codesteer-reforge init`, `codesteer-reforge adapt --write-inventory` | — |
| **Fase 1 — Discovery As-Is** | 1. `cartographer`<br>2. `rule-excavator`<br>3. `context-interviewer`<br>4. `flow-synthesizer` | `codesteer-reforge check --phase discovery` (`scripts/ledger_check.py`) | **Gate 1 HITL**: validar regras extraídas, resolver 🟡 `INFERRED` / 🔴 `GAP` e confirmar *Shadow IT* |
| **Fase 2 — Re-imagination To-Be** | 5. `value-curator`<br>6. `ux-consolidator`<br>7. `interaction-designer`<br>8. `target-architect` | `codesteer-reforge klm` (`scripts/klm_calc.py`) + `codesteer-reforge check --phase reimagine` (`scripts/ledger_check.py`) | *(Prepara evidências para a Fase 3 e o Gate 2)* |
| **Fase 3 — Verification & Outcome Parity** | **Juiz 1 (read-only):** `chesterton-sentinel`<br>**Juiz 2 (read-only):** `ux-ergonomics-judge`<br>9. `parity-architect` | `codesteer-reforge check --phase verification` (`scripts/ledger_check.py`, 5 invariantes 100% fechadas) | **Gate 2 HITL**: testar `.reforge/prototype/index.html`, aprovar auditoria `chesterton-sentinel` (`PASS`), `ux-ergonomics-judge` (`PASS`/`WARN`) e arquitetura alvo |
| **Fase 4 — Slice Packaging & Handoff** | 10. `slice-packager` | `codesteer-reforge check --phase all` + `codesteer-reforge export --slice <NNN> --target <caminho>` | **Gate 3 HITL**: aprovar *Outcome Parity* após entrega de cada fatia no projeto alvo (em qualquer harness ou fluxo de implementação) |

---

## Saídas Exatas

O orquestrador não substitui os artefatos de cada agente; ele mantém íntegros os arquivos de controle físico:
- `.reforge/state.json` — estado atual da fase, artefatos verificados com hashes e status de aprovação de `gate_1`, `gate_2` e `gate_3`.
- `.reforge/trace.jsonl` — log estruturado append-only de todas as transições, execuções de agentes, decisões de juízes e aprovações humanas.

---

## Protocolo Passo a Passo

### Passo 1 — Inspecionar estado físico real (nunca confiar na memória do chat)

Sempre comece qualquer turno executando:

```bash
codesteer-reforge status --repo .
# Em projetos grandes / monolitos com módulos isolados:
codesteer-reforge status --repo . --module <slug-do-modulo>
```

Se `state.json` não existir, interrompa e instrua o usuário a executar `reforge-init` primeiro. *(Nos comandos abaixo, acrescente `--module <slug>` sempre que estiver operando em modo multi-módulo em `.reforge/modules/<slug>/`.)*

### Passo 2 — Conduzir a Fase 1 (*Discovery As-Is*) e pausar no Gate 1

1. Execute em sequência estrita:
   - **`cartographer`** → gera `discovery/surface.json` e `discovery/modules.md`;
   - **`rule-excavator`** → gera `discovery/rule-ledger.yaml` e `discovery/state-machines.md`;
   - **`context-interviewer`** → conduz entrevista (máx. 8 perguntas), cataloga screenshots opcionais, gera `discovery/user-context.md`, `discovery/shadow-it.yaml`, atualiza `legacy-screens.yaml` e registra `SH-NNN` em `rule-ledger.yaml`;
   - **`flow-synthesizer`** → aplica Event Storming leve, gera `discovery/decision-flows.md`, `discovery/invariants.yaml` e o resumo de triagem do Gate 1.
2. Execute a validação determinística obrigatória:
   ```bash
   codesteer-reforge check --phase discovery --repo . [--module <slug>]
   ```
   Se retornar código diferente de `0`, corrija os erros apontados por `scripts/ledger_check.py` antes de apresentar o Gate 1.
3. **PARADA OBRIGATÓRIA — Gate 1 HITL:**
   - Apresente ao usuário o resumo executivo com contagem de regras 🟢 `CONFIRMED`, lista explícita de todos os itens 🟡 `INFERRED` e 🔴 `GAP`, telas legadas candidatas à consolidação/aposentadoria e itens `SH-*` de *Shadow IT*.
   - **Proibido avançar para a Fase 2** até que o usuário confirme explicitamente a aprovação do Gate 1.
   - Após aprovação explícita do humano, registre o Gate 1 e avance a fase:
     ```bash
     codesteer-reforge gate gate_1 --repo . [--module <slug>] --approved-by "<nome>" --notes "Gate 1 aprovado"
     codesteer-reforge advance reimagine --repo . [--module <slug>]
     ```

### Passo 3 — Conduzir a Fase 2 (*Re-imagination To-Be*)

Somente com `gate_1` aprovado em `state.json`:
1. Execute em sequência estrita:
   - **`value-curator`** → gera `reimagine/rule-decisions.yaml` e `reimagine/intended-divergence-log.md`;
   - **`ux-consolidator`** → aplica OOUX (ORCA) e gera `reimagine/ux-consolidation-map.yaml` e `reimagine/information-architecture.md`;
   - **`interaction-designer`** → aplica Postura Soberana, gera `reimagine/workspaces/<slug>.md`, `reimagine/klm-budget.yaml` e `prototype/index.html`;
   - **`target-architect`** → gera `reimagine/target-architecture.md`, `reimagine/target-data-model.md` e `reimagine/thin-slices.yaml`.
2. Execute os validadores determinísticos:
   ```bash
   codesteer-reforge klm --repo . [--module <slug>] --fail-on-regression
   codesteer-reforge check --phase reimagine --repo . [--module <slug>]
   ```
   Qualquer falha em schema, alocação de regra `ui_impact: true`, `GAP` aberto ou ausência de `DIV-NNN` bloqueia a passagem para a Fase 3.

### Passo 4 — Conduzir a Fase 3 (*Verification & Outcome Parity*) e pausar no Gate 2

1. Invoque os **2 Juízes Independentes Read-Only** em contexto isolado (eles nunca editam as especificações que auditam):
   - **`chesterton-sentinel`** → produz `verification/chesterton-judgement.md` com veredito `PASS` ou `BLOCK`.
   - **`ux-ergonomics-judge`** → produz `verification/ux-judgement.md` com veredito `PASS`, `WARN` ou `BLOCK`.
2. Se `chesterton-sentinel` ou `ux-ergonomics-judge` retornar **`BLOCK`**, retorne obrigatoriamente ao agente correspondente da Fase 2 (`value-curator`, `ux-consolidator`, `interaction-designer` ou `target-architect`), corrija os achados, revalide `ledger_check.py`/`klm_calc.py` e reexecute os juízes.
3. Com os juízes liberados, execute o **`parity-architect`** para gerar `verification/parity-matrix.yaml` e `verification/parity-tests/*.feature`.
4. Execute a validação fechada completa:
   ```bash
   codesteer-reforge check --phase verification --repo . [--module <slug>]
   ```
5. **PARADA OBRIGATÓRIA — Gate 2 HITL:**
   - Instrua o usuário a abrir e testar o protótipo clicável `prototype/index.html` no navegador, revisar `chesterton-judgement.md`, `ux-judgement.md`, o ganho calculado pelo `klm_calc.py` e `target-architecture.md` / `thin-slices.yaml`.
   - **Proibido avançar para a Fase 4** sem aprovação explícita do humano no Gate 2 registrada em `state.json`:
     ```bash
     codesteer-reforge gate gate_2 --repo . [--module <slug>] --approved-by "<nome>" --notes "Gate 2 aprovado"
     codesteer-reforge advance handoff --repo . [--module <slug>]
     ```

### Passo 5 — Conduzir a Fase 4 (*Slice Packaging & Handoff*) e fechar o Gate 3

Somente com `gate_2` aprovado em `state.json`:
1. Execute o **`slice-packager`** para gerar os dossiês em `handoff/slices/<NNN>-<slug>/`.
2. Rode a validação final:
   ```bash
   codesteer-reforge check --phase all --repo . [--module <slug>]
   ```
3. Quando o usuário autorizar o diretório alvo, execute o export agnóstico da fatia (com `--format generic|memory-bank` ou `--output-dir` conforme a convenção do projeto/harness alvo):
   ```bash
   codesteer-reforge export --slice <NNN>-<slug> --repo . [--module <slug>] --target <caminho-projeto-alvo>
   ```
4. **PARADA OBRIGATÓRIA — Gate 3 HITL (por fatia entregue):**
   - Após a fatia ser implementada no projeto alvo (em qualquer harness de codificação, IDE agêntica ou por desenvolvedores humanos) com todos os testes `@outcome-parity`, `@invariant`, `@intended-divergence` e `@keyboard-ergonomics` verdes, apresente as evidências ao usuário e registre a aprovação do Gate 3 para a fatia em `.reforge/state.json` antes de exportar a próxima fatia.

---

## Protocolo de Higiene de Contexto (Anti-Saturação)

Para evitar efeito *lost in the middle* e degradação de qualidade em sistemas médios ou grandes:
1. **Ponto de pausa limpo:** ao concluir módulos pesados do `rule-excavator`, ao fechar o Gate 1, ao fechar a Fase 2 e antes de invocar os Juízes Read-Only (`chesterton-sentinel` e `ux-ergonomics-judge`), **sugira explicitamente ao usuário iniciar uma nova sessão/chat limpo** e retomar com `reforge-orchestrator`.
2. **Retomada 100% determinística:** toda retomada lê `.reforge/state.json` (via `codesteer-reforge status --repo .`) e apenas os artefatos estritamente necessários da fase corrente (usando **CodeSteer File Reader MCP** para leitura cirúrgica de Markdown e **CodeSteer Atlas MCP** para código), nunca recarregando históricos longos de chat.
3. **Isolamento dos Juízes:** `chesterton-sentinel` e `ux-ergonomics-judge` devem sempre rodar em subagente/sessão isolada, em modo estritamente *read-only* sobre as specs produzidas.

---

## Guardrails Anti-Alucinação e Invariantes

1. **Nunca pular validadores determinísticos:** toda afirmação de "fase pronta" exige saída real (`exit code 0`) de `scripts/ledger_check.py` / `scripts/klm_calc.py` e atualização física via `scripts/trace.py`.
2. **Nunca autoaprovar Gates HITL:** `gate_1`, `gate_2` e `gate_3` exigem resposta explícita do usuário humano.
3. **Agnóstico de harness de implementação:** o orquestrador para no handoff das *Thin Slices* autossuficientes e na conferência objetiva do Gate 3; ele não impõe um harness específico de codificação nem substitui o fluxo de implementação/code-review/PR escolhido pelo time.
4. **Três fontes de verdade locais:** proibido solicitar profiling de banco em produção ou telemetria/APM ao vivo em qualquer fase.
5. **Imutabilidade do código legado:** nenhuma fase pode modificar arquivos do projeto legado analisado.

---

## Critérios de Pronto (Definition of Done)

- [ ] `.reforge/state.json` e `.reforge/trace.jsonl` refletem fielmente todas as fases executadas e os gates aprovados.
- [ ] Todos os comandos determinísticos da fase atual (`codesteer-reforge status`, `check`, `klm`) foram executados com evidência real de saída `0`.
- [ ] Nenhum Gate HITL foi ultrapassado sem aprovação explícita do humano.
- [ ] Pausas de higiene de contexto foram oferecidas nos marcos pesados de transição.
- [ ] Próximo agente ou ação humana claramente informado ao usuário ao final de cada turno.
