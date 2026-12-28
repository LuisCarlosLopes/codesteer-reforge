# Arquitetura — CodeSteer Reforge (v2)

## 1. Visão Geral e Motivação

Sistemas legados raramente falham por falta de código; eles travam porque o conhecimento de negócio está enterrado em telas fragmentadas, validações acopladas à interface (*Smart UI*), triggers/procedures de banco e planilhas paralelas (*Shadow IT*).

Ao mesmo tempo, abordagens ingênuas de modernização com IA falham em três frentes:
1. **Tradução direta tela→tela (1:1) ou *AI/Spec Slop* na UI:** reproduz gargalos antigos ou gera telas genéricas poluídas com jargões internos de especificação.
2. **Perda silenciosa de dados e invariantes:** omitir colunas, precisão decimal (`DECIMAL(14,2)` → `FLOAT`), constraints ou guardas de estado quebra a paridade em produção.
3. **Leitura cega de repositórios e handoff fragmentado:** despejar código inteiro no contexto estoura tokens, e pausar a cada fatia durante a implementação faz o harness perder a arquitetura global.

O **CodeSteer Reforge v2** resolve esses problemas com um **motor híbrido determinístico + topologia enxuta de 6 skills + 2 juízes 100% read-only**, culminando em um **Full-Application Handoff *Zero-Pause*** agnóstico de modelo LLM e de harness:

```mermaid
flowchart LR
    Atlas["CodeSteer Atlas MCP (Opcional / Sugerido) - AST, SQL, Git e Grafo de Impacto"]
    Adapters["Source Adapters + data_extractor.py - UI + DDL/Migrations/ORM/VB6/Delphi"]
    Reforge["CodeSteer Reforge v2 - 6 Skills + 2 Juizes Read-Only + Motores Python"]
    Harness["Qualquer Harness de Implementacao, IDE Agentica, Modelo LLM ou Equipe Humana"]

    Atlas -. "Consultas de subgrafo sob demanda" .-> Reforge
    Adapters --> Reforge
    Reforge -- "Full-Application Blueprint + schema.sql + 000-foundation..NNN (Zero-Pause)" --> Harness
```

---

## 2. Fontes de Verdade (Escopo Estrito e Local — P2)

Por decisão arquitetural (`ADR-002`), o Reforge opera exclusivamente sobre **3 fontes de verdade locais**, sem exigir acesso a bancos de produção, profiling vivo ou telemetria/APM:

1. **Código-fonte e schemas/DDL/migrations/ORM estáticos do repositório:** extraídos de forma determinística por `SourceAdapter`s + `scripts/data_extractor.py` e, opcionalmente, acelerados pelo **CodeSteer Atlas MCP**.
2. **Screenshots do sistema legado (opcionais):** capturas de tela fornecidas pelo usuário para documentar densidade atual, rótulos reais e fluxos visuais difíceis de renderizar localmente.
3. **Entrevista guiada com o usuário, Briefing de Visão de UX e *Shadow IT*:** respostas estruturadas sobre dores operacionais, regras aposentadas, planilhas/workarounds paralelos, estética desejada, atalhos de teclado *opt-in* e stack alvo.

---

## 3. Arquitetura em Camadas, 4 Fases Operacionais e 2 Gates HITL

