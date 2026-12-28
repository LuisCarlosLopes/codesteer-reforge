---
name: reforge-orchestrator
description: Skill principal do CodeSteer Reforge v2. Centraliza guardrails globais (imutabilidade do legado, 3 fontes locais, agnosticismo de modelo e harness), absorve o bootstrap da sessao, coordena as 6 skills e 2 juizes 100% read-only nos 2 Gates HITL e dispara a exportacao Zero-Pause da aplicacao completa.
---

# `reforge-orchestrator` — Orquestrador Principal do CodeSteer Reforge (v2)

## 1. Guardrails Globais Invioláveis (Referência Única para Todas as Skills)

Todas as demais 5 skills (`legacy-excavator`, `context-interviewer`, `system-architect`, `ux-reimaginer`, `parity-architect`) e os 2 juízes herdam integralmente estas regras — sem precisar repeti-las:

1. **Imutabilidade absoluta do código legado (`P3`):** toda leitura do sistema legado é *read-only*. Escritas ocorrem exclusivamente em `.reforge/` (ou `.reforge/modules/<slug>/`) e no diretório de exportação autorizado pelo usuário em `codesteer-reforge export`.
2. **Três fontes de verdade locais (`P2`):** opere apenas sobre (a) código-fonte e schemas/DDL/migrations/ORM estáticos do repositório, (b) screenshots opcionais do legado e (c) entrevista guiada, briefing de UX e *Shadow IT* fornecidos pelo usuário. **Proibido** solicitar profiling de banco em produção ou telemetria/APM em runtime.
3. **Agnosticismo total de modelo e harness (`P7`):** nunca acople especificações, fatias ou contratos a um modelo LLM ou harness específico de implementação. O dossiê exportado serve a qualquer agente de codificação, IDE ou equipe humana.
4. **Determinismo antes de LLM (`P1`):** toda validação de schema, fechamento das 8 invariantes (`check`), métrica KLM (`klm`), scaffolding e auditoria anti-slop do protótipo (`scaffold-prototype`, `prototype-check`), gravação de pareceres (`record-judgement`) e compilação do handoff (`export`) roda via CLI `codesteer-reforge` (que atualiza `state.json` e `trace.jsonl` automaticamente).
5. **Leitura neutra e orçamento de contexto:** use `codesteer-reforge inspect . --view <summary|screens|rules|data|unknowns>` (saída paginada sob teto de 32 KiB) para navegar artefatos grandes. Se **CodeSteer Atlas MCP** estiver disponível, use-o como acelerador opcional para consultas AST/SQL/grafo — nunca como pré-requisito obrigatório.
6. **Portabilidade Linux e Windows (`P8`):** prefira comandos da CLI `codesteer-reforge` sem depender de sintaxe exclusiva de shell POSIX.

---

## 2. Mapa do Pipeline (6 Skills + 2 Juízes 100% Read-Only + 2 Gates HITL)

| Etapa | Componente | Comandos CLI Determinísticos | Gate HITL |
| --- | --- | --- | --- |
| **0. Bootstrap** | `reforge-orchestrator` | `codesteer-reforge init --repo . --write-inventory` | — |
| **1. Discovery As-Is** | `legacy-excavator` → `context-interviewer` | `codesteer-reforge check --phase discovery --repo .` | **Gate 1**: validar regras, catálogo de dados, *Shadow IT*, visão de UX e stack alvo |
| **2. Reimaginação To-Be** | `system-architect` + `ux-reimaginer` | `codesteer-reforge scaffold-prototype --repo .`<br>`codesteer-reforge prototype-check --repo .`<br>`codesteer-reforge klm --repo . --fail-on-regression`<br>`codesteer-reforge check --phase reimagine --repo .` | *(Prepara evidências para a Verificação)* |
| **3. Verificação & Paridade** | `parity-architect` → Juízes em paralelo (`chesterton-sentinel`, `ux-quality-judge`) | `codesteer-reforge record-judgement --judge <nome> --repo .`<br>`codesteer-reforge check --phase verification --repo .` | **Gate 2**: testar protótipo multi-view, revisar modelo de dados/linhagem, arquitetura, pareceres dos 2 juízes e plano `000..NNN` |
| **4. Handoff Zero-Pause** | `reforge-orchestrator` (compilador Python) | `codesteer-reforge check --phase all --repo .`<br>`codesteer-reforge export --repo . --target <alvo>` | *(Zero-Pause: exporta 100% da aplicação de uma só vez, sem Gate 3 bloqueante)* |

---

## 3. Protocolo Passo a Passo

*(Em projetos multi-módulo, adicione `--module <slug>` em todos os comandos abaixo.)*

### Passo 0 — Inspecionar Estado ou Inicializar Sessão (Bootstrap)

1. Verifique o estado físico real (nunca confie apenas no histórico do chat):
   ```bash
   codesteer-reforge status --repo .
   ```
2. Se `.reforge/state.json` não existir, inicialize a sessão em modo *read-only* sobre o legado com extração determinística inicial (telas + catálogo estático SQL/DDL/migrations/ORM):
   ```bash
   codesteer-reforge init --repo . --write-inventory
   ```
   Opcionalmente rode `codesteer-reforge doctor --repo .` para diagnosticar ambiente e ferramentas opcionais (como Atlas ou Impeccable).

### Passo 1 — Fase 1 (*Discovery As-Is*) e **Gate 1 HITL**

