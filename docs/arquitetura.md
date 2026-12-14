# Arquitetura — CodeSteer Reforge

## 1. Visão Geral e Motivação

Sistemas legados raramente falham por falta de código; eles travam porque o conhecimento de negócio está enterrado em telas fragmentadas, validações acopladas à interface (*Smart UI*), triggers de banco e rotinas manuais paralelas (*Shadow IT*).

Ao mesmo tempo, abordagens simplistas de modernização com IA falham por dois motivos opostos:
1. **Tradução direta código→código ou tela→tela (1:1):** reproduz na stack nova os mesmos gargalos de usabilidade, acoplamentos acidentais e telas redundantes do sistema antigo.
2. **Leitura puramente textual por LLM:** em bases médias ou grandes, despejar arquivos inteiros no contexto causa estouro de tokens, efeito *lost in the middle*, cegueira de dependências cruzadas (*blast radius*) e alucinação de contratos.

O **CodeSteer Reforge** resolve os dois problemas combinando o **Modelo Ferradura Estendido** (Kazman/SEI) com um **motor híbrido determinístico + IA**:

```mermaid
flowchart LR
    Atlas["CodeSteer Atlas MCP - AST, SQL, Git, Grafo de Impacto"]
    FR["CodeSteer File Reader MCP - Leitura cirurgica de Markdown e tasks"]
    Reforge["CodeSteer Reforge - Discovery + Reimaginacao + Paridade"]
    Harness["Qualquer Harness de Implementacao, IDE Agentica ou Equipe Humana"]

    Atlas -- "Consultas de subgrafo sob demanda" --> Reforge
    Reforge -- "Dossie universal de Thin Slices (HANDOFF.md + manifest.yaml)" --> Harness
    FR -. "Leitura cirurgica de specs" .-> Reforge
    Harness -. "Evidencias de Outcome Parity (Gate 3)" .-> Reforge
```

---

## 2. Fontes de Verdade (Escopo Estrito e Local)

Por decisão arquitetural (`ADR-002`), o Reforge trabalha exclusivamente com **3 fontes de verdade locais**, sem exigir acesso a servidores de produção, APM/telemetria ao vivo ou profiling de banco de dados em produção:

1. **Código-fonte + Schemas/DDL estáticos do repositório:** lidos de forma estruturada via **CodeSteer Atlas MCP** (e normalizados por *Source Adapters* quando houver stacks antigas).
2. **Screenshots do sistema legado (opcionais):** capturas de tela fornecidas pelo usuário para documentar fluxos visuais, densidade atual e labels reais quando o código de UI é difícil de renderizar localmente.
3. **Entrevista guiada com o usuário e Shadow IT:** respostas estruturadas sobre dores operacionais, telas que podem ser aposentadas, regras que devem evoluir e planilhas/workarounds paralelos usados fora do sistema.

---

## 3. Arquitetura em 5 Camadas e 4 Fases Operacionais

```mermaid
flowchart TB
    subgraph L0["Camada 0 - Substrato Deterministico Local"]
        M1["CodeSteer Atlas MCP - atlas_brief, atlas_graph, atlas_search, atlas_context, atlas_expand"]
        M2["Source Adapters - DefaultAtlasAdapter no MVP + VB6/Delphi no M4"]
        M3["Python Validators - trace.py, ledger_check.py, klm_calc.py"]
    end

    subgraph F1["Fase 1 - Discovery As-Is"]
        A1["1. Cartographer - Mapa estrutural e hotspots via Atlas"]
        A2["2. Rule Excavator - Regras, SQL estatico e Smart UI em rule-ledger.yaml"]
        A3["3. Context Interviewer - Dores de UX, Shadow IT e screenshots"]
        A4["4. Flow Synthesizer - Event Storming leve, Read Models e Invariantes"]
    end

    subgraph F2["Fase 2 - Reimaginacao To-Be"]
        A5["5. Value Curator - 5 Vereditos e Intended Divergence Log"]
        A6["6. UX Consolidator - OOUX/ORCA: N telas para M workspaces"]
        A7["7. Interaction Designer - Postura Soberana, Teclado, KLM e Prototipo Clicavel"]
        A8["8. Target Architect - Paradigma, Bounded Contexts, Dados e Thin Slices"]
    end

    subgraph F3["Fase 3 - Verificacao Adversarial e Paridade"]
        J1["Juiz 1: Chesterton Sentinel - Read-only, veto sobre perda de regras e estados ilegais"]
        J2["Juiz 2: UX Ergonomics Judge - Read-only, KLM, densidade e conflitos de teclado"]
        A9["9. Parity Architect - Characterization Tests, Property-Based e Gherkin"]
    end

    subgraph F4["Fase 4 - Empacotamento e Handoff"]
        A10["10. Slice Packager - Gera pacotes universais de Thin Slices para qualquer harness"]
    end

    L0 --> F1
    F1 --> G1{"Gate 1 HITL - Validar Regras, Lacunas e Shadow IT"}
    G1 --> F2
    F2 --> F3
    F3 --> G2{"Gate 2 HITL - Aprovar Prototipo UX + Auditoria Chesterton + Arquitetura"}
    G2 --> F4
    F4 --> G3{"Gate 3 HITL - Aprovar Outcome Parity por Fatia Entregue"}
```

