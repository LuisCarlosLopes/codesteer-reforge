# CodeSteer Reforge (v2)

[![CI](https://github.com/LuisCarlosLopes/codesteer-reforge/actions/workflows/ci.yml/badge.svg)](https://github.com/LuisCarlosLopes/codesteer-reforge/actions/workflows/ci.yml)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![Gerenciado com uv](https://img.shields.io/badge/uv-managed-6e40c9)

> **Engenharia reversa determinística, reimaginação de domínio, banco de dados e UX moderna (*Modern Task-First UX*), e oráculo de paridade — compilando o Blueprint Completo da Aplicação + todas as Thin Slices ordenadas (`000-foundation` até `NNN`) em handoff *Zero-Pause* pronto para qualquer LLM, harness ou equipe.**

O **CodeSteer Reforge v2** é um framework híbrido (motores determinísticos em Python + topologia enxuta de **6 skills canônicas + 2 juízes 100% read-only**) projetado para modernizar sistemas legados **sem cair na armadilha da cópia 1:1 de telas**, sem perder uma única coluna de banco de dados e sem *AI/Spec Slop* visível na interface.

Ele analisa o repositório legado em modo estritamente **read-only**, extrai regras de negócio, *Shadow IT* e inventário estático completo de banco de dados (DDL SQL, migrations, ORMs, VB6 e Delphi), consolida telas fragmentadas em workspaces modernos multi-view sobre o ***UI Foundation Kit*** offline, prova matematicamente (8 invariantes) e adversarialmente (2 juízes *read-only*) que nada foi perdido e compila em Python — de uma só vez, após o Gate 2 — o **Blueprint Global + `schema.sql` + `000-foundation`..`NNN`** em formato 100% **agnóstico de modelo LLM e de harness de implementação**.

> **Sugestão (Opcional — Não Mandatório) — Use junto com o [CodeSteer Atlas](https://github.com/LuisCarlosLopes/codesteer-atlas):** o CodeSteer Reforge **funciona 100% de forma autônoma sem o CodeSteer Atlas** (via `SourceAdapter`s locais, `scripts/data_extractor.py`, `codesteer-reforge inspect` paginado sob orçamento de contexto de 32 KiB e leitura cirúrgica). Contudo, em bases médias e grandes (50k–1M+ LOC), **sugerimos indexar o legado previamente com o CodeSteer Atlas** (`atlas-index --workspace .`): o Atlas expõe AST, SQL, histórico Git e grafo de impacto via MCP, reduzindo consumo de tokens e acelerando citações `caminho:linha` (selo 🟢 `CONFIRMED`).

---

## Posicionamento e Fluxo de Ponta a Ponta

```mermaid
flowchart LR
    Atlas["CodeSteer Atlas MCP (Opcional / Sugerido) - Indice AST, SQL, Git e Impacto"]
    Reforge["CodeSteer Reforge v2 - 6 Skills + 2 Juizes Read-Only + Motores Python"]
    Bundle["Full-Application Handoff Zero-Pause - HANDOFF.md, app-manifest.yaml, blueprint/ + schema.sql, slices/000-foundation..NNN"]
    Harness["Qualquer Harness de Implementacao, IDE Agentica, Modelo LLM ou Equipe Humana"]

    Atlas -. "Opcional: atlas_brief, atlas_search, atlas_context, atlas_graph" .-> Reforge
    Reforge -- "Compilacao deterministica apos Gate 2 (sem pausas por fatia)" --> Bundle
    Bundle --> Harness
```

### Modo Autônomo vs. Com CodeSteer Atlas (Opcional/Sugerido)

| Capacidade | Modo Autônomo (Sem Atlas) — Funciona 100% | Com **CodeSteer Atlas** (`atlas-index`) — Sugerido em bases maiores |
| --- | --- | --- |
| **Descoberta de módulos, UI e banco** | `SourceAdapter`s locais (`default_atlas`, `vb6`, `delphi`) + `data_extractor.py` + `inspect` (32 KiB) | `atlas_brief` + `atlas_graph` mapeiam camadas e *blast radius* em segundos |
| **Extração de regras, fórmulas e SQL** | Extrator estático de DDL/migrations/ORM/SQL embutido + leitura cirúrgica (`--module`) | `atlas_search` + `atlas_context` + `atlas_expand` puxam subgrafos cirúrgicos |
| **Rastreabilidade `caminho:linha`** | Validação determinística + evidências SHA-256 em `discovery/evidence-bundle.yaml` | Símbolos exatos e linhas recuperados em uma única consulta MCP |
| **Porte recomendado** | Projetos pequenos e módulos fatiados via `--module` | Altamente sugerido para monolitos (50k–1M+ LOC) com menor custo de tokens |

---

## Para Quem É e Que Problemas Resolve

| Problema clássico em modernizações | Como o CodeSteer Reforge v2 resolve |
| --- | --- |
| **Cópia 1:1 de telas lentas** ou interfaces genéricas cheias de *Spec/AI Slop* | **Modern Task-First UX**: *Event Storming* + OOUX (`N → M`), ***UI Foundation Kit*** multi-view offline (`scaffold-prototype` + `preview`), **zero *Spec Slop* visível** (`prototype-check --strict` bloqueia `BR-*`/`SH-*`/`KLM:`/`snake_case`) e rastreabilidade invisível via `data-reforge-*` + widget recolhido `Reforge Preview Tools` |
| **Atalhos artificiais que sequestram o navegador** (`Ctrl+F`, `F5`, `j/k`) | **Atalhos customizados 100% *opt-in***: só entram quando solicitados pelo usuário no Briefing de UX; sem pedido explícito, acessibilidade web nativa (`Tab`, `:focus-visible`, WCAG AA) sem sequestrar atalhos do browser |
| **Perda silenciosa de tabelas, colunas, precisão decimal ou FKs** | **Fidelidade 100% de Banco de Dados**: `SourceAdapter`s + `scripts/data_extractor.py` → `discovery/data-catalog.yaml` → `reimagine/target-data-model.yaml` (linhagem coluna-a-coluna fechada + integridade de FKs/índices validada em `ledger_check.py`) → `blueprint/database/schema.sql` |
| **Regras críticas perdidas na consolidação de telas** | **5 Vereditos de Curadoria**, fechamento matemático das **8 Invariantes** em `ledger_check.py` e auditoria independente por **2 juízes 100% read-only** (`chesterton-sentinel` e `ux-quality-judge`) |
| **Pausas artificiais e perda de contexto entre fatias na implementação** | **2 Gates HITL + Handoff *Zero-Pause***: aprovado o Gate 2, `codesteer-reforge export` compila em Python todo o **Blueprint Global + `schema.sql` + `000-foundation` + `001..NNN`** de uma só vez, sem `Gate 3` bloqueante (`--slice` opcional) |
| **Dependência de banco de produção ou risco de alterar o legado** | Opera **100% localmente** (código + DDL/ORM estáticos, screenshots opcionais, entrevista + *Shadow IT*) em modo estritamente *read-only* sobre o legado; toda escrita fica em `.reforge/` (e no `--target` ao exportar) |
| **Sistemas desktop clássicos (VB6 / Delphi)** | Camada plugável `adapters/` com `DefaultAtlasAdapter`, **`VB6Adapter`** (`CP1252`, `.vbp/.frm/.bas/.cls/.dsr/.sql`, `DataField`/`MaxLength`, alertas `GAP` para `.frx/.ocx/.rpt`) e **`DelphiAdapter`** (parser `.dfm` binário `TPF0` → texto, `TField`, `extract_sql_fragments`, todas as `.pas`) |

---

## Como Funciona: Topologia 6 Skills + 2 Juízes, 2 Gates HITL e Export *Zero-Pause*

```mermaid
flowchart TB
    subgraph L0["Camada 0 - Substrato Deterministico Local (Read-Only no Legado)"]
        direction LR
        L0_Atlas["CodeSteer Atlas MCP (Opcional) - AST, SQL, Git e Impacto"]:::infra
        L0_Adapters["Source Adapters + data_extractor.py - DefaultAtlas, VB6, Delphi, DDL/ORM"]:::infra
        L0_Py["Motores Python - trace, ledger_check (8 inv.), klm_calc, ui_kit, prototype_check"]:::validator
        L0_Atlas ~~~ L0_Adapters ~~~ L0_Py
    end

    subgraph F1["Fase 1 - Discovery As-Is"]
        direction LR
        S1["1. legacy-excavator - Mapa estrutural, rule-ledger.yaml e data-catalog.yaml"]:::agent
        S2["2. context-interviewer - Entrevista (ate 8 perguntas), Shadow IT (SH-NNN), Briefing UX e Stack Alvo"]:::agent
        S1 --> S2
    end

    V1[["Validador Python - check --phase discovery"]]:::validator
    G1{{"Gate 1 HITL - Validar regras, lacunas GAP/INFERRED, data-catalog e Shadow IT"}}:::gate

    subgraph F2["Fase 2 - Reimaginacao To-Be"]
        direction LR
        S3["3. system-architect - 5 Vereditos, target-data-model.yaml, contratos e thin-slices.yaml (000..NNN)"]:::agent
        S4["4. ux-reimaginer - Event Storming, OOUX, DESIGN.md, scaffold-prototype e prototype-check"]:::agent
        S3 --> S4
    end

    V2[["Validadores Python - klm + prototype-check --strict + check --phase reimagine"]]:::validator

    subgraph F3["Fase 3 - Verificacao Adversarial e Paridade"]
        direction LR
        J1["Juiz 1 Read-Only - chesterton-sentinel (PASS / BLOCK)"]:::judge
        J2["Juiz 2 Read-Only - ux-quality-judge (PASS / WARN / BLOCK)"]:::judge
        S5["5. parity-architect - parity-matrix.yaml, *.feature e characterization-cases.yaml"]:::agent
        J1 --> S5
        J2 --> S5
    end

    V3[["Validador Python - record-judgement + check --phase all (8 Invariantes)"]]:::validator
    G2{{"Gate 2 HITL - Navegar no prototipo (preview), aprovar Juizes, Dados e Arquitetura"}}:::gate

    subgraph F4["Fase 4 - Compilacao Deterministica e Handoff Zero-Pause"]
        direction LR
        EXP[["codesteer-reforge export - Compila Blueprint + schema.sql + 000-foundation..NNN"]]:::validator
        EXT(["Qualquer Harness, IDE Agentica, Modelo LLM ou Equipe Humana"]):::external
        EXP --> EXT
    end

    DONE(["Sessao Concluida - state: completed (Gate 3 pos-handoff opcional)"]):::done

    L0 --> F1
    F1 --> V1 --> G1
    G1 -. "Ajustes ou lacunas" .-> F1
    G1 -- "Aprovado" --> F2
    F2 --> V2 --> F3
    F3 -. "Veto BLOCK" .-> F2
    F3 --> V3 --> G2
    G2 -. "Ajustes UX, dados ou arquitetura" .-> F2
    G2 -- "Aprovado" --> F4 --> DONE

    classDef infra fill:#1e293b,stroke:#64748b,color:#f8fafc
    classDef agent fill:#eff6ff,stroke:#2563eb,color:#1e3a8a
    classDef judge fill:#fef2f2,stroke:#dc2626,color:#7f1d1d
    classDef validator fill:#f0fdf4,stroke:#16a34a,color:#14532d
    classDef gate fill:#fffbeb,stroke:#d97706,color:#78350f,stroke-width:2px
    classDef external fill:#f5f3ff,stroke:#7c3aed,color:#4c1d95
    classDef done fill:#dcfce7,stroke:#15803d,color:#14532d,stroke-width:2px

    style L0 fill:none,stroke:#64748b,stroke-width:1.5px,stroke-dasharray: 5 5
    style F1 fill:none,stroke:#2563eb,stroke-width:1.5px
    style F2 fill:none,stroke:#2563eb,stroke-width:1.5px
    style F3 fill:none,stroke:#dc2626,stroke-width:1.5px
    style F4 fill:none,stroke:#7c3aed,stroke-width:1.5px
```

> **Topologia canônica v2 (6 skills + 2 juízes):**
> - **6 skills (`.reforge/skills/`):** `reforge-orchestrator` (coordenação, bootstrap e gates), `legacy-excavator`, `context-interviewer`, `system-architect`, `ux-reimaginer` e `parity-architect`.
> - **2 juízes 100% read-only (`.reforge/agents/`):** `chesterton-sentinel` e `ux-quality-judge` — nunca gravam em disco; retornam o parecer estruturado ao orquestrador, que o persiste via `codesteer-reforge record-judgement`.

### As 8 Invariantes Determinísticas (`scripts/ledger_check.py`)

1. **Cobertura de Decisão (`rule-ledger` ↔ `rule-decisions`):** 100% das regras `BR-*`/`SH-*` possuem veredito válido (`PRESERVE`, `EVOLVE`, `AUTOMATE`, `ABSORB_SHADOW` ou `RETIRE`) sem órfãs nem duplicatas.
2. **Zero `GAP` ou `unknown_lifecycle` Ativo:** nenhuma regra ativa permanece em `confidence: GAP` nem com `unknown_lifecycle.status` em `open`/`reopened`; valida também autoridade epistêmica (`observed`/`derived`/`inferred`), digests SHA-256 em `evidence-bundle.yaml` e fecho transitivo `depends_on`.
3. **Alocação de UX Consolidada:** toda regra `PRESERVE`, `EVOLVE` ou `ABSORB_SHADOW` com `ui_impact: true` está alocada em pelo menos um workspace/superfície em `ux-consolidation-map.yaml`.
4. **Cobertura de Paridade + Existência Física de `.feature`:** toda regra ativa aponta para cenários válidos em `parity-matrix.yaml` e os arquivos `.feature` e nomes de `Scenario:` declarados existem fisicamente em `verification/parity-tests/`.
5. **Registro de Divergências Intencionais (`DIV-NNN`):** todo veredito `EVOLVE`, `AUTOMATE` ou `ABSORB_SHADOW` referencia um `DIV-NNN` existente em `reimagine/intended-divergence-log.md`.
6. **Linhagem 100% de Banco de Dados (`As-Is → To-Be`):** 100% das tabelas e colunas de `discovery/data-catalog.yaml` têm mapeamento explícito em `reimagine/target-data-model.yaml` (preservada, transformada ou aposentada com `DIV-NNN`), alertando qualquer perda silenciosa de precisão/escala (`DATA_PRECISION_LOSS`).
7. **Integridade Referencial do Banco Alvo:** todas as chaves estrangeiras (`foreign_keys`), `primary_key`, `unique_constraints`, índices e views em `target-data-model.yaml` apontam para tabelas e colunas reais sem referências órfãs.
8. **Cobertura 100% nas *Thin Slices* (`000-foundation`..`NNN`):** `reimagine/thin-slices.yaml` possui a fatia fundacional `000-foundation`, DAG acíclico de dependências e cobertura de 100% das regras ativas (UI e backend), tabelas alvo, workspaces e máquinas de estado sem estados órfãos.

---

## Instalação (Linux, Windows e macOS)

### Pré-requisitos

- **Python 3.11+**
- **[`uv`](https://docs.astral.sh/uv/)** instalado:
  - **Linux / macOS:** `curl -LsSf https://astral.sh/uv/install.sh | sh`
  - **Windows (PowerShell):** `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`
- *(Opcional — sugerido em bases médias/grandes)* **[CodeSteer Atlas](https://github.com/LuisCarlosLopes/codesteer-atlas)** (`atlas-index` + servidor MCP do Atlas) — **não é mandatório**.
- *(Opcional)* **[`pbakaus/impeccable`](https://github.com/pbakaus/impeccable)** — acoplável em modo *read-only* via `prototype-check --with-impeccable`.

### Opção 1 — Instalar a CLI globalmente (recomendado)

```bash
# Direto do GitHub
uv tool install git+https://github.com/LuisCarlosLopes/codesteer-reforge.git

# Ou a partir de um clone local
git clone https://github.com/LuisCarlosLopes/codesteer-reforge.git
cd codesteer-reforge
uv tool install .
```

Verifique a instalação:

```bash
codesteer-reforge --version
codesteer-reforge --help
```

### Opção 2 — Instalar em modo de desenvolvimento

```bash
git clone https://github.com/LuisCarlosLopes/codesteer-reforge.git
cd codesteer-reforge
uv sync
uv run codesteer-reforge --help
```

### Atualizar a CLI (e Verificação Automática)

A CLI verifica atualizações automaticamente (cache TTL de 24h, timeout curto de 2s e aviso discreto em `stderr`, sempre desativado em `--json`, ambientes `CI`, `CODESTEER_REFORGE_NO_UPDATE_CHECK=1` ou `--no-update-check`):

```bash
codesteer-reforge update --check
codesteer-reforge update --dry-run
codesteer-reforge update
```

### Instalar as 6 Skills e 2 Juízes Read-Only na sua IDE / Harness

O diretório canônico [`.reforge/`](.reforge/) mantém as **6 skills** (`.reforge/skills/`) e os **2 juízes 100% read-only** (`.reforge/agents/`). O instalador distribui cada ativo no **formato nativo de cada IDE**, usando symlinks com fallback automático para cópia gerenciada rastreada por SHA-256 no Windows:

```bash
# Modo interativo: escolhe em qual(is) IDE(s) instalar
codesteer-reforge install
codesteer-reforge install --scope global

# Simular sem alterar nada (dry-run)
codesteer-reforge install --ide all --dry-run

# Instalar globalmente em todas as IDEs/harnesses suportados
codesteer-reforge install --ide all --scope global

# Instalar em alvos específicos no projeto atual
codesteer-reforge install --ide cursor,claude,codex,copilot,kiro,antigravity --scope project --target /caminho/do/projeto

# Remover apenas ativos gerenciados pelo Reforge (preserva arquivos reais do usuário)
codesteer-reforge install --ide all --scope global --uninstall
```

| IDE / Harness (`--ide`) | Destino no escopo `project` | Destino no escopo `global` | Formato nativo dos 2 juízes read-only |
| --- | --- | --- | --- |
| `cursor` | `.cursor/skills/` e `.cursor/agents/` | `~/.cursor/skills/` e `~/.cursor/agents/` | Symlink/cópia `*.md` com `readonly: true` canônico |
| `claude` | `.claude/skills/` e `.claude/agents/` | `~/.claude/skills/` e `~/.claude/agents/` | `*.md` gerado com `disallowedTools: Write, Edit, MultiEdit` |
| `copilot` | `.github/skills/` e `.github/agents/` | `~/.copilot/skills/` e `~/.copilot/agents/` | `*.agent.md` gerado no formato nativo do GitHub Copilot |
| `codex` | `.agents/skills/` e `.codex/agents/` | `~/.agents/skills/` e `~/.codex/agents/` | `*.toml` gerado com `sandbox_mode = "read-only"` |
| `kiro` | `.kiro/skills/` e `.kiro/agents/` | `~/.kiro/skills/` e `~/.kiro/agents/` | `*.json` gerado com `tools: ["read"]` |
| `antigravity` | `.agent/skills/` e `.agent/agents/` | `~/.gemini/antigravity/skills/` e `~/.gemini/antigravity/agents/` | `*.md` em `agents/` **+** skills invocáveis em contexto limpo em `skills/<juiz>/SKILL.md` |

> **Plugins de Marketplace:** o repositório também inclui manifestos nativos em `.claude-plugin/`, `.codex-plugin/` e `.cursor-plugin/` apontando diretamente para `.reforge/`.

---

## Regras de Como Utilizar

1. **Audite a prontidão com `codesteer-reforge doctor`:** o CodeSteer Atlas e o Impeccable são opcionais/sugeridos e nunca bloqueiam a execução.
2. **Nunca altere o repositório legado analisado:** toda escrita ocorre exclusivamente dentro de `.reforge/` (ou `.reforge/modules/<slug>/`) e no `--target` autorizado no `export`.
3. **Escolha o modo adequado ao porte do projeto:**
   - **Pequeno (até ~50k LOC / 5–20 telas):** modo padrão em `.reforge/`.
   - **Médio ou grande (50k–1M+ LOC / 20–500+ telas):** use **`--module <slug>`** (`.reforge/modules/<slug>/`) para fatiar por *Bounded Context* (padrão *Strangler Fig*).
4. **Respeite os 2 Gates HITL obrigatórios:**
   - **Gate 1:** valide regras extraídas, catálogo de banco (`data-catalog.yaml`), resolva todos os `GAP`/`INFERRED` e `unknown_lifecycle` abertos e confirme *Shadow IT* + Briefing de UX.
   - **Gate 2:** abra e navegue no protótipo multi-view via `codesteer-reforge preview`, valide `prototype-check --strict`, `klm`, as 8 invariantes (`check --phase all`) e o parecer `PASS` dos 2 juízes.
5. **Confie nos motores determinísticos:** use `extract-data`, `scaffold-prototype`, `prototype-check --strict`, `klm`, `record-judgement` e `check` antes de avançar fases.
6. **Exporte toda a aplicação sem pausas após o Gate 2:** `codesteer-reforge export --repo . --target /novo-app` compila o Blueprint Global + `schema.sql` + `000-foundation`..`NNN` de uma só vez e conclui a sessão (`state: completed`). O parâmetro `--slice` fica opcional para recortes pontuais, e o `gate_3` permanece apenas como registro opcional pós-handoff.

---

## Guia Rápido de Uso

### A. Experimentar agora mesmo com o exemplo de referência incluído

O repositório inclui um dossiê v2 completo em [`examples/order-release-reforge/`](examples/order-release-reforge/) consolidando **6 telas legadas + 1 planilha Excel (*Shadow IT*)** em um aplicativo multi-view moderno sobre o *UI Foundation Kit*, com catálogo de dados completo, modelo alvo, fatias `000-foundation..NNN` e zero *Spec Slop*:

```bash
# 1. Validar ambiente, schemas, ativos canônicos e instalações multi-IDE
codesteer-reforge doctor

# 2. Validar os 9 JSON Schemas Draft 2020-12 e as 8 Invariantes determinísticas
codesteer-reforge check examples/order-release-reforge

# 3. Validar ausência total de Spec/AI Slop, contraste WCAG AA e multi-view
codesteer-reforge prototype-check examples/order-release-reforge --strict

# 4. Inspecionar resumo e regras paginadas sob orçamento de entrega (32 KiB)
codesteer-reforge inspect examples/order-release-reforge --view summary
codesteer-reforge inspect examples/order-release-reforge --view rules --limit 10 --json

# 5. Calcular o ganho ergonômico KLM-GOMS
codesteer-reforge klm examples/order-release-reforge --fail-on-regression --min-reduction 30

# 6. Rodar a suíte determinística de calibração adversarial (evals/cases/*)
codesteer-reforge eval

# 7. Servir o protótipo multi-view localmente em 127.0.0.1 (Python puro, offline)
codesteer-reforge preview --repo examples/order-release-reforge --port 8765
```

### B. Projeto Pequeno — Fluxo Completo v2 (2 Gates + Export *Zero-Pause*)

```bash
# 1. (Opcional / sugerido) Indexar o codebase com CodeSteer Atlas
atlas-index --workspace /caminho/do/legado

# 2. Inicializar em modo read-only (detecta default_atlas, vb6 ou delphi) e extrair banco As-Is
codesteer-reforge init --repo /caminho/do/legado --write-inventory
codesteer-reforge extract-data --repo /caminho/do/legado --write

# 3. Acompanhar estado físico da sessão e resumo paginado
codesteer-reforge status --repo /caminho/do/legado
codesteer-reforge inspect /caminho/do/legado --view summary
```

Acione a skill **`reforge-orchestrator`** na sua IDE para conduzir as fases com validação determinística:

```bash
# Fase 1 (legacy-excavator + context-interviewer) -> Gate 1
codesteer-reforge check /caminho/do/legado --phase discovery
codesteer-reforge gate gate_1 --repo /caminho/do/legado --approved-by "seu-nome" --notes "Regras, banco e Shadow IT validados"
codesteer-reforge advance reimagine --repo /caminho/do/legado

# Fase 2 (system-architect + ux-reimaginer) -> UI Foundation Kit + Preview
codesteer-reforge scaffold-prototype --repo /caminho/do/legado
codesteer-reforge prototype-check /caminho/do/legado --strict
codesteer-reforge klm /caminho/do/legado --fail-on-regression --min-reduction 30
codesteer-reforge advance verification --repo /caminho/do/legado

# Fase 3 (juízes 100% read-only + parity-architect) -> Gate 2
codesteer-reforge record-judgement --judge chesterton-sentinel --repo /caminho/do/legado --file /tmp/chesterton.md
codesteer-reforge record-judgement --judge ux-quality-judge --repo /caminho/do/legado --file /tmp/ux.md
codesteer-reforge check /caminho/do/legado --phase all
codesteer-reforge preview --repo /caminho/do/legado --port 8765
codesteer-reforge gate gate_2 --repo /caminho/do/legado --approved-by "seu-nome" --notes "Protótipo, banco, juízes e paridade aprovados"
codesteer-reforge advance handoff --repo /caminho/do/legado

# Fase 4 -> Export Zero-Pause da aplicação completa (Blueprint + schema.sql + 000-foundation..NNN)
codesteer-reforge export \
  --repo /caminho/do/legado \
  --target /caminho/do/novo-sistema

# Opcional: customizar pasta (--output-dir), usar layout .memory-bank/ (--format memory-bank) ou exportar 1 fatia (--slice)
codesteer-reforge export \
  --repo /caminho/do/legado \
  --target /caminho/do/novo-sistema \
  --format memory-bank
```

### C. Projetos Grandes e Monolitos — Modo Multi-Módulo (`--module <slug>`)

Em bases grandes (50k–1M+ LOC), use **`--module <slug>`** em todos os comandos de sessão. Cada módulo opera isolado em **`.reforge/modules/<slug>/`**:

```bash
codesteer-reforge init --repo /caminho/do/monolito --module faturamento --write-inventory
codesteer-reforge extract-data --repo /caminho/do/monolito --module faturamento --write
codesteer-reforge status --repo /caminho/do/monolito  # Painel consolidado de todos os módulos

codesteer-reforge check /caminho/do/monolito --module faturamento --phase all
codesteer-reforge prototype-check /caminho/do/monolito --module faturamento --strict
codesteer-reforge export \
  --repo /caminho/do/monolito \
  --module faturamento \
  --target /caminho/do/novo-sistema
```

> **Regras para `--module`:** apenas letras minúsculas, números, `-` ou `_` (1 a 64 caracteres, começando por letra/número). Nomes reservados (`discovery`, `reimagine`, `prototype`, `verification`, `handoff`, `staging`, `modules`, `skills`, `agents`) são bloqueados automaticamente.

---

## Referência Rápida da CLI (`codesteer-reforge`)

Todos os comandos de validação/inspeção suportam `--json`, e os comandos de sessão aceitam `--module <slug>` (`-m`).

| Comando | Suporta `--module` | O que faz |
| --- | :---: | --- |
| `codesteer-reforge doctor` | Sim | Diagnostica Python, 9 schemas, 6 skills + 2 juízes, instalações multi-IDE, evidências e ferramentas opcionais (Atlas/Impeccable nunca bloqueiam) |
| `codesteer-reforge init` | Sim | Inicializa `.reforge/` (ou `.reforge/modules/<slug>/`) em modo read-only, seleciona `SourceAdapter` e gera inventário inicial |
| `codesteer-reforge adapt` | Sim | Executa detecção de stack, staging isolado (`CP1252` / DFM `TPF0`), inventário de UI e alertas `GAP` de binários |
| `codesteer-reforge extract-data` | Sim | Extrai deterministicamente DDL SQL, migrations, ORMs e SQL embutido (incl. VB6/Delphi) para `discovery/data-catalog.yaml` (`--write`) |
| `codesteer-reforge status` | Sim | Exibe estado físico da sessão; sem `--module` em projetos multi-módulo, exibe o painel consolidado de todos os módulos |
| `codesteer-reforge inspect` | Sim | Projeta visões compactas paginadas (`summary`, `rules`, `unknowns`, `screens`, `parity`, `evidence`) sob orçamento de 32 KiB |
| `codesteer-reforge evidence import` | Sim | Autentica por SHA-256 e importa evidência local ou JSON externo em `discovery/evidence-bundle.yaml` |
| `codesteer-reforge evidence verify` | Sim | Audita schema e integridade criptográfica (`evidence_id` / SHA-256) de `discovery/evidence-bundle.yaml` |
| `codesteer-reforge scaffold-prototype` | Sim | Materializa o protótipo multi-view offline em `.reforge/prototype/` sobre o ***UI Foundation Kit*** (`tokens.css`, `components.css`, `app_shell.js`) |
| `codesteer-reforge preview` | Sim | Serve `.reforge/prototype/` localmente em `127.0.0.1` (Python puro, offline) para revisão humana no Gate 2 |
| `codesteer-reforge prototype-check` | Sim | Audita autocontenção (0 CDN), anti-Spec-Slop (`PROTO_VISIBLE_SPEC_SLOP`), atalhos *opt-in*, contraste WCAG AA, landmarks e Impeccable opcional (`--strict`, `--with-impeccable`) |
| `codesteer-reforge klm` | Sim | Calcula o orçamento KLM-GOMS legado vs. alvo (`--fail-on-regression`, `--min-reduction`, `--markdown`) |
| `codesteer-reforge record-judgement` | Sim | Persiste em `.reforge/verification/` o parecer retornado por `chesterton-sentinel` ou `ux-quality-judge` (juízes 100% read-only) com auditoria em `trace.jsonl` |
| `codesteer-reforge check` | Sim | Valida os 9 JSON Schemas Draft 2020-12 e as **8 Invariantes** (regras, unknowns, UX, paridade + `.feature`, divergências, linhagem de dados, integridade FK/índice e cobertura de fatias) |
| `codesteer-reforge gate` | Sim | Registra aprovação/rejeição humana nos Gates 1 e 2 (e registro pós-handoff opcional `gate_3`) validando pré-condições em `state.json` |
| `codesteer-reforge advance` | Sim | Avança a máquina de estados física (`init → discovery → reimagine → verification → handoff → completed`) bloqueando transições inválidas |
| `codesteer-reforge export` | Sim | Compila em Python o **Full-Application Blueprint + `schema.sql` + `000-foundation..NNN`** (*Zero-Pause*, `--format generic\|memory-bank`, `--output-dir`, `--slice` opcional) |
| `codesteer-reforge install` | — | Distribui as 6 skills e 2 juízes de `.reforge/` nos formatos nativos das 6 IDEs/harnesses suportados (symlinks/cópia gerenciada) |
| `codesteer-reforge eval` | — | Executa a suíte determinística de calibração (`evals/cases/*`) verificando bloqueio de 100% dos defeitos plantados |
| `codesteer-reforge update` | — | Verifica e atualiza a CLI (`uv tool`, clone `git` ou `pip`) |

---

## Estrutura do Repositório

```text
codesteer-reforge/
├── .claude-plugin/                  # Manifesto nativo de plugin/marketplace para Claude Code
├── .codex-plugin/                   # Manifesto nativo de plugin para Codex
├── .cursor-plugin/                  # Manifesto nativo de plugin para Cursor Marketplace
├── .github/workflows/ci.yml         # CI automatizado (Linux e Windows — Python 3.11/3.12)
├── .memory-bank/constitution.md     # Princípios arquiteturais invioláveis v2 (P1–P8)
├── .reforge/                        # Fonte canônica v2 distribuída para as 6 IDEs/harnesses
│   ├── skills/                      # 6 skills canônicas (orchestrator, excavator, interviewer, architect, ux, parity)
│   └── agents/                      # 2 juízes 100% read-only (chesterton-sentinel.md, ux-quality-judge.md)
├── adapters/                        # SourceAdapter plugável (base, registry, default_atlas, vb6/, delphi/)
├── codesteer_reforge/               # CLI Typer, doctor, installer multi-IDE, slice_exporter Zero-Pause e eval runner
│   └── ui_kit/                      # UI Foundation Kit offline (tokens.css, components.css, app_shell.js, icons.py, scaffolder.py, preview_server.py)
├── scripts/                         # Motores determinísticos (trace.py, ledger_check.py, data_extractor.py, prototype_check.py, klm_calc.py, adapter_runner.py, evidence.py, impeccable_bridge.py)
├── schemas/                         # 9 JSON Schemas Draft 2020-12 (incl. data-catalog, target-data-model e thin-slices)
├── examples/order-release-reforge/  # Exemplo v2 ponta-a-ponta com dados, fatias e protótipo multi-view limpo
├── evals/                           # Suíte determinística de calibração adversarial (caso válido + defeitos plantados)
├── docs/                            # Arquitetura, UX Moderna, Oráculo de Paridade, Handoff Full-Application, Adapters e ADRs (ADR-001..ADR-010)
└── tests/                           # Suíte pytest (unitários, integração, dados, UI kit, VB6/Delphi, multi-IDE, multi-módulo e E2E)
```

---

## Documentação e Contratos

| Documento / Diretório | Propósito |
| --- | --- |
| [`docs/arquitetura.md`](docs/arquitetura.md) | Arquitetura v2, topologia `6 skills + 2 juízes read-only`, `data_extractor.py`, *UI Foundation Kit*, 2 Gates + Zero-Pause e as 8 Invariantes |
| [`docs/ux-reimaginacao-e-event-storming.md`](docs/ux-reimaginacao-e-event-storming.md) | Guia de *Modern Task-First UX*, *Event Storming*, OOUX (ORCA), *UI Foundation Kit*, atalhos *opt-in*, anti-Spec-Slop e KLM-GOMS |
| [`docs/oraculo-de-paridade.md`](docs/oraculo-de-paridade.md) | *Outcome & Data Parity*, 5 vereditos, *Intended Divergence Registry*, as 8 Invariantes de `ledger_check.py` e juízes read-only via `record-judgement` |
| [`docs/handoff-thin-slices.md`](docs/handoff-thin-slices.md) | Contrato do **Full-Application Blueprint + Ordered Slices Bundle (`000-foundation..NNN`)** e árvore completa de `reforge-handoff/` |
| [`docs/contrato-adapters.md`](docs/contrato-adapters.md) | Interface `SourceAdapter`, `LegacyDataInventory`, `extract_data_inventory(...)`, `data_extractor.py`, `VB6Adapter` e `DelphiAdapter` |
| [`docs/decisoes-de-arquitetura.md`](docs/decisoes-de-arquitetura.md) | ADRs fundacionais (`ADR-001` a `ADR-010`, incluindo a evolução v2) |
| [`docs/releases.md`](docs/releases.md) | Fluxo de **Semantic Release** via Release PR (`python-semantic-release`), Conventional Commits e artefatos de publicação |
| [`schemas/`](schemas/) | Os 9 JSON Schemas canônicos Draft 2020-12 |
| [`.memory-bank/constitution.md`](.memory-bank/constitution.md) | Constituição permanente do projeto (v2) |
| [`AGENTS.md`](AGENTS.md) | Guardrails de engenharia para contribuidores e agentes de IA |

---

## Desenvolvimento e Testes

```bash
# Sincronizar ambiente local
uv sync

# Rodar a suíte completa de testes com warnings tratados como erro
uv run pytest -W error

# Rodar as validações determinísticas de referência e calibração
uv run codesteer-reforge check examples/order-release-reforge
uv run codesteer-reforge prototype-check examples/order-release-reforge --strict
uv run codesteer-reforge klm examples/order-release-reforge --fail-on-regression --min-reduction 30
uv run codesteer-reforge eval

# Validar empacotamento wheel
uv build --wheel
```