```mermaid
flowchart TB
    subgraph L0["Camada 0 - Substrato Deterministico Local (Read-Only no Legado)"]
        M1["CodeSteer Atlas MCP (Opcional) - atlas_brief, atlas_graph, atlas_search, atlas_context, atlas_expand"]
        M2["Source Adapters + data_extractor.py - DefaultAtlas, VB6, Delphi, DDL/Migrations/ORM"]
        M3["Motores Python - trace.py, ledger_check.py (8 inv.), klm_calc.py, prototype_check.py, evidence.py, ui_kit, slice_exporter.py"]
    end

    subgraph F1["Fase 1 - Discovery As-Is"]
        S1["1. legacy-excavator - Mapa estrutural, rule-ledger.yaml, data-catalog.yaml e system-overview.md"]
        S2["2. context-interviewer - Entrevista curta (ate 8 perguntas), Shadow IT (SH-NNN), Briefing UX e context-and-flows.md"]
        S1 --> S2
    end

    subgraph F2["Fase 2 - Reimaginacao To-Be"]
        S3["3. system-architect - 5 Vereditos, intended-divergence-log.md, target-data-model.yaml, contratos e thin-slices.yaml (000..NNN)"]
        S4["4. ux-reimaginer - Event Storming + OOUX, DESIGN.md, workspaces, klm-budget.yaml, scaffold-prototype e prototype-check"]
        S3 --> S4
    end

    subgraph F3["Fase 3 - Verificacao Adversarial e Paridade"]
        J1["Juiz 1 Read-Only - chesterton-sentinel (PASS / BLOCK)"]
        J2["Juiz 2 Read-Only - ux-quality-judge (PASS / WARN / BLOCK)"]
        S5["5. parity-architect - parity-matrix.yaml, parity-tests/*.feature e characterization-cases.yaml"]
        J1 --> S5
        J2 --> S5
    end

    subgraph F4["Fase 4 - Compilacao Deterministica Zero-Pause"]
        EXP["codesteer-reforge export (slice_exporter.py) - Blueprint Global + schema.sql + 000-foundation..NNN"]
    end

    L0 --> F1
    F1 --> G1{"Gate 1 HITL - Validar Regras, Lacunas GAP/INFERRED, Banco As-Is e Shadow IT"}
    G1 --> F2
    F2 --> F3
    F3 --> G2{"Gate 2 HITL - Testar Prototipo (preview), Aprovar Juizes, Dados e Arquitetura"}
    G2 --> F4
    F4 --> DONE(["Sessao Concluida - state: completed"])
```

---

## 4. Catálogo Completo de Componentes v2 (6 Skills + 2 Juízes Read-Only)

Na versão v2 (`ADR-010`), a topologia foi consolidada de 12 skills para **6 skills canônicas + 2 juízes verdadeiramente read-only**, eliminando handoffs artificiais entre agentes intermediários e movendo toda compilação mecânica para Python determinístico.

### 4.1 Orquestrador (Skill 1)
- **`reforge-orchestrator`**: centraliza guardrails globais (imutabilidade do legado, 3 fontes locais, agnosticismo de modelo e harness), absorve o bootstrap da sessão (`init` + `extract-data`), coordena a máquina de estados física (`state.json` / `trace.jsonl`), aplica os **2 Gates HITL obrigatórios**, registra o parecer dos 2 juízes *read-only* via `codesteer-reforge record-judgement` e dispara o `codesteer-reforge export` *Zero-Pause* após o Gate 2.

### 4.2 Fase 1 — *Discovery As-Is* (Skills 2 e 3)
| Skill | Responsabilidade | Fontes / Comandos | Artefatos Gerados |
| --- | --- | --- | --- |
| **`legacy-excavator`** | Mapeia módulos, entry points, *blast radius*, regras de negócio, fórmulas, máquinas de estado, RBAC, integrações e catálogo estático de banco de dados. | `adapt`, `extract-data --write`, `inspect`, Atlas MCP *(opcional)* | `discovery/rule-ledger.yaml`, `discovery/data-catalog.yaml`, `discovery/legacy-screens.yaml`, `discovery/system-overview.md` |
| **`context-interviewer`** | Conduz entrevista HITL curta (máx. 8 perguntas) para capturar dores operacionais, *Shadow IT* direto em `rule-ledger.yaml` (`SH-NNN`), screenshots opcionais, Briefing de Visão de UX (incluindo atalhos *opt-in*) e Stack Alvo. | Entrevista estruturada + screenshots/planilhas locais | `discovery/context-and-flows.md`, atualização de `SH-NNN` em `discovery/rule-ledger.yaml`, pacote de revisão do Gate 1 |

