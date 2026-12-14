# Handoff Agnóstico de *Thin Slices* (Qualquer Harness ou Equipe)

Este documento define o contrato de saída do **CodeSteer Reforge**: um pacote autossuficiente, estruturado e **100% agnóstico de harness de implementação**.

As *Thin Slices* geradas pelo Reforge podem ser implementadas em **qualquer harness agêntico ou fluxo de engenharia** — incluindo agentes de código em IDEs (Cursor, Claude Code, Codex, Antigravity, GitHub Copilot, Kiro), frameworks *spec-driven*, orquestradores multi-agente ou equipes de engenharia tradicionais.

---

## 1. Divisão Clara de Responsabilidades

| Camada | Ferramenta / Ator | O que faz | O que **NÃO** faz |
| --- | --- | --- | --- |
| **Descoberta Estrutural** | **CodeSteer Atlas** (+ File Reader MCP) *(opcional/recomendado)* | Indexa AST, SQL, Git e grafo de impacto via MCP | Não extrai intenção de negócio nem projeta UX |
| **Reengenharia e Paridade** | **CodeSteer Reforge** | Extrai regras, aplica Event Storming + OOUX + KLM, valida protótipo UX, roda juízes Chesterton/UX e empacota *Thin Slices* com testes de paridade | Não impõe um harness específico nem escreve código de produção da aplicação alvo |
| **Entrega de Código** | **Qualquer Harness, IDE Agêntica ou Equipe Humana** | Consome o pacote exportado (`HANDOFF.md`, `manifest.yaml`, `prd.md`, `spec.md`, `architecture.md`, `workspace-spec.md`, `prototype/`, `adrs/`), planeja diffs, implementa, roda os testes de paridade e abre PR | Não precisa refazer arqueologia completa do legado nem redescobrir regras ocultas |

---

## 2. Mapeamento do Pacote Exportado (`codesteer-reforge export`)

Ao concluir a Fase 4 (`slice-packager`), execute:

```bash
# Formato padrão agnóstico -> <projeto-alvo>/reforge-handoff/slices/<slug>/
codesteer-reforge export --slice 001-order-release --target /caminho/do/novo-sistema

# Diretório customizado para qualquer convenção do harness/repositório alvo
codesteer-reforge export --slice 001-order-release --target /caminho/do/novo-sistema --output-dir docs/slices

# Layout opcional compatível com convenção .memory-bank/ (specs/<slug>/)
codesteer-reforge export --slice 001-order-release --target /caminho/do/novo-sistema --format memory-bank
```

```mermaid
flowchart LR
    subgraph ReforgeOut[".reforge/handoff/slices/001-order-release/"]
        R1["brief.md + rule-subset.yaml"]
        R2["architecture-delta.md + target-data-model.md"]
        R3["contracts/openapi.yaml + workspace-spec.md"]
        R4["acceptance.feature + characterization-cases.yaml"]
        R5["adrs/DIV-*.md + manifest.yaml"]
    end

    subgraph TargetOut["projeto-alvo/reforge-handoff/ (ou --output-dir)"]
        S1["constitution.md - Invariantes de paridade e Postura Soberana"]
        S2["adrs/ - Decisoes arquiteturais e Divergencias Intencionais"]
        S3["slices/001-order-release/HANDOFF.md - Guia executavel universal"]
        S4["slices/001-order-release/prd.md - Contexto, JTBD e regras"]
        S5["slices/001-order-release/spec.md - Contratos, Gherkin e casos"]
        S6["slices/001-order-release/architecture.md - Arquitetura e dados"]
        S7["slices/001-order-release/workspace-spec.md + prototype/index.html"]
        S8["slices/001-order-release/manifest.yaml - Metadados estruturados"]
    end

    R1 --> S4
    R3 --> S5
    R4 --> S5
    R2 --> S6
    R3 --> S7
    R5 --> S2
    R5 --> S8
    S8 --> S3
```

### Tabela de Artefatos Exportados