---

## 4. Catálogo Completo de Componentes

### 4.1 Orquestrador
- **`reforge-orchestrator`**: coordena a máquina de estados física baseada nos artefatos presentes em `.reforge/state.json` e hashes gravados pelo `trace.py`. Controla os **3 Gates HITL** obrigatórios, impede transições quando `ledger_check.py` falha e sugere pausas limpas entre módulos pesados para evitar saturação de contexto.

### 4.2 Fase 1 — *Discovery As-Is* (4 Agentes)
| Agente | Responsabilidade | Ferramentas / Fontes | Artefatos Gerados |
| --- | --- | --- | --- |
| **`cartographer`** | Constrói o mapa de módulos, camadas, entry points e *blast radius* sem ler arquivos inteiros em massa. | `atlas_brief`, `atlas_graph`, `atlas_status` | `.reforge/discovery/surface.json`, `modules.md` |
| **`rule-excavator`** | Extrai regras de negócio, validações de *Smart UI*, cálculos e restrições de DDL/SQL estático módulo a módulo. | `atlas_search`, `atlas_context`, `atlas_expand` | `.reforge/discovery/rule-ledger.yaml`, `state-machines.md` |
| **`context-interviewer`** | Conduz entrevista curta com o usuário, registra planilhas/workarounds (*Shadow IT*) e cataloga screenshots do legado. | Perguntas estruturadas + imagens/planilhas locais | `.reforge/discovery/user-context.md`, `shadow-it.yaml`, `legacy-screens.yaml` |
| **`flow-synthesizer`** | Traduz regras e entrevistas em **Event Storming leve** (*Comandos, Eventos, Políticas, Read Models*) e catálogo de invariantes. | `rule-ledger.yaml`, `user-context.md` | `.reforge/discovery/decision-flows.md`, `invariants.yaml` |

### 4.3 Fase 2 — *Re-imagination To-Be* (4 Agentes)
| Agente | Responsabilidade | Regra Crítica | Artefatos Gerados |
| --- | --- | --- | --- |
| **`value-curator`** | Classifica cada regra e item de Shadow IT em um dos 5 vereditos: `PRESERVE`, `EVOLVE`, `AUTOMATE`, `ABSORB_SHADOW`, `RETIRE`. | Itens 🟡/🔴 vão para decisão humana; mudanças propositais entram em `intended-divergence-log.md`. | `.reforge/reimagine/rule-decisions.yaml`, `intended-divergence-log.md` |
| **`ux-consolidator`** | Aplica **OOUX (ORCA)** sobre os *Read Models* para fundir **`N` telas legadas em `M` workspaces** orientados a objeto/decisão. | **Rastreabilidade fechada:** toda regra `PRESERVE`/`EVOLVE` com impacto visual tem superfície destino explícita. | `.reforge/reimagine/ux-consolidation-map.yaml`, `information-architecture.md` |
| **`interaction-designer`** | Projeta ergonomia sob **Postura Soberana** (alta densidade, *Master-Detail*, *Inline Grids*, *Drawers*), define atalhos *keyboard-first* sem conflito de browser, estima KLM e gera **protótipo clicável**. | Nenhum código de produção inicia antes da validação do protótipo no Gate 2. | `.reforge/reimagine/workspaces/<slug>.md`, `klm-budget.yaml`, `.reforge/prototype/index.html` |
| **`target-architect`** | Escolhe paradigma alvo, *Bounded Contexts*, arquitetura alvo, modelo de dados e fatias verticais (**Thin Slices**). | Proibida decomposição 1:1 sem justificativa; contratos servem aos *Read Models* da nova UX. | `.reforge/reimagine/target-architecture.md`, `target-data-model.md`, `thin-slices.yaml` |