### 4.3 Fase 2 — *Re-imagination To-Be* (Skills 4 e 5)
| Skill | Responsabilidade | Regra Crítica | Artefatos Gerados |
| --- | --- | --- | --- |
| **`system-architect`** | Aplica os 5 vereditos de curadoria (`PRESERVE`, `EVOLVE`, `AUTOMATE`, `ABSORB_SHADOW`, `RETIRE`), documenta divergências `DIV-NNN`, projeta arquitetura alvo, **modelo de dados tipado com 100% de linhagem coluna-a-coluna**, contratos compartilhados (OpenAPI, RBAC, erros, eventos) e o DAG completo de fatias (`000-foundation..NNN`). | Toda tabela/coluna legada tem destino validado; integridade referencial de FKs/índices fechada; 100% das regras (UI e backend) e tabelas atribuídas às fatias. | `reimagine/rule-decisions.yaml`, `reimagine/intended-divergence-log.md`, `reimagine/target-architecture.md`, `reimagine/target-data-model.yaml`, `reimagine/contracts/*`, `reimagine/thin-slices.yaml` |
| **`ux-reimaginer`** | Aplica *Event Storming* + OOUX/ORCA sob **Modern Task-First UX**, escreve `ux-consolidation-map.yaml` uma única vez (atalhos estritamente *opt-in*), define `DESIGN.md`, especifica `workspaces/<slug>.md`, estima `klm-budget.yaml` e constrói o protótipo multi-view limpo sobre o ***UI Foundation Kit***. | Zero *Spec/AI Slop* visível (`prototype-check --strict`); rastreabilidade silenciosa via `data-reforge-*`; controles de simulação recolhidos em `[data-reforge-inspector]`. | `reimagine/ux-consolidation-map.yaml`, `reimagine/DESIGN.md`, `reimagine/workspaces/*.md`, `reimagine/klm-budget.yaml`, `prototype/*` |

### 4.4 Fase 3 — *Verification & Outcome/Data Parity* (2 Juízes Read-Only + Skill 6)
| Componente | Papel | Poder de Decisão / Persistência | Artefatos Gerados |
| --- | --- | --- | --- |
| **`chesterton-sentinel`** *(Juiz 1 — 100% read-only)* | Audita regras `PRESERVE`/`EVOLVE`/`ABSORB_SHADOW`, fidelidade de tabelas/colunas/precisão SQL e FKs/índices (`data-catalog` vs. `target-data-model`), fórmulas/arredondamentos, estados ilegais/órfãos e cobertura total em `thin-slices.yaml` e `parity-matrix.yaml`. | Veredito binário **`PASS` / `BLOCK`**. Nunca grava arquivos; o orquestrador persiste o retorno via `record-judgement`. | `verification/chesterton-judgement.md` *(gravado pela CLI)* |
| **`ux-quality-judge`** *(Juiz 2 — 100% read-only)* | Audita consolidação real `N → M` e redução de `screen_switches` (sem punir mouse), clareza do *App Shell* multi-view, ausência total de *Spec/AI Slop* visível, acessibilidade web nativa WCAG AA e mitigação segura apenas para atalhos *opt-in*. | Veredito **`PASS` / `WARN` / `BLOCK`**. Nunca grava arquivos; o orquestrador persiste o retorno via `record-judgement`. | `verification/ux-judgement.md` *(gravado pela CLI)* |
| **`parity-architect`** *(Skill 6)* | Projeta o oráculo de **Outcome, Calculation & Data Parity** cobrindo regras de UI, backend, fórmulas e invariantes de dados, garantindo correspondência literal 100% entre `parity-matrix.yaml` e os `Scenario:` físicos dos arquivos `.feature`. | Exclui comportamentos aposentados (`RETIRE`) e valida divergências aprovadas (`DIV-NNN`). | `verification/parity-matrix.yaml`, `verification/parity-tests/*.feature`, `verification/characterization-cases.yaml` |

