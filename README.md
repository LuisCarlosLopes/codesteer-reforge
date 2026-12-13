# CodeSteer Reforge

[![CI](https://github.com/LuisCarlosLopes/codesteer-reforge/actions/workflows/ci.yml/badge.svg)](https://github.com/LuisCarlosLopes/codesteer-reforge/actions/workflows/ci.yml)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![Gerenciado com uv](https://img.shields.io/badge/uv-managed-6e40c9)

> **Engenharia reversa, reimaginação de domínio e UX, e oráculo de paridade para modernização de sistemas legados — empacotando fatias verticais verificadas para o CodeSteer Squad AI.**

O **CodeSteer Reforge** é um framework híbrido (scripts determinísticos em Python + skills e juízes de IA) criado para modernizar sistemas existentes **sem cair na armadilha da tradução 1:1 de telas** nem na leitura cega de repositórios inteiros por LLM.

Ele analisa o sistema legado **sem alterar uma única linha do código original**, extrai regras de negócio e *Shadow IT* (planilhas paralelas e workarounds), consolida dezenas de telas fragmentadas em poucos workspaces ergonômicos orientados a decisão, prova matematicamente e adversarialmente que nenhuma regra crítica foi perdida, e exporta fatias verticais (*Thin Slices*) prontas para o **CodeSteer Squad AI** implementar.

---

## Posicionamento no Ecossistema CodeSteer

O Reforge ocupa a camada intermediária entre a indexação estrutural do código e o ciclo agêntico de entrega de código:

```mermaid
flowchart LR
    Atlas["CodeSteer Atlas MCP - Indice AST, SQL, Git e Grafo de Impacto"]
    FR["CodeSteer File Reader MCP - Leitura cirurgica de Markdown e tasks"]
    Reforge["CodeSteer Reforge - Discovery, Reimaginacao de Dominio/UX e Oraculo de Paridade"]
    Squad["CodeSteer Squad AI - Loop de desenvolvimento: PO, Architect, Planner, Implementer, QA"]

    Atlas -- "atlas_brief, atlas_search, atlas_context, atlas_graph" --> Reforge
    Reforge -- "Thin Slices, Contratos, Workspace Specs, Parity Tests" --> Squad
    FR -. "Suporte a specs e memory-bank" .-> Squad
    Squad -. "Feedback de entrega e atualizacao de specs" .-> Reforge
```

---

## Para Quem É e Que Problemas Resolve

| Problema clássico em modernizações | Como o CodeSteer Reforge resolve |
| --- | --- |
| **Cópia 1:1 de telas lentas** ("10 telas/modais para uma tarefa") | Reengenharia de UX via **Event Storming** (*Read Models*) + **OOUX (ORCA)** + **Postura Soberana** (*keyboard-first*) + **protótipo HTML clicável** antes de codar |
| **Regras críticas perdidas silenciosamente** na fusão de telas | **5 Vereditos de Curadoria**, fechamento matemático 100% via `ledger_check.py` e auditoria adversarial *read-only* pelo `chesterton-sentinel` |
| **Redesign bonito que piora a velocidade do operador** | Orçamento **KLM-GOMS** determinístico (`klm_calc.py`) + juiz `ux-ergonomics-judge` com mitigação de conflitos de teclado no browser (`F2`, `F5`, `Ctrl+F`) |
| **Dependência de acesso a bancos de produção ou APM** | Opera **100% localmente** com 3 fontes de verdade: código + DDL estático, screenshots opcionais e entrevista guiada + *Shadow IT* |
| **Risco de contaminar o repositório legado** | Leitura estritamente **read-only** sobre o legado; toda escrita fica confinada a `.reforge/` (e ao `--target` no `export-squad`) |
| **Sistemas desktop clássicos (VB6 / Delphi)** | Camada plugável `adapters/` com `DefaultAtlasAdapter` (TS/JS/Python/Java/C#/Go/SQL), **`VB6Adapter`** (`CP1252`, `.vbp/.frm/.bas/.cls`, alertas `GAP` para `.frx/.ocx/.rpt`) e **`DelphiAdapter`** (parser `.dfm` binário `TPF0` → texto em Python puro, `.dpr/.pas/.dfm/.fmx`) |

---

## Como Funciona: 4 Fases e 3 Gates Humanos (HITL)

```mermaid
flowchart TB
    L0["Camada 0 Deterministica - CodeSteer Atlas MCP + Source Adapters + Python Validators"]
    F1["Fase 1: Discovery As-Is - Cartographer, Rule Excavator, Context Interviewer, Flow Synthesizer"]
    G1{"Gate 1: Validar Regras, Lacunas e Shadow IT"}
    F2["Fase 2: Reimaginacao To-Be - Value Curator, UX Consolidator, Interaction Designer, Target Architect"]
    F3["Fase 3: Verificacao Adversarial e Paridade - Chesterton Sentinel, UX Ergonomics Judge, Parity Architect"]
    G2{"Gate 2: Aprovar Prototipo UX, Auditoria Chesterton e Arquitetura"}
    F4["Fase 4: Slice Packaging - Slice Packager gera dossies para CodeSteer Squad AI"]
    G3{"Gate 3: Aprovar Outcome Parity por Fatia Entregue"}

    L0 --> F1
    F1 --> G1
    G1 --> F2
    F2 --> F3
    F3 --> G2
    G2 --> F4
    F4 --> G3
```

### Pilares Essenciais

1. **Determinismo antes de LLM:** validação JSON Schema Draft 2020-12, 5 invariantes de fechamento (`ledger_check.py`), cálculo KLM-GOMS (`klm_calc.py`) e máquina de estados física com hashes SHA-256 (`trace.py`) rodam em Python determinístico.
2. **Curadoria em 5 Vereditos:** toda regra extraída (`BR-NNN`) e item de *Shadow IT* (`SH-NNN`) recebe exatamente um veredito — `PRESERVE`, `EVOLVE`, `AUTOMATE`, `ABSORB_SHADOW` ou `RETIRE` — com registro obrigatório de divergências intencionais (`DIV-NNN` em `intended-divergence-log.md`).
3. **Oráculo de Paridade de Resultado (*Outcome Parity*):** prova equivalência na camada de domínio, invariantes de estado e cenários Gherkin (`@outcome-parity`, `@invariant`, `@intended-divergence`, `@keyboard-ergonomics`), em vez de comparação visual pixel-a-pixel.
4. **Juízes Adversariais Independentes (*Read-Only*):** `chesterton-sentinel` (veto binário `PASS`/`BLOCK` contra perda de regras ou transições ilegais) e `ux-ergonomics-judge` (`PASS`/`WARN`/`BLOCK` sobre KLM, densidade e atalhos).

---

## Instalação (macOS e Linux)

### Pré-requisitos

- **Python 3.11+**
- **[`uv`](https://docs.astral.sh/uv/)** instalado (`curl -LsSf https://astral.sh/uv/install.sh | sh`)
- *(Recomendado para o fluxo completo)* **CodeSteer Atlas** (`atlas-index`) e **CodeSteer Squad AI** configurados no seu ambiente.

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

### Instalar as Skills e Juízes na sua IDE

O diretório canônico [`.reforge/`](.reforge/) contém as **12 skills** (`.reforge/skills/`) e os **2 juízes read-only** (`.reforge/agents/`). Distribua-os via symlinks idempotentes para as IDEs suportadas:

```bash
# Simular sem alterar nada (dry-run)
codesteer-reforge install --ide all --dry-run

# Instalar globalmente para todas as IDEs suportadas
codesteer-reforge install --ide all --scope global

# Ou instalar apenas em IDEs específicas no projeto atual
codesteer-reforge install --ide cursor,claude,antigravity --scope project --target /caminho/do/projeto

# Remover apenas os symlinks gerenciados pelo Reforge (preserva arquivos reais do usuário)
codesteer-reforge install --ide all --scope global --uninstall
```

| IDE (`--ide`) | Destino no escopo `project` | Destino no escopo `global` |
| --- | --- | --- |
| `cursor` | `.cursor/skills/` e `.cursor/agents/` | `~/.cursor/skills/` e `~/.cursor/agents/` |
| `claude` | `.claude/skills/` e `.claude/agents/` | `~/.claude/skills/` e `~/.claude/agents/` |
| `antigravity` | `.agent/skills/` e `.agent/agents/` | `~/.gemini/antigravity/skills/` e `~/.gemini/antigravity/agents/` |
| `copilot` | `.github/skills/` e `.github/agents/` | `~/.copilot/skills/` e `~/.copilot/agents/` |
| `kiro` | `.kiro/skills/` e `.kiro/agents/` | `~/.kiro/skills/` e `~/.kiro/agents/` |

---

## Guia Rápido de Uso

### A. Experimentar agora mesmo com o exemplo incluído (sem precisar de sistema legado)

O repositório traz um dossiê completo pronto em [`examples/order-release-reforge/`](examples/order-release-reforge/) consolidando **6 telas legadas + 1 planilha Excel (*Shadow IT*) em 1 workspace**, com protótipo HTML clicável:

```bash
# 1. Validar schemas JSON Draft 2020-12 e fechamento matemático 100% das 5 invariantes
codesteer-reforge check examples/order-release-reforge

# 2. Calcular o ganho ergonômico KLM-GOMS (esperado: 29.78s -> 5.42s, -81.80%, 6 -> 0 trocas de tela)
codesteer-reforge klm examples/order-release-reforge --fail-on-regression --min-reduction 30

# 3. Rodar a suíte determinística de calibração (1 caso válido + 3 casos com defeitos plantados)
codesteer-reforge eval

# 4. Abrir o protótipo clicável autocontido no navegador (macOS: open | Linux: xdg-open)
open examples/order-release-reforge/prototype/index.html
```

No protótipo aberto no navegador, teste os atalhos reais (`j`/`k`/setas, `F2` edição inline recalculando margem líquida em tempo real, `Ctrl+Enter` aprovação com guarda de alçada `ANALYST`/`MANAGER` e inadimplência > 15 dias, `Ctrl+K` Command Palette, `Ctrl+F` filtro, `D` alternância de densidade `compact`/`comfortable`, `?` ajuda).

### B. Usar em um projeto legado real (Stack Moderna, VB6 ou Delphi)

```bash
# 1. (Opcional, recomendado para stacks modernas) Indexar com CodeSteer Atlas
atlas-index --workspace /caminho/do/legado

# 2. Inicializar o Reforge em modo estritamente read-only sobre o legado
#    Detecta automaticamente a stack (default_atlas, vb6 ou delphi),
#    normaliza encoding/DFM binário em .reforge/staging/ quando necessário
#    e gera .reforge/discovery/legacy-screens.yaml (+ alertas GAP de binários ilegíveis).
codesteer-reforge init --repo /caminho/do/legado --write-inventory

# 3. Consultar o estado físico da sessão e próximos passos
codesteer-reforge status --repo /caminho/do/legado
```

A partir daí, acione a skill **`reforge-orchestrator`** na sua IDE para conduzir as 4 fases com checkpoints determinísticos:

```bash
# Validar o fechamento parcial após Discovery (Fase 1) e aprovar Gate 1
codesteer-reforge check /caminho/do/legado --phase discovery
codesteer-reforge gate gate_1 --repo /caminho/do/legado --approved-by "seu-nome" --notes "Regras e Shadow IT validados"
codesteer-reforge advance reimagine --repo /caminho/do/legado

# Validar UX consolidada, orçamento KLM-GOMS e fechamento 100% antes do Gate 2
codesteer-reforge klm /caminho/do/legado --fail-on-regression --min-reduction 30
codesteer-reforge check /caminho/do/legado --phase all
codesteer-reforge gate gate_2 --repo /caminho/do/legado --approved-by "seu-nome" --notes "Protótipo UX e juízes aprovados"
codesteer-reforge advance handoff --repo /caminho/do/legado

# Exportar a Thin Slice diretamente para o .memory-bank/ do projeto alvo no CodeSteer Squad AI
codesteer-reforge export-squad \
  --slice 001-order-release \
  --repo /caminho/do/legado \
  --target /caminho/do/novo-sistema

# Após o CodeSteer Squad AI entregar a fatia com Outcome Parity verde, fechar o Gate 3
codesteer-reforge gate gate_3 --repo /caminho/do/legado --slice 001-order-release --approved-by "seu-nome"
codesteer-reforge advance completed --repo /caminho/do/legado
```

---

## Referência Rápida da CLI (`codesteer-reforge`)

Todos os comandos de inspeção e validação suportam `--json` para integração automatizada.

| Comando | O que faz |
| --- | --- |
| `codesteer-reforge init` | Inicializa `.reforge/` (read-only no legado), verifica `.code-index/`, detecta stack via `SourceAdapter` e opcionalmente grava o inventário de telas |
| `codesteer-reforge status` | Exibe fase atual, status dos 3 Gates HITL, adaptador ativo e presença dos artefatos físicos |
| `codesteer-reforge adapt` | Executa detecção de stack, staging isolado (CP1252 / DFM `TPF0`) e extração determinística de telas legadas + alertas `GAP` de binários |
| `codesteer-reforge install` | Instala ou remove symlinks de `.reforge/skills/` e `.reforge/agents/` nas 5 IDEs suportadas |
| `codesteer-reforge check` | Valida schemas JSON Draft 2020-12 e as 5 invariantes de fechamento matemático (`--phase discovery\|reimagine\|verification\|all`) |
| `codesteer-reforge klm` | Calcula o orçamento KLM-GOMS legado vs. alvo com suporte a `--fail-on-regression`, `--min-reduction` e `--markdown` |
| `codesteer-reforge gate` | Registra aprovação ou rejeição humana nos Gates 1, 2 e 3 validando pré-condições físicas em `.reforge/state.json` |
| `codesteer-reforge advance` | Avança a máquina de estados física (`init → discovery → reimagine → verification → handoff → completed`) bloqueando transições inválidas |
| `codesteer-reforge export-squad` | Materializa uma *Thin Slice* aprovada na estrutura `.memory-bank/` do **CodeSteer Squad AI** (com merge idempotente de `constitution.md`) |
| `codesteer-reforge eval` | Executa a suíte de calibração determinística (`evals/cases/*`) verificando bloqueio de 100% dos defeitos plantados e zero falsos positivos |

---

## Estrutura do Repositório

```text
codesteer-reforge/
├── .github/workflows/ci.yml      # CI automatizado (Linux Python 3.11/3.12 + macOS Python 3.12)
├── .memory-bank/constitution.md  # Princípios arquiteturais invioláveis (P1–P7)
├── .reforge/                     # Fonte canônica distribuída via symlinks para IDEs
│   ├── skills/                   # 12 skills (init, orchestrator, 4 Discovery, 4 Reimagine, 2 Verification/Handoff)
│   └── agents/                   # 2 juízes read-only (chesterton-sentinel.md, ux-ergonomics-judge.md)
├── adapters/                     # Camada plugável SourceAdapter (base, registry, default_atlas, vb6/, delphi/)
├── codesteer_reforge/            # CLI Typer, instalador multi-IDE, exportador Squad AI e eval runner
├── scripts/                      # Motores determinísticos (trace.py, ledger_check.py, klm_calc.py, adapter_runner.py)
├── schemas/                      # 5 JSON Schemas canônicos Draft 2020-12
├── examples/order-release-reforge/ # Exemplo ponta-a-ponta com protótipo HTML clicável autocontido
├── evals/                        # Suíte de calibração (caso válido + 3 casos com defeitos plantados)
├── docs/                         # Arquitetura, UX/Event Storming, Oráculo de Paridade, Squad AI, Adapters e ADRs
└── tests/                        # Suíte pytest (unitários, integração, regressão VB6/Delphi e piloto E2E)
```

---

## Documentação e Contratos

| Documento / Diretório | Propósito |
| --- | --- |
| [`docs/arquitetura.md`](docs/arquitetura.md) | Arquitetura em camadas, catálogo dos 10 agentes, 2 juízes e 4 scripts determinísticos |
| [`docs/ux-reimaginacao-e-event-storming.md`](docs/ux-reimaginacao-e-event-storming.md) | Guia prático de *Event Storming*, OOUX (ORCA), Postura Soberana, KLM-GOMS e protótipo clicável |
| [`docs/oraculo-de-paridade.md`](docs/oraculo-de-paridade.md) | *Outcome Parity*, 5 vereditos, *Intended Divergence Registry*, `ledger_check.py` e juízes adversariais |
| [`docs/integracao-squad-ai.md`](docs/integracao-squad-ai.md) | Contrato completo de handoff entre CodeSteer Reforge e **CodeSteer Squad AI** (`.memory-bank/`) |
| [`docs/contrato-adapters.md`](docs/contrato-adapters.md) | Interface `SourceAdapter` e detalhes de `DefaultAtlasAdapter`, `VB6Adapter` e `DelphiAdapter` |
| [`docs/decisoes-de-arquitetura.md`](docs/decisoes-de-arquitetura.md) | ADRs fundacionais (`ADR-001` a `ADR-007`) |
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
| **M3 — Oráculo, Juízes & Handoff Squad AI (Fases 3–4)** | `chesterton-sentinel`, `ux-ergonomics-judge`, `parity-architect`, `slice-packager`, `export-squad` para `.memory-bank/`, exemplo completo e `evals/` | **Concluído** |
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