### 4.4 Fase 3 — *Verification & Outcome Parity* (2 Juízes Independentes + 1 Agente)
| Componente | Papel | Poder de Decisão | Artefatos Gerados |
| --- | --- | --- | --- |
| **`chesterton-sentinel`** *(Juiz 1 — read-only)* | Auditoria adversarial: procura regras `PRESERVE` perdidas na fusão de telas, estados ilegais antes impedidos pela sequência modal antiga e quebras de contrato *downstream*. | Veredito binário **`PASS` / `BLOCK`**. | `.reforge/verification/chesterton-judgement.md` |
| **`ux-ergonomics-judge`** *(Juiz 2 — read-only)* | Audita densidade informacional, conflitos de teclado no browser (`F2`, `F5`, `Ctrl+F`), completude de navegação por teclado e ganho KLM real. | Veredito **`PASS` / `WARN` / `BLOCK`**. | `.reforge/verification/ux-judgement.md` |
| **`parity-architect`** | Projeta o oráculo de **Outcome Parity**: *Characterization Tests* de domínio, *Property-Based Tests* de invariantes e cenários Gherkin. | Exclui itens registrados em `intended-divergence-log.md`. | `.reforge/verification/parity-matrix.yaml`, `parity-tests/*.feature` |

### 4.5 Fase 4 — *Slice Packaging & Handoff* (1 Agente)
| Agente | Responsabilidade | Artefatos Gerados |
| --- | --- | --- |
| **`slice-packager`** | Empacota cada *Thin Slice* em dossiê autossuficiente e agnóstico de harness de implementação (`HANDOFF.md`, `manifest.yaml`, contratos, specs e testes de paridade). | `.reforge/handoff/slices/<NNN>-<slug>/*` |

### 4.6 Scripts Determinísticos Python (`scripts/`)
1. **`trace.py`**: gerencia `.reforge/state.json`, grava eventos estruturados em `.reforge/trace.jsonl` com timestamps reais do sistema e valida pré-condições físicas antes de avançar de fase.
2. **`ledger_check.py`**: valida todos os YAML/JSON contra `schemas/*.schema.json`, prova matematicamente o fechamento 100% das 5 invariantes e audita autoridade epistêmica (`observed`/`derived`/`inferred`), `unknown_lifecycle` e fecho transitivo de `depends_on`.
3. **`klm_calc.py`**: calcula o orçamento KLM-GOMS ($K, P, H, M$) comparando o fluxo legado vs. workspace consolidado a partir de `klm-budget.yaml`.
4. **`adapter_runner.py`**: detecta a stack do projeto e executa o `SourceAdapter` adequado em modo estritamente *read-only* sobre o legado.
5. **`evidence.py`**: autentica evidências locais e externas em `discovery/evidence-bundle.yaml` por SHA-256 + `evidence_id`, e projeta visões paginadas sob orçamento de entrega (*Delivery Budget* de 32 KiB) via `codesteer-reforge inspect`.

---

## 5. Integração Opcional com CodeSteer Atlas MCP (Sugerido)

> **Importante:** o **CodeSteer Atlas não é mandatório** — ele é **sugerido/opcional** para acelerar a análise e reduzir consumo de tokens em bases médias e grandes. O Reforge opera integralmente em modo autônomo usando `SourceAdapter`, `codesteer-reforge inspect` (paginação por orçamento de 32 KiB) e leitura cirúrgica local.

