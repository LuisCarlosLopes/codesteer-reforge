# CodeSteer Reforge

> **Engenharia reversa, reimaginação de domínio e UX, e oráculo de paridade para reconstrução de sistemas legados — preparado para entregar fatias executáveis ao CodeSteer Squad AI.**

O **CodeSteer Reforge** é um framework híbrido (determinístico + agentes de IA) projetado para modernizar sistemas existentes **sem cair na armadilha da tradução 1:1 de telas** nem na leitura cega de código por LLM. Ele extrai o conhecimento operacional do legado, reimagina regras de negócio e fluxos de interface (consolidando dezenas de telas fragmentadas em poucos workspaces eficientes), valida matematicamente e adversarialmente a preservação de invariantes, e empacota fatias verticais prontas para execução no **CodeSteer Squad AI**.

---

## Posicionamento no Ecossistema CodeSteer

O Reforge não substitui o indexador semântico nem o loop de desenvolvimento: ele ocupa exatamente a camada intermediária entre descoberta estrutural e entrega agêntica.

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

## Pilares Arquiteturais

1. **Modelo Ferradura Estendido (*Spec-Anchored*):** sobe do código legado até especificações formais intermediárias (regras, invariantes, modelos de leitura e arquitetura alvo) antes de descer para a implementação moderna.
2. **Motor Híbrido (Determinístico + LLM):** estrutura, símbolos, dependências e SQL estático vêm do **CodeSteer Atlas** e de validadores Python determinísticos (`ledger_check.py`, `klm_calc.py`, `trace.py`); os agentes LLM operam sobre subgrafos focados, sem varrer o repositório inteiro em texto bruto.
3. **Três Fontes de Verdade Locais:**
   - **Código-fonte e DDL/schemas estáticos** no repositório;
   - **Screenshots do sistema legado** (opcionais, para mapear UI atual);
   - **Entrevista guiada com o usuário e Shadow IT** (planilhas paralelas, workarounds, dores reais de operação).
   *(Por decisão arquitetural explícita, não utiliza profiling de banco de dados em produção nem telemetria/APM ao vivo.)*