| Artefato no Reforge | Destino no Formato `generic` (padrão) | Destino no Formato `memory-bank` (opcional) | Papel para o Harness / Equipe |
| --- | --- | --- | --- |
| `handoff/constitution-patch.md` | `reforge-handoff/constitution.md` | `.memory-bank/constitution.md` | Cláusulas permanentes (merge idempotente por marcadores HTML, isolado por `--module`) |
| `reimagine/intended-divergence-log.md` + `adrs/` | `reforge-handoff/adrs/ADR-reforge-*.md` | `.memory-bank/adrs/ADR-reforge-*.md` | Registro de melhorias intencionais para evitar reversões indevidas no code review |
| *(Gerado automaticamente)* | `reforge-handoff/slices/<slug>/HANDOFF.md` | `.memory-bank/specs/<slug>/HANDOFF.md` | Ponto de entrada único com ordem de leitura, inventário e critérios do Gate 3 |
| `slices/<slug>/brief.md` + `rule-subset.yaml` | `reforge-handoff/slices/<slug>/prd.md` (+ `rule-subset.yaml`) | `.memory-bank/specs/<slug>/prd.md` (+ `rule-subset.yaml`) | Contexto de negócio, escopo In/Out, telas substituídas e tabela de regras/invariantes |
| `slices/<slug>/contracts/` + `acceptance.feature` + `characterization-cases.yaml` | `reforge-handoff/slices/<slug>/spec.md` (+ cópias literais) | `.memory-bank/specs/<slug>/spec.md` (+ cópias literais) | Contratos OpenAPI/JSON e oráculo de *Outcome Parity* para implementação e testes |
| `slices/<slug>/architecture-delta.md` + `target-data-model.md` | `reforge-handoff/slices/<slug>/architecture.md` | `.memory-bank/specs/<slug>/architecture.md` | Arquitetura da fatia, enforcement de `state_guard` no domínio e modelo de dados |
| `slices/<slug>/workspace-spec.md` + `prototype/` | `reforge-handoff/slices/<slug>/workspace-spec.md` (+ `prototype/index.html`) | `.memory-bank/specs/<slug>/workspace-spec.md` (+ `prototype/index.html`) | Referência de UX consolidada, densidade, atalhos de teclado e protótipo clicável validado |
| `reimagine/DESIGN.md` *(ou `slices/<slug>/DESIGN.md`)* | `reforge-handoff/slices/<slug>/DESIGN.md` | `.memory-bank/specs/<slug>/DESIGN.md` | Contrato de sistema visual (tokens, tipografia, WCAG AA, estados e anti-slop), consumível nativamente por qualquer harness ou Impeccable na nova stack |
| `slices/<slug>/manifest.yaml` | `reforge-handoff/slices/<slug>/manifest.yaml` | `.memory-bank/specs/<slug>/manifest.yaml` | Metadados estruturados neutros (`slug`, `delivery_scope`, `status`, `reforge_gates`, `judges`, `artifacts`) |

---

## 3. Fluxo Operacional Ponta a Ponta (Qualquer Harness)

1. **No repositório legado:**
   - *(Recomendado)* Indexar com `atlas-index --workspace .`.
   - Rodar o pipeline do **CodeSteer Reforge** (Fases 1 a 4), aprovando **Gate 1** (regras/lacunas/Shadow IT) e **Gate 2** (protótipo UX clicável + auditoria `chesterton-sentinel` + arquitetura alvo).
2. **Exportar uma *Thin Slice* validada:**
   ```bash
   codesteer-reforge export --slice 001-order-release --repo /caminho/do/legado --target /caminho/do/novo-sistema
   ```
3. **No projeto alvo (usando o harness, IDE ou fluxo de engenharia de sua preferência):**
   - Criar uma branch ou worktree isolado para a fatia (`001-order-release`).
   - Iniciar o agente/harness escolhido apontando diretamente para o guia de entrada da fatia:
     ```text
     Leia reforge-handoff/slices/001-order-release/HANDOFF.md, reforge-handoff/constitution.md e os artefatos referenciados em manifest.yaml.
     Implemente a fatia 001-order-release respeitando 100% dos contratos, state_guards no domínio/API, workspace-spec.md e divergências intencionais, e valide todos os cenários de acceptance.feature e characterization-cases.yaml.
     ```
4. **Fechamento e Sincronização (Gate 3):**
   - Após a implementação entregar todos os cenários `@outcome-parity`, `@invariant`, `@intended-divergence` e `@keyboard-ergonomics` verdes na stack alvo, o humano aprova o **Gate 3** no Reforge:
     ```bash
     codesteer-reforge gate gate_3 --repo /caminho/do/legado --slice 001-order-release --approved-by "<revisor>"
     ```
   - A aprovação libera a exportação e entrega da fatia seguinte (`002-*`).

---

## 4. Suporte a Projetos Grandes (Multi-Módulo)

Quando múltiplos módulos de um monolito legado (`--module faturamento`, `--module estoque`) exportam fatias para o **mesmo repositório alvo**:
- `constitution.md` usa marcadores HTML isolados por módulo (`<!-- codesteer-reforge:<module>:start -->` … `<!-- codesteer-reforge:<module>:end -->`), garantindo merge 100% idempotente sem sobrescrever outros módulos nem regras pré-existentes do projeto alvo;
- ADRs são prefixados por módulo (`ADR-reforge-<module>-*.md`), eliminando colisões de nome de arquivo.