| Ferramenta Atlas (Opcional/Sugerida) | Fase de Uso | Objetivo no Reforge |
| --- | --- | --- |
| `atlas_status` | `init` | Verifica se `.code-index/` existe e está atualizado antes da análise |
| `atlas_brief` | `cartographer` | Mapeia linguagens, camadas e pontos de entrada em uma chamada |
| `atlas_graph` | `cartographer`, `target-architect` | Descobre dependências, caminhos entre módulos e raio de impacto |
| `atlas_search` | `rule-excavator` | Localiza regras específicas, triggers, validações e queries SQL |
| `atlas_context` | `rule-excavator`, `parity-architect` | Monta pacotes compactos de símbolos relacionados (sem ler arquivos inteiros) |
| `atlas_expand` | `rule-excavator` | Abre o corpo exato de funções/métodos críticos com número de linha (selo 🟢) |

> **Operação autônoma sem Atlas:** quando o servidor MCP do Atlas não está configurado, o `DefaultAtlasAdapter`, os scripts determinísticos e `codesteer-reforge inspect` mantêm exatamente os mesmos schemas, garantias e fechamento matemático — sem bloquear `doctor`, `init` ou qualquer fase do pipeline.

> **Evidência estática externa para GAPs binários:** quando o sistema legado contém artefatos binários/compilados sem código-fonte sinalizados em `unreadable-binaries-gaps.yaml`, o operador pode triá-los no Gate 1 ou importar relatórios estruturados de inspeção estática via `codesteer-reforge evidence import <arquivo.json>` para sustentar a resolução do `GAP` com evidência autenticada por SHA-256.

---

## 6. Escala de Confiança Obrigatória

Toda afirmação nos artefatos de descoberta e paridade carrega um selo explícito:
- **🟢 `CONFIRMED`**: observado diretamente no código, DDL ou screenshot com citação `caminho:linha`.
- **🟡 `INFERRED`**: deduzido por padrão estrutural ou combinação de sinais — exige revisão humana no Gate 1 ou 2.
- **🔴 `GAP`**: impossível provar apenas com as fontes locais (ex.: biblioteca externa compilada, regra tácita não esclarecida) — bloqueia avanço silencioso até validação humana.

---

## 7. Estrutura de Diretórios Planejada

### No repositório `codesteer-reforge`
```text
codesteer-reforge/
├── .memory-bank/constitution.md
├── AGENTS.md
├── README.md
├── pyproject.toml
├── docs/
├── schemas/
├── scripts/                  # trace.py, ledger_check.py, klm_calc.py, adapter_runner.py
├── adapters/                 # base.py, registry.py, default_atlas.py (+ vb6/ e delphi/ no M4)
├── .reforge/                 # Fonte canonica distribuida via symlinks para IDEs
│   ├── skills/
│   └── agents/
├── codesteer_reforge/        # CLI Typer (install, status, check, klm, export)
├── tests/
└── evals/
```

### No projeto legado alvo (gerado em tempo de execução — 100% isolado)
```text
projeto-legado-alvo/
└── .reforge/
    ├── state.json
    ├── trace.jsonl
    ├── discovery/
    │   ├── surface.json
    │   ├── modules.md
    │   ├── rule-ledger.yaml
    │   ├── user-context.md
    │   ├── shadow-it.yaml
    │   ├── legacy-screens.yaml
    │   ├── decision-flows.md
    │   └── invariants.yaml
    ├── reimagine/
    │   ├── rule-decisions.yaml
    │   ├── intended-divergence-log.md
    │   ├── ux-consolidation-map.yaml
    │   ├── information-architecture.md
    │   ├── klm-budget.yaml
    │   ├── target-architecture.md
    │   ├── target-data-model.md
    │   ├── thin-slices.yaml
    │   └── workspaces/*.md
    ├── prototype/
    │   └── index.html
    ├── verification/
    │   ├── chesterton-judgement.md
    │   ├── ux-judgement.md
    │   ├── parity-matrix.yaml
    │   └── parity-tests/*.feature
    └── handoff/
        └── slices/<NNN>-<slug>/
```