4. **Curadoria em 5 Vereditos:** toda regra extraída recebe classificação explícita — `PRESERVE`, `EVOLVE`, `AUTOMATE`, `ABSORB_SHADOW` ou `RETIRE` — com registro obrigatório de divergências intencionais (`intended-divergence-log.md`).
5. **Reengenharia de UX (*Event Storming* + OOUX + Postura Soberana + KLM-GOMS):** consolida `N` telas antigas em `1–2` workspaces orientados a decisão, priorizando alta densidade informacional, navegação *keyboard-first* e redução mensurável de atrito operacional, validada em **protótipo HTML clicável** antes de codar.
6. **Oráculo de Paridade de Resultado (*Outcome Parity*) + Juízes Adversariais:** valida equivalência de negócio e invariantes de estado no domínio (em vez de comparação visual pixel-a-pixel), com auditoria independente do `chesterton-sentinel` e validação matemática 100% fechada via `ledger_check.py`.
7. **Retrocompatibilidade sem Acoplamento (*Source Adapters*):** o núcleo é agnóstico de linguagem. O MVP foca em stacks já indexadas pelo Atlas (TS/JS, Python, Java, C#, Go, etc.), enquanto a camada plugável `adapters/` garante suporte futuro a **VB6** (`.frm/.bas/.cls/.vbp`) e **Delphi** (`.pas/.dfm/.dpr`) sem alterar o core.

---

## Fluxo Operacional: 4 Fases e 3 Gates Humanos (HITL)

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

---

## Índice de Documentação e Contratos

| Documento / Schema | Propósito |
| --- | --- |
| [`docs/arquitetura.md`](docs/arquitetura.md) | Arquitetura completa, camadas, catálogo dos 10 agentes, 2 juízes e 4 scripts determinísticos |
| [`docs/ux-reimaginacao-e-event-storming.md`](docs/ux-reimaginacao-e-event-storming.md) | Guia didático de *Event Storming*, OOUX (ORCA), Postura Soberana, KLM-GOMS e protótipo clicável |
| [`docs/oraculo-de-paridade.md`](docs/oraculo-de-paridade.md) | *Outcome Parity*, 5 vereditos, *Intended Divergence Registry*, `ledger_check.py` e juízes adversariais |
| [`docs/integracao-squad-ai.md`](docs/integracao-squad-ai.md) | Contrato de handoff completo entre CodeSteer Reforge e **CodeSteer Squad AI** (`.memory-bank/`) |
| [`docs/contrato-adapters.md`](docs/contrato-adapters.md) | Interface `SourceAdapter` e especificação de retrocompatibilidade futura para VB6 e Delphi |
| [`docs/decisoes-de-arquitetura.md`](docs/decisoes-de-arquitetura.md) | ADRs fundacionais (`ADR-001` a `ADR-007`) |
| [`docs/roadmap-implementacao.md`](docs/roadmap-implementacao.md) | Roadmap executável em 5 marcos (`M0` a `M4`) com critérios de aceite e piloto inicial |
| [`docs/exemplos/exemplo-consolidacao-pedido.md`](docs/exemplos/exemplo-consolidacao-pedido.md) | Exemplo ponta-a-ponta de consolidação de 6 telas + 1 planilha Shadow IT em 1 workspace |
| [`schemas/`](schemas/) | JSON Schemas canônicos Draft 2020-12 para validação automática em `M0` |
| [`AGENTS.md`](AGENTS.md) | Instruções e guardrails para agentes de IA que desenvolvem este repositório |
| [`.memory-bank/constitution.md`](.memory-bank/constitution.md) | Constituição permanente do projeto para execução via **CodeSteer Squad AI** |

---

## Roadmap de Implementação

| Marco | Escopo | Estado |
| --- | --- | --- |
| **M0 — Fundação & Contratos** | Arquitetura, schemas JSON, `trace.py`, `ledger_check.py`, `klm_calc.py`, `adapters/base.py` + `default_atlas.py`, testes unitários | **Concluído (MVP)** |
| **M1 — Discovery Híbrido (Fase 1)** | Instalador multi-IDE, `init`, `reforge-orchestrator`, `cartographer`, `rule-excavator`, `context-interviewer`, `flow-synthesizer` | **Concluído (MVP)** |
| **M2 — Reimaginação Domínio & UX (Fase 2)** | `value-curator`, `ux-consolidator`, `interaction-designer` (com protótipo HTML clicável autocontido) e `target-architect` | **Concluído (MVP)** |
| **M3 — Oráculo, Juízes & Handoff Squad AI (Fases 3–4)** | `chesterton-sentinel`, `ux-ergonomics-judge`, `parity-architect`, `slice-packager`, `export-squad` para `.memory-bank/`, exemplo completo e `evals/` | **Concluído (MVP)** |
| **M4 — Adapters Retrocompatíveis** | `adapters/vb6/` (`.frm`, `.bas`, `.vbp`, `CP1252`) e `adapters/delphi/` (`.pas`, `.dfm` binário `TPF0`→texto, `.dpr`) | **Concluído** |

---

## Como Usar o MVP Localmente (macOS / Linux)

```bash
# 1. Instalar dependências e CLI com uv
uv sync

# 2. Validar a suíte completa de testes automatizados (unitários, integração e piloto E2E)
uv run pytest

# 3. Validar o exemplo ponta-a-ponta (fechamento 100% + orçamento KLM-GOMS + calibração evals/)
uv run codesteer-reforge check examples/order-release-reforge
uv run codesteer-reforge klm examples/order-release-reforge --fail-on-regression --min-reduction 30
uv run codesteer-reforge eval

# 4. Instalar skills e juízes canônicos (_reforge/) via symlinks nas IDEs suportadas
uv run codesteer-reforge install --ide all --dry-run

# 5. Inicializar em um projeto legado alvo (100% read-only sobre o código legado)
uv run codesteer-reforge init --repo /caminho/do/legado --write-inventory

# 6. Exportar uma Thin Slice aprovada para o .memory-bank/ do CodeSteer Squad AI
uv run codesteer-reforge export-squad --slice 001-order-release --repo examples/order-release-reforge --target /caminho/do/novo-sistema
```
