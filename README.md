# CodeSteer Reforge

[![CI](https://github.com/LuisCarlosLopes/codesteer-reforge/actions/workflows/ci.yml/badge.svg)](https://github.com/LuisCarlosLopes/codesteer-reforge/actions/workflows/ci.yml)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![Gerenciado com uv](https://img.shields.io/badge/uv-managed-6e40c9)

> **Engenharia reversa, reimaginação de domínio e UX, e oráculo de paridade para modernização de sistemas legados — empacotando fatias verticais verificadas prontas para qualquer harness de implementação.**

O **CodeSteer Reforge** é um framework híbrido (scripts determinísticos em Python + skills e juízes de IA) criado para modernizar sistemas existentes **sem cair na armadilha da tradução 1:1 de telas** nem na leitura cega de repositórios inteiros por LLM.

Ele analisa o sistema legado **sem alterar uma única linha do código original**, extrai regras de negócio e *Shadow IT* (planilhas paralelas e workarounds), consolida dezenas de telas fragmentadas em poucos workspaces ergonômicos orientados a decisão, prova matematicamente e adversarialmente que nenhuma regra crítica foi perdida, e exporta fatias verticais (*Thin Slices*) autossuficientes e **agnósticas de harness** — prontas para serem implementadas em qualquer harness agêntico, IDE (Cursor, Claude Code, Codex, Antigravity, Copilot, Kiro) ou por equipes de engenharia tradicionais.

> **Sugestão (Opcional — Não Mandatório) — Use junto com o [CodeSteer Atlas](https://github.com/LuisCarlosLopes/codesteer-atlas):** o CodeSteer Reforge **funciona 100% de forma autônoma sem o CodeSteer Atlas** (com `SourceAdapter`s locais, `codesteer-reforge inspect` paginado sob orçamento de contexto de 32 KiB e leitura cirúrgica). Contudo, quando o codebase legado é médio ou grande, **sugerimos indexá-lo previamente com o CodeSteer Atlas** (`atlas-index --workspace .`): o Atlas fornece índice AST, SQL, histórico Git e grafo de dependências via MCP — reduzindo o consumo de tokens, revelando o *blast radius* real e acelerando citações `caminho:linha` (selo 🟢 `CONFIRMED`). Veja as instruções opcionais no repositório do [CodeSteer Atlas](https://github.com/LuisCarlosLopes/codesteer-atlas).

---

## Posicionamento e Fluxo de Ponta a Ponta

O Reforge atua entre a descoberta estrutural do código legado (de forma autônoma ou com apoio **opcional/sugerido** do **CodeSteer Atlas**) e a entrega incremental das fatias em **qualquer harness de implementação ou fluxo de engenharia**:

```mermaid
flowchart LR
    Atlas["CodeSteer Atlas MCP (Opcional / Sugerido) - Indice AST, SQL, Git e Impacto"]
    FR["CodeSteer File Reader MCP (Opcional) - Leitura cirurgica de Markdown e tasks"]
    Reforge["CodeSteer Reforge - Discovery, Reimaginacao de Dominio/UX e Oraculo de Paridade"]
    Harness["Qualquer Harness de Implementacao, IDE Agentica ou Equipe Humana"]

    Atlas -. "Opcional: atlas_brief, atlas_search, atlas_context, atlas_graph" .-> Reforge
    Reforge -- "Thin Slices (HANDOFF.md, manifest.yaml, Contratos, Workspace Specs, Parity Tests)" --> Harness
    FR -. "Opcional: leitura cirurgica de specs" .-> Reforge
    Harness -. "Evidencias de Outcome Parity (Gate 3)" .-> Reforge
```

### Modo Autônomo vs. Com CodeSteer Atlas (Opcional/Sugerido)

| Capacidade | Modo Autônomo (Sem Atlas) ✅ Funciona 100% | Com **CodeSteer Atlas** (`atlas-index`) 💡 Sugerido em bases maiores |
| --- | --- | --- |
| **Descoberta de módulos e telas** | `SourceAdapter`s locais + `codesteer-reforge inspect` (orçamento de 32 KiB) + leitura estruturada | `atlas_brief` + `atlas_graph` mapeiam camadas e *blast radius* em segundos |
| **Extração de regras e SQL** | Leitura cirúrgica por arquivo/módulo com fatiamento `--module` | `atlas_search` + `atlas_context` + `atlas_expand` puxam apenas subgrafos cirúrgicos |
| **Rastreabilidade `caminho:linha`** | Totalmente suportada com validação determinística e `evidence-bundle.yaml` | Símbolos exatos e linhas recuperados em uma única consulta MCP |
| **Projetos pequenos / médios / grandes** | Ideal para projetos pequenos e módulos fatiados via `--module` | Altamente sugerido para monolitos (50k–1M+ LOC) visando menor consumo de tokens |

---

## Para Quem É e Que Problemas Resolve

| Problema clássico em modernizações | Como o CodeSteer Reforge resolve |
| --- | --- |
| **Cópia 1:1 de telas lentas** ("10 telas/modais para uma tarefa") | Reengenharia de UX via **Event Storming** (*Read Models*) + **OOUX (ORCA)** + **Postura Soberana** (*keyboard-first*) + **protótipo HTML clicável** antes de codar |
| **Regras críticas perdidas silenciosamente** na fusão de telas | **5 Vereditos de Curadoria**, fechamento matemático 100% via `ledger_check.py` e auditoria adversarial *read-only* pelo `chesterton-sentinel` |
| **Redesign bonito que piora a velocidade do operador** | Orçamento **KLM-GOMS** determinístico (`klm_calc.py`) + juiz `ux-ergonomics-judge` com mitigação de conflitos de teclado no browser (`F2`, `F5`, `Ctrl+F`) |
| **Dependência de acesso a bancos de produção ou APM** | Opera **100% localmente** com 3 fontes de verdade: código + DDL estático, screenshots opcionais e entrevista guiada + *Shadow IT* |
| **Risco de contaminar o repositório legado** | Leitura estritamente **read-only** sobre o legado; toda escrita fica confinada a `.reforge/` (e ao `--target` no `export`) |
| **Lock-in em um único harness de codificação** | Exporta *Thin Slices* autossuficientes (`HANDOFF.md`, `manifest.yaml`, contratos, Gherkin, protótipo) consumíveis por **qualquer harness, IDE agêntica ou equipe** (com `--output-dir` e `--format generic\|memory-bank`) |
| **Sistemas desktop clássicos (VB6 / Delphi)** | Camada plugável `adapters/` com `DefaultAtlasAdapter` (TS/JS/Python/Java/C#/Go/SQL), **`VB6Adapter`** (`CP1252`, `.vbp/.frm/.bas/.cls`, alertas `GAP` para `.frx/.ocx/.rpt`) e **`DelphiAdapter`** (parser `.dfm` binário `TPF0` → texto em Python puro, `.dpr/.pas/.dfm/.fmx`) |

---

## Como Funciona: 4 Fases e 3 Gates Humanos (HITL)

```mermaid
flowchart TB
    subgraph L0["Camada 0 — Substrato Determinístico Local (Read-Only no Legado)"]
        direction LR
        L0_Atlas["CodeSteer Atlas MCP<br/>AST, SQL, Git e Impacto"]:::infra
        L0_Adapters["Source Adapters<br/>DefaultAtlas · VB6 · Delphi"]:::infra
        L0_Py["Motor Python Determinístico<br/>trace · ledger_check · klm_calc"]:::validator
        L0_Atlas ~~~ L0_Adapters ~~~ L0_Py
    end

    subgraph F1["Fase 1 — Discovery As-Is"]
        direction LR
        A1["1. Cartographer<br/>Mapa e blast radius"]:::agent
        A2["2. Rule Excavator<br/>rule-ledger.yaml e SQL"]:::agent
        A3["3. Context Interviewer<br/>Shadow IT e screenshots"]:::agent
        A4["4. Flow Synthesizer<br/>Event Storming e invariantes"]:::agent
        A1 --> A2 --> A3 --> A4
    end

    V1[["Validador Python · check --phase discovery"]]:::validator
    G1{{"Gate 1 · HITL<br/>Validar regras, resolver INFERRED/GAP<br/>e confirmar Shadow IT"}}:::gate

    subgraph F2["Fase 2 — Reimaginação To-Be"]
        direction LR
        A5["5. Value Curator<br/>5 Vereditos e DIV-NNN"]:::agent
        A6["6. UX Consolidator<br/>OOUX: N telas → M workspaces"]:::agent
        A7["7. Interaction Designer<br/>Postura Soberana, KLM e Protótipo"]:::agent
        A8["8. Target Architect<br/>Arquitetura, dados e Thin Slices"]:::agent
        A5 --> A6 --> A7 --> A8
    end

    V2[["Validadores Python · klm + check --phase reimagine"]]:::validator

    subgraph F3["Fase 3 — Verificação Adversarial e Paridade"]
        direction LR
        J1["Juiz 1 · Read-Only<br/>Chesterton Sentinel<br/>Veredito: PASS / BLOCK"]:::judge
        J2["Juiz 2 · Read-Only<br/>UX Ergonomics Judge<br/>Veredito: PASS / WARN / BLOCK"]:::judge
        A9["9. Parity Architect<br/>parity-matrix.yaml<br/>e cenários Gherkin"]:::agent
        J1 --> A9
        J2 --> A9
    end

    V3[["Validador Python · check --phase verification (5 invariantes)"]]:::validator
    G2{{"Gate 2 · HITL<br/>Testar prototype/index.html, aprovar<br/>auditoria dos Juízes e Arquitetura"}}:::gate

    subgraph F4["Fase 4 — Empacotamento e Handoff (Agnóstico de Harness)"]
        direction LR
        A10["10. Slice Packager<br/>Dossiê da Thin Slice"]:::agent
        EXP[["check --phase all<br/>+ codesteer-reforge export"]]:::validator
        EXT(["Implementação Externa<br/>Qualquer Harness, IDE ou Equipe"]):::external
        A10 --> EXP --> EXT
    end

    G3{{"Gate 3 · HITL (por fatia)<br/>Aprovar Outcome Parity<br/>da fatia entregue"}}:::gate
    DONE(["Modernização Concluída · state: completed"]):::done

    L0 --> F1
    F1 --> V1 --> G1
    G1 -. "Ajustes / lacunas" .-> F1
    G1 -- "Aprovado" --> F2
    F2 --> V2 --> F3
    F3 -. "Veto BLOCK" .-> F2
    F3 --> V3 --> G2
    G2 -. "Ajustes UX / arquitetura" .-> F2
    G2 -- "Aprovado" --> F4
    F4 --> G3
    G3 -. "Próxima fatia" .-> F4
    G3 -- "Todas as fatias entregues" --> DONE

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

### Pilares Essenciais

1. **Determinismo antes de LLM:** validação JSON Schema Draft 2020-12, 5 invariantes de fechamento (`ledger_check.py`), cálculo KLM-GOMS (`klm_calc.py`) e máquina de estados física com hashes SHA-256 (`trace.py`) rodam em Python determinístico.
2. **Curadoria em 5 Vereditos:** toda regra extraída (`BR-NNN`) e item de *Shadow IT* (`SH-NNN`) recebe exatamente um veredito — `PRESERVE`, `EVOLVE`, `AUTOMATE`, `ABSORB_SHADOW` ou `RETIRE` — com registro obrigatório de divergências intencionais (`DIV-NNN` em `intended-divergence-log.md`).
3. **Oráculo de Paridade de Resultado (*Outcome Parity*):** prova equivalência na camada de domínio, invariantes de estado e cenários Gherkin (`@outcome-parity`, `@invariant`, `@intended-divergence`, `@keyboard-ergonomics`), em vez de comparação visual pixel-a-pixel.
4. **Juízes Adversariais Independentes (*Read-Only*):** `chesterton-sentinel` (veto binário `PASS`/`BLOCK` contra perda de regras ou transições ilegais) e `ux-ergonomics-judge` (`PASS`/`WARN`/`BLOCK` sobre KLM, densidade e atalhos).

---

## Instalação (Linux, Windows e macOS)

### Pré-requisitos

- **Python 3.11+**
- **[`uv`](https://docs.astral.sh/uv/)** instalado:
  - **Linux / macOS:** `curl -LsSf https://astral.sh/uv/install.sh | sh`
  - **Windows (PowerShell):** `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`
- *(Opcional — sugerido em bases médias/grandes)* **[CodeSteer Atlas](https://github.com/LuisCarlosLopes/codesteer-atlas)** (`atlas-index` + servidor MCP do Atlas) — **não é mandatório**; o Reforge funciona de forma autônoma sem ele, mas o Atlas reduz tokens e acelera mapas de *blast radius*
- *(Para implementar as fatias exportadas)* Qualquer harness agêntico, IDE (Cursor, Claude Code, Codex, Antigravity, Copilot, Kiro) ou fluxo de engenharia de sua preferência

### Opção 1 — Instalar a CLI globalmente (recomendado para uso em qualquer projeto)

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

### Opção 2 — Instalar em modo de desenvolvimento (a partir do clone local)

```bash
git clone https://github.com/LuisCarlosLopes/codesteer-reforge.git
cd codesteer-reforge
uv sync
uv run codesteer-reforge --help
```

### Atualizar a CLI (e Verificação Automática)

A CLI verifica automaticamente se há uma nova versão ou commit disponível (com cache local de 24h, timeout curto de 2s e aviso discreto em `stderr`, sempre desativado em `--json`, ambientes `CI` ou ao definir `CODESTEER_REFORGE_NO_UPDATE_CHECK=1` / passar `--no-update-check`).

Para verificar ou atualizar manualmente a qualquer momento:

```bash
# Apenas verificar se há atualização disponível (sem alterar nada)
codesteer-reforge update --check

# Simular o comando de atualização detectado automaticamente (uv tool, git clone ou pip)
codesteer-reforge update --dry-run

# Atualizar a CLI automaticamente
codesteer-reforge update
```

### Instalar as Skills e Juízes na sua IDE / Harness

O diretório canônico [`.reforge/`](.reforge/) contém as **12 skills** (`.reforge/skills/`) e os **2 juízes read-only** (`.reforge/agents/`). Distribua-os de forma idempotente para as IDEs e harnesses suportados:

```bash
# Modo interativo: abre a lista de opções para escolher em qual(is) IDE(s) instalar
codesteer-reforge install
codesteer-reforge install --scope global

# Simular sem alterar nada (dry-run)
codesteer-reforge install --ide all --dry-run

# Instalar globalmente para todas as IDEs/harnesses suportados (sem prompt)
codesteer-reforge install --ide all --scope global

# Ou instalar apenas em alvos específicos no projeto atual
codesteer-reforge install --ide cursor,claude,codex,antigravity --scope project --target /caminho/do/projeto

# Remover apenas os symlinks e arquivos TOML gerenciados pelo Reforge (preserva arquivos reais do usuário)
codesteer-reforge install --ide all --scope global --uninstall
```

| IDE / Harness (`--ide`) | Destino no escopo `project` | Destino no escopo `global` |
| --- | --- | --- |
| `cursor` | `.cursor/skills/` e `.cursor/agents/` | `~/.cursor/skills/` e `~/.cursor/agents/` |
| `claude` | `.claude/skills/` e `.claude/agents/` | `~/.claude/skills/` e `~/.claude/agents/` |
| `antigravity` | `.agent/skills/` e `.agent/agents/` | `~/.gemini/antigravity/skills/` e `~/.gemini/antigravity/agents/` |
| `copilot` | `.github/skills/` e `.github/agents/` | `~/.copilot/skills/` e `~/.copilot/agents/` |
| `kiro` | `.kiro/skills/` e `.kiro/agents/` | `~/.kiro/skills/` e `~/.kiro/agents/` |
| `codex` | `.agents/skills/` *(symlinks)* e `.codex/agents/*.toml` *(gerados)* | `~/.agents/skills/` *(symlinks)* e `~/.codex/agents/*.toml` *(gerados)* |

> **Nota sobre Codex e Plugins de Marketplace:** as 12 skills seguem o padrão aberto *Agent Skills* em `.agents/skills/` (ou `~/.agents/skills/`), e os 2 juízes *read-only* são gerados automaticamente como *custom subagents* TOML válidos (`name`, `description`, `developer_instructions`) em `.codex/agents/*.toml` (ou `~/.codex/agents/*.toml`), com proteção de arquivos do usuário e remoção segura via `--uninstall`. O repositório também inclui manifestos nativos de plugin em `.claude-plugin/`, `.codex-plugin/` e `.cursor-plugin/` apontando diretamente para `.reforge/`.

---

## Regras de Como Utilizar

Seguir estas 7 regras operacionais garante precisão, baixo custo de tokens e zero perda de regras de negócio:

1. **Verifique a prontidão e use o CodeSteer Atlas quando fizer sentido (opcional/sugerido):** execute `codesteer-reforge doctor` para auditar ambiente e IDEs. O **CodeSteer Atlas não é mandatório** — o Reforge funciona 100% em modo autônomo; em projetos médios/grandes, sugerimos rodar `atlas-index --workspace /caminho/do/legado` para reduzir tokens e obter *blast radius* imediato.
2. **Nunca modifique o código legado analisado:** o Reforge trabalha em modo estritamente *read-only* sobre o repositório original. Toda análise fica confinada em `.reforge/` (ou `.reforge/modules/<slug>/`).
3. **Escolha o modo correto para o porte do projeto (nunca tente *Big Bang* em monolitos):**
   - **Projeto pequeno (até ~50k LOC / 5–20 telas):** use o modo padrão sem `--module` (`.reforge/`).
   - **Projeto médio ou grande (50k–1M+ LOC / 20–500+ telas / múltiplos times):** use obrigatoriamente **`--module <slug>`** (`.reforge/modules/<slug>/`), atacando 1 domínio ou *Bounded Context* por vez (padrão *Strangler Fig*).
4. **Respeite os 3 Gates Humanos (HITL):** nenhum agente pode autoaprovar gates.
   - **Gate 1:** resolva todos os itens 🟡 `INFERRED`, 🔴 `GAP` e `unknown_lifecycle` abertos/reabertos e valide o *Shadow IT* antes da Fase 2 *(para binários sem fonte, você também pode importar evidência estática autenticada com `codesteer-reforge evidence import`)*.
   - **Gate 2:** abra e teste o protótipo clicável `prototype/index.html` no navegador e confirme `PASS` nos juízes antes da Fase 4.
   - **Gate 3:** valide a entrega com *Outcome Parity* implementada no projeto alvo (em qualquer harness ou fluxo) antes de fechar a fatia.
5. **Confie nos validadores determinísticos, não na memória do chat:** rode `codesteer-reforge check`, `codesteer-reforge inspect --view unknowns` e `codesteer-reforge klm --fail-on-regression` antes de aprovar qualquer gate.
6. **Faça pausas limpas de sessão entre módulos pesados:** como todo o estado vive em `state.json` e nos arquivos YAML/MD em disco, encerre conversas longas e retome numa conversa nova rodando `codesteer-reforge status` e `codesteer-reforge inspect --view summary`.
7. **Exporte uma *Thin Slice* por vez para o projeto alvo:** cada fatia exportada via `codesteer-reforge export` vai para `reforge-handoff/slices/<slug>/` (ou para o `--output-dir` / `--format` que seu harness preferir), pronta para uma branch/worktree dedicada e um PR enxuto.

---

## Guia Rápido de Uso

### A. Experimentar agora mesmo com o exemplo incluído (sem precisar de sistema legado)

O repositório traz um dossiê completo pronto em [`examples/order-release-reforge/`](examples/order-release-reforge/) consolidando **6 telas legadas + 1 planilha Excel (*Shadow IT*) em 1 workspace**, com protótipo HTML clicável:

```bash
# 1. Validar ambiente, schemas, ativos canônicos e ferramentas opcionais
codesteer-reforge doctor

# 2. Validar schemas JSON Draft 2020-12 e fechamento matemático 100% + autoridade epistêmica
codesteer-reforge check examples/order-release-reforge

# 3. Inspecionar resumo e regras paginadas sob orçamento de entrega (32 KiB)
codesteer-reforge inspect examples/order-release-reforge --view summary
codesteer-reforge inspect examples/order-release-reforge --view rules --limit 10 --json

# 4. Calcular o ganho ergonômico KLM-GOMS (esperado: 29.78s -> 5.42s, -81.80%, 6 -> 0 trocas de tela)
codesteer-reforge klm examples/order-release-reforge --fail-on-regression --min-reduction 30

# 5. Rodar a suíte determinística de calibração (1 caso válido + 4 casos com defeitos plantados)
codesteer-reforge eval

# 6. Abrir o protótipo clicável autocontido no navegador
# Linux: xdg-open | Windows (PowerShell): Start-Process | macOS: open
open examples/order-release-reforge/prototype/index.html
```

No protótipo aberto no navegador, teste os atalhos reais (`j`/`k`/setas, `F2` edição inline recalculando margem líquida em tempo real, `Ctrl+Enter` aprovação com guarda de alçada `ANALYST`/`MANAGER` e inadimplência > 15 dias, `Ctrl+K` Command Palette, `Ctrl+F` filtro, `D` alternância de densidade `compact`/`comfortable`, `?` ajuda).

### B. Projeto Pequeno — Fluxo Padrão (`.reforge/`)

```bash
# 1. (Opcional / sugerido) Indexar o codebase com CodeSteer Atlas
atlas-index --workspace /caminho/do/legado

# 2. Inicializar em modo read-only (detecta default_atlas, vb6 ou delphi automaticamente)
codesteer-reforge init --repo /caminho/do/legado --write-inventory

# 3. Acompanhar estado físico da sessão e resumo paginado
codesteer-reforge status --repo /caminho/do/legado
codesteer-reforge inspect /caminho/do/legado --view summary
```

Acione a skill **`reforge-orchestrator`** na sua IDE para conduzir as 4 fases com os gates determinísticos:

```bash
# Fase 1 -> Gate 1
codesteer-reforge check /caminho/do/legado --phase discovery
codesteer-reforge gate gate_1 --repo /caminho/do/legado --approved-by "seu-nome" --notes "Regras e Shadow IT validados"
codesteer-reforge advance reimagine --repo /caminho/do/legado

# Fases 2 e 3 -> Gate 2 (após testar .reforge/prototype/index.html)
codesteer-reforge klm /caminho/do/legado --fail-on-regression --min-reduction 30
codesteer-reforge check /caminho/do/legado --phase all
codesteer-reforge gate gate_2 --repo /caminho/do/legado --approved-by "seu-nome" --notes "Protótipo UX e juízes aprovados"
codesteer-reforge advance handoff --repo /caminho/do/legado

# Fase 4 -> Exportar Thin Slice agnóstica (padrão: reforge-handoff/slices/<slug>/)
codesteer-reforge export \
  --slice 001-order-release \
  --repo /caminho/do/legado \
  --target /caminho/do/novo-sistema

# Opcional: customizar diretório (--output-dir) ou usar layout .memory-bank/ (--format memory-bank)
codesteer-reforge export \
  --slice 001-order-release \
  --repo /caminho/do/legado \
  --target /caminho/do/novo-sistema \
  --output-dir docs/slices

# Após implementar a fatia no harness/IDE de sua escolha com Outcome Parity verde -> Gate 3
codesteer-reforge gate gate_3 --repo /caminho/do/legado --slice 001-order-release --approved-by "seu-nome"
codesteer-reforge advance completed --repo /caminho/do/legado
```

### C. Projetos Grandes e Monolitos — Modo Multi-Módulo (`--module <slug>`)

Em bases grandes (50k–1M+ LOC, ERPs VB6/Delphi/Java/C#/TS ou vários times atuando em paralelo), use **`--module <slug>`** em todos os comandos de sessão. Cada módulo recebe uma árvore 100% isolada em **`.reforge/modules/<slug>/`** (com seu próprio `state.json`, `trace.jsonl`, `discovery/`, `reimagine/`, `prototype/`, `verification/`, `handoff/` e `staging/`):

```bash
# 1. (Opcional / sugerido em monolitos) Indexar o monolito inteiro uma única vez com o CodeSteer Atlas
atlas-index --workspace /caminho/do/monolito

# 2. Inicializar módulos independentes (podem evoluir em paralelo, por times diferentes)
codesteer-reforge init --repo /caminho/do/monolito --module faturamento --write-inventory
codesteer-reforge init --repo /caminho/do/monolito --module estoque --write-inventory

# 3. Ver o painel consolidado de TODOS os módulos de uma só vez (sem passar --module)
codesteer-reforge status --repo /caminho/do/monolito

# 4. Inspecionar, validar e avançar um módulo específico sem afetar os demais
codesteer-reforge status --repo /caminho/do/monolito --module faturamento
codesteer-reforge check /caminho/do/monolito --module faturamento --phase all
codesteer-reforge klm /caminho/do/monolito --module faturamento --fail-on-regression --min-reduction 30
codesteer-reforge gate gate_2 --repo /caminho/do/monolito --module faturamento --approved-by "seu-nome"
codesteer-reforge advance handoff --repo /caminho/do/monolito --module faturamento

# 5. Exportar fatias de módulos diferentes para o MESMO projeto alvo (reforge-handoff/ ou --output-dir)
#    Os patches de constitution.md usam marcadores por módulo e os ADRs são prefixados
#    (ADR-reforge-<module>-*.md), evitando sobrescrita entre módulos!
codesteer-reforge export \
  --repo /caminho/do/monolito \
  --module faturamento \
  --slice 001-order-release \
  --target /caminho/do/novo-sistema
```

> **Regras para o slug de `--module`:** use apenas letras minúsculas, números, `-` ou `_` (1 a 64 caracteres, começando por letra/número, ex.: `faturamento`, `order-release`, `stock_v2`). Nomes internos reservados (`discovery`, `reimagine`, `prototype`, `verification`, `handoff`, `staging`, `modules`, `skills`, `agents`) são bloqueados automaticamente.

---

## Referência Rápida da CLI (`codesteer-reforge`)

Todos os comandos de inspeção e validação suportam `--json` para automação, e os comandos de sessão aceitam `--module <slug>` (`-m`).

| Comando | Suporta `--module` | O que faz |
| --- | :---: | --- |
| `codesteer-reforge doctor` | Sim | Diagnostica prontidão de Python, schemas, ativos canônicos, instalações multi-IDE, integridade de evidências e ferramentas opcionais (o CodeSteer Atlas nunca bloqueia prontidão) |
| `codesteer-reforge init` | Sim | Inicializa `.reforge/` (ou `.reforge/modules/<slug>/`) em modo read-only, detecta `.code-index/` opcional, seleciona `SourceAdapter` e gera inventário inicial |
| `codesteer-reforge status` | Sim | Exibe estado físico da sessão; sem `--module` em projetos multi-módulo, mostra o **painel consolidado de todos os módulos** |
| `codesteer-reforge inspect` | Sim | Projeta visões compactas e paginadas (`summary`, `rules`, `unknowns`, `screens`, `parity`, `evidence`) respeitando o orçamento de entrega de 32 KiB (`--budget-bytes`, `--offset`, `--limit`) |
| `codesteer-reforge evidence import` | Sim | Autentica por SHA-256 e importa evidência local ou JSON estruturado externo para `discovery/evidence-bundle.yaml` |
| `codesteer-reforge evidence verify` | Sim | Audita schema e integridade criptográfica (`evidence_id` / SHA-256) de todos os registros em `discovery/evidence-bundle.yaml` |
| `codesteer-reforge adapt` | Sim | Executa detecção de stack, staging isolado (`CP1252` / DFM `TPF0`) e extração determinística de telas legadas + alertas `GAP` de binários |
| `codesteer-reforge check` | Sim | Valida schemas JSON Draft 2020-12, as 5 invariantes de fechamento matemático, autoridade epistêmica (`observed`/`derived`/`inferred`), `unknown_lifecycle` e fecho transitivo `depends_on` |
| `codesteer-reforge klm` | Sim | Calcula o orçamento KLM-GOMS legado vs. alvo com suporte a `--fail-on-regression`, `--min-reduction` e `--markdown` |
| `codesteer-reforge gate` | Sim | Registra aprovação ou rejeição humana nos Gates 1, 2 e 3 validando pré-condições físicas em `state.json` |
| `codesteer-reforge advance` | Sim | Avança a máquina de estados física (`init → discovery → reimagine → verification → handoff → completed`) bloqueando transições inválidas |
| `codesteer-reforge export` | Sim | Exporta uma *Thin Slice* aprovada em formato autossuficiente e agnóstico de harness (`--format generic\|memory-bank`, `--output-dir`, `HANDOFF.md`, `manifest.yaml`, merge idempotente em `constitution.md` e ADRs isolados por módulo) |
| `codesteer-reforge install` | — | Instala ou remove skills e subagentes de `.reforge/` nas 6 IDEs/harnesses suportados (symlinks + TOML no Codex) |
| `codesteer-reforge eval` | — | Executa a suíte de calibração determinística (`evals/cases/*`) verificando bloqueio de 100% dos defeitos plantados e zero falsos positivos |
| `codesteer-reforge update` | — | Verifica e atualiza a CLI detectando automaticamente `uv tool`, clone `git` ou `pip` (`--check`, `--dry-run`, `--force`, `--method`, `--json`) |

---

## Estrutura do Repositório

```text
codesteer-reforge/
├── .claude-plugin/               # Manifesto nativo de plugin e marketplace para Claude Code
├── .codex-plugin/                # Manifesto nativo de plugin para Codex
├── .cursor-plugin/               # Manifesto nativo de plugin para Cursor Marketplace
├── .github/workflows/ci.yml      # CI automatizado (Linux, Windows e macOS — Python 3.11/3.12)
├── .memory-bank/constitution.md  # Princípios arquiteturais invioláveis (P1–P8)
├── .reforge/                     # Fonte canônica distribuída via symlinks/plugins para IDEs
│   ├── skills/                   # 12 skills (init, orchestrator, 4 Discovery, 4 Reimagine, 2 Verification/Handoff)
│   └── agents/                   # 2 juízes read-only (chesterton-sentinel.md, ux-ergonomics-judge.md)
├── adapters/                     # Camada plugável SourceAdapter (base, registry, default_atlas, vb6/, delphi/)
├── codesteer_reforge/            # CLI Typer, doctor, instalador multi-IDE, exportador agnóstico de Thin Slices e eval runner
├── scripts/                      # Motores determinísticos (trace.py, ledger_check.py, klm_calc.py, adapter_runner.py, evidence.py)
├── schemas/                      # 6 JSON Schemas canônicos Draft 2020-12 (incl. evidence-bundle.schema.json)
├── examples/order-release-reforge/ # Exemplo ponta-a-ponta com protótipo HTML clicável autocontido
├── evals/                        # Suíte de calibração (caso válido + 4 casos com defeitos plantados)
├── docs/                         # Arquitetura, UX/Event Storming, Oráculo de Paridade, Handoff de Thin Slices, Adapters e ADRs
└── tests/                        # Suíte pytest (unitários, integração, regressão VB6/Delphi, evidências, doctor, multi-módulo e piloto E2E)
```

---

## Documentação e Contratos

| Documento / Diretório | Propósito |
| --- | --- |
| [`docs/arquitetura.md`](docs/arquitetura.md) | Arquitetura em camadas, catálogo dos 10 agentes, 2 juízes e 5 scripts determinísticos |
| [`docs/ux-reimaginacao-e-event-storming.md`](docs/ux-reimaginacao-e-event-storming.md) | Guia prático de *Event Storming*, OOUX (ORCA), Postura Soberana, KLM-GOMS e protótipo clicável |
| [`docs/oraculo-de-paridade.md`](docs/oraculo-de-paridade.md) | *Outcome Parity*, 5 vereditos, *Intended Divergence Registry*, autoridade epistêmica, `ledger_check.py` e juízes adversariais |
| [`docs/handoff-thin-slices.md`](docs/handoff-thin-slices.md) | Contrato completo de handoff agnóstico de *Thin Slices* (`HANDOFF.md`, `manifest.yaml`, `--format` e `--output-dir`) |
| [`docs/contrato-adapters.md`](docs/contrato-adapters.md) | Interface `SourceAdapter` e detalhes de `DefaultAtlasAdapter`, `VB6Adapter` e `DelphiAdapter` |
| [`docs/decisoes-de-arquitetura.md`](docs/decisoes-de-arquitetura.md) | ADRs fundacionais (`ADR-001` a `ADR-008`) |
| [`docs/roadmap-implementacao.md`](docs/roadmap-implementacao.md) | Histórico de execução dos marcos `M0` a `M4` e critérios de aceite |
| [`docs/exemplos/exemplo-consolidacao-pedido.md`](docs/exemplos/exemplo-consolidacao-pedido.md) | Walkthrough didático da consolidação de 6 telas + 1 planilha *Shadow IT* em 1 workspace |
| [`schemas/`](schemas/) | JSON Schemas canônicos Draft 2020-12 |
| [`.memory-bank/constitution.md`](.memory-bank/constitution.md) | Constituição permanente do projeto |
| [`AGENTS.md`](AGENTS.md) | Guardrails de engenharia para contribuidores e agentes de IA neste repositório |

---

## Status de Entrega dos Marcos

| Marco | Escopo | Estado |
| --- | --- | --- |
| **M0 — Fundação & Contratos** | Schemas JSON Draft 2020-12, `trace.py`, `ledger_check.py`, `klm_calc.py`, `adapters/base.py` + `default_atlas.py`, testes unitários | **Concluído** |
| **M1 — Discovery Híbrido (Fase 1)** | Instalador multi-IDE, `init`, `reforge-orchestrator`, `cartographer`, `rule-excavator`, `context-interviewer`, `flow-synthesizer` | **Concluído** |
| **M2 — Reimaginação Domínio & UX (Fase 2)** | `value-curator`, `ux-consolidator`, `interaction-designer` (com protótipo HTML clicável autocontido) e `target-architect` | **Concluído** |
| **M3 — Oráculo, Juízes & Handoff Agnóstico (Fases 3–4)** | `chesterton-sentinel`, `ux-ergonomics-judge`, `parity-architect`, `slice-packager`, `export` agnóstico de harness, exemplo completo e `evals/` | **Concluído** |
| **M4 — Adapters Retrocompatíveis** | `adapters/vb6/` (`.frm`, `.bas`, `.vbp`, `CP1252`) e `adapters/delphi/` (`.pas`, `.dfm` binário `TPF0` → texto em Python puro, `.dpr`) | **Concluído** |

---

## Desenvolvimento e Testes

```bash
# Sincronizar ambiente local
uv sync

# Rodar a suíte completa de testes com warnings tratados como erro
uv run pytest -W error

# Rodar as validações determinísticas de referência e calibração
uv run codesteer-reforge check examples/order-release-reforge
uv run codesteer-reforge klm examples/order-release-reforge --fail-on-regression --min-reduction 30
uv run codesteer-reforge eval

# Validar empacotamento wheel
uv build --wheel
```