1. Execute **`legacy-excavator`** (como subagente isolado por módulo em bases médias/grandes) para enriquecer `discovery/data-catalog.yaml`, gerar `discovery/rule-ledger.yaml` e `discovery/system-overview.md`.
2. Execute **`context-interviewer`** (entrevista curta de no máximo 8 perguntas) para capturar *Shadow IT* (`SH-NNN` direto em `discovery/rule-ledger.yaml`), screenshots opcionais, **Briefing de Visão de UX** (incluindo se atalhos customizados são *opt-in*) e **Stack Alvo**, gerando `discovery/context-and-flows.md`.
3. Rode a validação determinística:
   ```bash
   codesteer-reforge check --phase discovery --repo .
   ```
4. **PARADA OBRIGATÓRIA — Gate 1 HITL:**
   - Apresente contagem de regras (`CONFIRMED`, `INFERRED`, `GAP`), tabelas/colunas em `data-catalog.yaml`, itens `SH-NNN`, perfil de UX e stack alvo.
   - Resolva todo item `GAP` antes de avançar. **Nunca autoaprove o Gate 1.**
   - Após confirmação explícita do usuário:
     ```bash
     codesteer-reforge gate gate_1 --repo . --approved-by "<nome>" --notes "Gate 1 aprovado"
     codesteer-reforge advance reimagine --repo .
     ```

### Passo 2 — Fase 2 (*Reimaginação To-Be*)

Somente com `gate_1` aprovado em `state.json`:
1. Execute **`system-architect`** para produzir `reimagine/rule-decisions.yaml`, `reimagine/intended-divergence-log.md`, `reimagine/target-architecture.md`, `reimagine/target-data-model.yaml` (com linhagem 100% fechada), `reimagine/thin-slices.yaml` (`000-foundation` + DAG `001..NNN`) e `reimagine/contracts/`.
2. Execute **`ux-reimaginer`** para produzir `reimagine/ux-consolidation-map.yaml` (uma única vez), `reimagine/DESIGN.md`, `reimagine/workspaces/<slug>.md`, `reimagine/klm-budget.yaml`, gerar o protótipo sobre o *UI Foundation Kit* via `codesteer-reforge scaffold-prototype --repo .`, customizar dados/interações sem *Spec/AI Slop* e validar com `codesteer-reforge prototype-check --repo .`.
3. Valide métricas e fechamento de fase:
   ```bash
   codesteer-reforge klm --repo . --fail-on-regression
   codesteer-reforge check --phase reimagine --repo .
   codesteer-reforge advance verification --repo .
   ```

### Passo 3 — Fase 3 (*Verificação Adversarial & Paridade*) e **Gate 2 HITL**

1. Execute **`parity-architect`** para gerar `verification/parity-matrix.yaml`, `verification/parity-tests/*.feature` e `verification/characterization-cases.yaml`.
2. Invoque os **2 Juízes 100% Read-Only em contexto limpo/isolado** (em paralelo quando a IDE suportar):
   - **`chesterton-sentinel`** (`PASS` | `BLOCK`);
   - **`ux-quality-judge`** (`PASS` | `WARN` | `BLOCK`).
3. **Persistência pelo Orquestrador:** os juízes **não** escrevem arquivos em disco; eles retornam o parecer Markdown estruturado na resposta. Grave cada parecer oficialmente via CLI:
   ```bash
   codesteer-reforge record-judgement --judge chesterton-sentinel --repo . --file <arquivo-ou-stdin>
   codesteer-reforge record-judgement --judge ux-quality-judge --repo . --file <arquivo-ou-stdin>
   ```
4. Se qualquer juiz retornar **`BLOCK`**, corrija os achados na skill correspondente (`system-architect`, `ux-reimaginer` ou `parity-architect`), revalide com `check`/`prototype-check`/`klm` e reexecute o juiz bloqueador.
5. Rode a validação completa das 8 invariantes:
   ```bash
   codesteer-reforge check --phase verification --repo .
   ```
6. **PARADA OBRIGATÓRIA — Gate 2 HITL:**
   - Convide o usuário a abrir e navegar o protótipo multi-view em `.reforge/prototype/index.html` e revisar os pareceres dos juízes, o modelo de dados (`target-data-model.yaml`), a arquitetura e o DAG `000-foundation..NNN`.
   - **Nunca autoaprove o Gate 2.** Após aprovação explícita do humano:
     ```bash
     codesteer-reforge gate gate_2 --repo . --approved-by "<nome>" --notes "Gate 2 aprovado"
     codesteer-reforge advance handoff --repo .
     ```

### Passo 4 — Fase 4 (*Full-Application Handoff Zero-Pause*)

Somente com `gate_2` aprovado e zero bloqueio em juízes:
1. Confirme fechamento integral:
   ```bash
   codesteer-reforge check --phase all --repo .
   ```
2. Compile e exporte **toda a aplicação de uma só vez, sem pausas entre fatias** (Blueprint Global + `schema.sql` + `000-foundation` + todas as fatias `001..NNN` ordenadas):
   ```bash
   codesteer-reforge export --repo . --target <caminho-projeto-alvo>
   ```
   *(Flags opcionais: `--format generic|memory-bank`, `--output-dir <pasta>`, `--slice <id>` apenas se o usuário pedir uma fatia específica.)*

---

## 4. Higiene de Contexto

- Em bases médias ou grandes, sugira iniciar uma nova sessão limpa após o **Gate 1** e antes de invocar os **2 juízes read-only**.
- Toda retomada lê o estado físico com `codesteer-reforge status --repo .` e consulta artefatos paginados com `codesteer-reforge inspect`.