### 4.5 Fase 4 — Compilação Determinística e Handoff *Zero-Pause* (100% Python)
Na v2, não existe mais skill LLM `slice-packager`: o módulo determinístico **`codesteer_reforge/slice_exporter.py`** (`codesteer-reforge export`) compila de uma só vez, sem truncamento e sem pausas:
- `HANDOFF.md`, `app-manifest.yaml`, `constitution.md` e `adrs/ADR-reforge-*.md`;
- `blueprint/system-architecture.md`, `blueprint/database/{schema.sql,data-dictionary.md,data-lineage.md,seed-data.yaml}`, `blueprint/ux/{DESIGN.md,navigation-and-shell.md,prototype/}` e `blueprint/shared-contracts/`;
- `slices/execution-plan.yaml` e todas as fatias `slices/000-foundation/` até `slices/NNN-*/` com `SLICE.md` enxuto (sem duplicação inline de YAML/OpenAPI/Gherkin), `manifest.yaml`, `rule-subset.yaml`, `db-delta.sql`, `contracts/`, `acceptance.feature` e `characterization-cases.yaml`.

---

## 5. Motores Determinísticos Python (`scripts/` e `codesteer_reforge/`)

1. **`scripts/data_extractor.py`** (`extract-data`): parser estático puro Python de scripts `.sql` (PostgreSQL, MySQL, SQL Server, Oracle, Firebird, SQLite), migrations, modelos ORM (Prisma, SQLAlchemy, Django, TypeORM) e queries embutidas; gera `discovery/data-catalog.yaml` no As-Is e compila `schema.sql`, `data-dictionary.md` e `data-lineage.md` no To-Be a partir de `target-data-model.yaml`.
2. **`scripts/ledger_check.py`** (`check`): valida os **9 JSON Schemas Draft 2020-12** e aplica as **8 Invariantes** de fechamento matemático (regras↔decisões, unknowns/GAP/autoridade/depends_on, UX, paridade + existência física de `.feature`, divergências `DIV-NNN`, linhagem 100% de tabelas/colunas As-Is→To-Be, integridade referencial de FKs/índices/views e cobertura 100% de regras/tabelas/workspaces/estados em `thin-slices.yaml`).
3. **`scripts/prototype_check.py`** (`prototype-check`): audita o protótipo multi-view (`.reforge/prototype/`), garantindo 0 CDN, resolução segura de ativos locais (`is_relative_to`), ausência de *Spec/AI Slop* (`PROTO_VISIBLE_SPEC_SLOP`, `PROTO_EXCESSIVE_KBD_CLUTTER`), rastreabilidade silenciosa via `data-reforge-*`, atalhos *opt-in* (`PROTO_UNREQUESTED_BROWSER_HIJACK`), contraste WCAG 2.1 AA, landmarks e integração opcional *read-only* com `pbakaus/impeccable`.
4. **`codesteer_reforge/ui_kit/`** (`scaffold-prototype`, `preview`): *UI Foundation Kit* 100% offline (`tokens.css`, `components.css`, `app_shell.js`, `icons.py`, `scaffolder.py`, `preview_server.py` em `127.0.0.1`) que gera o esqueleto multi-view limpo a partir de `ux-consolidation-map.yaml`.
5. **`scripts/trace.py`** (`gate`, `advance`, `record-judgement`): controla a máquina de estados física (`init → discovery → reimagine → verification → handoff → completed`), grava eventos com hashes SHA-256 em `trace.jsonl`, bloqueia transições inválidas e conclui automaticamente o estado ao finalizar o export completo.
6. **`scripts/klm_calc.py`** (`klm`): calcula ganho KLM-GOMS e redução de `screen_switches` legado vs. alvo.
7. **`scripts/adapter_runner.py`** (`adapt`): seleciona o `SourceAdapter` (`DefaultAtlasAdapter`, `VB6Adapter`, `DelphiAdapter`), executa staging isolado e extrai inventários de UI e dados.
8. **`scripts/evidence.py`** (`inspect`, `evidence import`, `evidence verify`): autentica evidências por SHA-256 e projeta visões paginadas sob orçamento de entrega de 32 KiB.
9. **`codesteer_reforge/slice_exporter.py`** (`export`): compila o *Full-Application Blueprint + Ordered Slices Bundle* de forma determinística, idempotente e segura contra *path traversal*.

---

## 6. Máquina de Estados: 2 Gates HITL Obrigatórios + Export *Zero-Pause*

| Transição | Pré-condição física obrigatória |
| --- | --- |
| `init → discovery` | `state.json` inicializado (`codesteer-reforge init`). |
| `discovery → reimagine` | **Gate 1 aprovado** pelo humano + `check --phase discovery` aprovado (zero `GAP`/`unknown_lifecycle` aberto sem resolução). |
| `reimagine → verification` | Artefatos de reimaginação presentes (`rule-decisions`, `ux-consolidation-map`, `klm-budget`, `target-data-model`, `thin-slices`, `prototype/index.html`) + `prototype-check` aprovado. |
| `verification → handoff` | **Gate 2 aprovado** pelo humano + `check --phase all` (8 Invariantes) aprovado + pareceres de `chesterton-sentinel` e `ux-quality-judge` registrados sem veredito `BLOCK`. |
| `handoff → completed` | Automática ao concluir `codesteer-reforge export` completo (*Zero-Pause*), ou explícita via `codesteer-reforge advance completed`. O `gate_3` permanece opcional como trilha de registro pós-handoff por fatia entregue. |

---

## 7. Escala de Confiança Obrigatória

- **🟢 `CONFIRMED`**: observado diretamente no código, DDL, ORM ou screenshot com citação `caminho:linha` (autoridade `observed` ou `derived`).
- **🟡 `INFERRED`**: deduzido por padrão estrutural ou combinação de sinais — exige validação humana no Gate 1.
- **🔴 `GAP`**: impossível provar localmente (ex.: `.frx`/`.ocx`/`.dll`/`.bpl` sem fonte ou regra tácita não esclarecida) — bloqueia avanço silencioso até triagem humana ou importação de evidência autenticada (`codesteer-reforge evidence import`).

---

## 8. Estrutura de Diretórios

### No projeto legado alvo (100% isolado em `.reforge/` ou `.reforge/modules/<slug>/`)

```text
projeto-legado-alvo/
└── .reforge/
    ├── state.json
    ├── trace.jsonl
    ├── staging/                              # Opcional (apenas VB6 CP1252 / Delphi DFM TPF0)
    ├── discovery/
    │   ├── system-overview.md
    │   ├── legacy-screens.yaml
    │   ├── data-catalog.yaml                 # DDL, migrations, ORMs, views, procedures, SQL embutido
    │   ├── rule-ledger.yaml                  # Regras BR-NNN + Shadow IT SH-NNN
    │   ├── context-and-flows.md              # Entrevista, Briefing UX, Stack Alvo e Event Storming
    │   ├── evidence-bundle.yaml              # Opcional: evidências autenticadas por SHA-256
    │   └── unreadable-binaries-gaps.yaml     # Opcional: alertas GAP de binários
    ├── reimagine/
    │   ├── rule-decisions.yaml               # 5 vereditos de curadoria
    │   ├── intended-divergence-log.md        # Registro DIV-NNN
    │   ├── target-architecture.md            # Arquitetura alvo e stack escolhida
    │   ├── target-data-model.yaml            # Schema alvo tipado + linhagem 100% + FKs/índices
    │   ├── thin-slices.yaml                  # DAG completo: 000-foundation até NNN
    │   ├── ux-consolidation-map.yaml         # Consolidação N->M, perfis UX, views e atalhos opt-in
    │   ├── DESIGN.md                         # Tokens visuais, tipografia, WCAG AA e anti-slop
    │   ├── klm-budget.yaml                   # Baseline vs. alvo (KLM e screen_switches)
    │   ├── contracts/                        # OpenAPI, auth-rbac.yaml, domain-errors.yaml, events.schema.json
    │   └── workspaces/*.md                   # Especificação funcional por workspace
    ├── prototype/                            # Protótipo multi-view offline (UI Foundation Kit)
    │   ├── index.html
    │   ├── tokens.css
    │   ├── components.css
    │   ├── app_shell.js
    │   └── app.js
    └── verification/
        ├── chesterton-judgement.md           # Persistido via record-judgement
        ├── ux-judgement.md                   # Persistido via record-judgement
        ├── parity-matrix.yaml                # Mapeamento 100% alinhado aos cenários .feature
        ├── characterization-cases.yaml       # Casos de fronteira de domínio e cálculos
        └── parity-tests/*.feature            # Cenários Gherkin verificáveis
```
