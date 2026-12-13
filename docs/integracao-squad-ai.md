# Integração com o CodeSteer Squad AI

Este documento define o contrato exato entre o **CodeSteer Reforge** e o **CodeSteer Squad AI** — o loop agêntico de desenvolvimento que transforma as fatias especificadas pelo Reforge em código auditado e PR revisável.

---

## 1. Divisão Clara de Responsabilidades (Zero Duplicação)

| Camada | Ferramenta | O que faz | O que **NÃO** faz |
| --- | --- | --- | --- |
| **Descoberta Estrutural** | **CodeSteer Atlas** (+ File Reader MCP) | Indexa AST, SQL, Git e grafo de impacto via MCP | Não extrai intenção de negócio nem projeta UX |
| **Reengenharia e Paridade** | **CodeSteer Reforge** | Extrai regras, aplica Event Storming + OOUX + KLM, valida protótipo UX, roda juízes Chesterton/UX e empacota *Thin Slices* com testes de paridade | Não substitui o `planner`, `implementer`, `code-reviewer` ou `verifier` do Squad AI |
| **Entrega de Código** | **CodeSteer Squad AI** (`$squad-codesteer`) | Consome os artefatos exportados em `.memory-bank/`, planeja arquivos/diffs (`IPD`), implementa, audita testes e executa `quality-gate` até PR | Não faz arqueologia completa de sistemas legados nem redesenha a ontologia inteira do produto |

---

## 2. Mapeamento do Pacote de Handoff → `.memory-bank/`

Ao concluir a Fase 4 (`slice-packager`) ou executar `codesteer-reforge export-squad --slice <NNN> --target <caminho-projeto-alvo>`, o Reforge gera um dossiê pronto para a estrutura nativa do **CodeSteer Squad AI**:

```mermaid
flowchart LR
    subgraph ReforgeOut[".reforge/handoff/slices/001-order-release/"]
        R1["brief.md + rule-subset.yaml"]
        R2["architecture-delta.md + target-data-model.md"]
        R3["contracts/openapi.yaml + workspace-spec.md"]
        R4["acceptance.feature + characterization-cases.yaml"]
        R5["adrs/DIV-*.md"]
    end

    subgraph SquadIn["projeto-alvo/.memory-bank/"]
        S1["constitution.md - Regras inviolaveis de paridade e Postura Soberana"]
        S2["adrs/ - Decisoes arquiteturais e Divergencias Intencionais"]
        S3["specs/001-order-release/prd.md - Contexto, JTBD e regras da fatia"]
        S4["specs/001-order-release/spec.md - TSD com contratos, estados e Gherkin"]
        S5["specs/001-order-release/architecture.md - ARD da fatia e modelo de dados"]
        S6["specs/001-order-release/workspace-spec.md - UX consolidada, atalhos e KLM"]
        S7["specs/001-order-release/state.yaml - Estado inicial pronto para planner"]
    end

    R1 --> S3
    R3 --> S4
    R4 --> S4
    R2 --> S5
    R3 --> S6
    R5 --> S2
```

### Tabela de Mapeamento Detalhada

| Artefato no Reforge | Destino no CodeSteer Squad AI | Como o Squad AI consome |
| --- | --- | --- |
| `handoff/constitution-patch.md` | `.memory-bank/constitution.md` | Regras permanentes: invariantes críticos, Postura Soberana, proibição de quebrar `intended-divergence-log` |
| `reimagine/intended-divergence-log.md` + ADRs | `.memory-bank/adrs/ADR-reforge-*.md` | Contexto histórico para que o `architect` e `code-reviewer` não revertam melhorias intencionais |
| `slices/<slug>/brief.md` + `rule-subset.yaml` | `.memory-bank/specs/<slug>/prd.md` | Entrada estruturada para o fluxo (`product-manager` já pré-preenchido e validado no Gate 1/2) |
| `slices/<slug>/contracts/` + `acceptance.feature` | `.memory-bank/specs/<slug>/spec.md` | Especificação técnica verificável (TSD) + critérios de *Outcome Parity* para `spec-reviewer` e `tester` |
| `slices/<slug>/architecture-delta.md` | `.memory-bank/specs/<slug>/architecture.md` | Decisão arquitetural da fatia (ARD) para o `planner` |
| `slices/<slug>/workspace-spec.md` + `prototype/` | `.memory-bank/specs/<slug>/workspace-spec.md` | Referência exata de UI/densidade/atalhos para `ui-builder` / `implementer` e testes Playwright |
| `slices/<slug>/state.initial.yaml` | `.memory-bank/specs/<slug>/state.yaml` | Estado inicial já apontando os artefatos pré-populados para o track `FEATURE` ou `EPIC` |

---

## 3. Fluxo Operacional Ponta a Ponta (Dia a Dia)

1. **No repositório legado:**
   - Indexar com `atlas-index --workspace .`
   - Rodar o pipeline do **CodeSteer Reforge** (Fases 1 a 4), aprovando Gate 1 (regras/lacunas/Shadow IT) e Gate 2 (protótipo UX clicável + auditoria `chesterton-sentinel` + arquitetura alvo).
2. **Exportar a primeira fatia vertical (*Thin Slice*):**
   - `codesteer-reforge export-squad --slice 001-order-release --target ~/GitHub/novo-sistema`
3. **No projeto alvo moderno (usando worktree isolado, conforme convenção do Squad AI):**
   - Criar worktree dedicado para a fatia (`1 slug = 1 repo = 1 branch = 1 worktree`), ex.: `novo-sistema--001-order-release`.
   - Rodar `atlas-index --workspace .` dentro do worktree.
   - Acionar o loop do **CodeSteer Squad AI**:
     ```text
     $squad-codesteer
     Executar o slug 001-order-release já especificado pelo CodeSteer Reforge em .memory-bank/specs/001-order-release/.
     ```
4. **Fechamento e Sincronização (Gate 3):**
   - Após o Squad AI entregar a fatia com `quality.md` aprovado e testes de paridade verdes, o usuário aprova o **Gate 3** no Reforge, registrando a fatia como concluída e preparando o export da fatia `002`.

---

## 4. Benefício Prático dessa Integração

- O **CodeSteer Squad AI** deixa de precisar "descobrir requisitos de legado às cegas" durante a fase de `prd-writer` / `spec-writer`.
- O `planner` e o `implementer` recebem **contratos fechados, matriz de invariantes e um protótipo UX validado por humanos**, reduzindo drasticamente retrabalho e regressões de negócio.
- Os juízes e validadores do Squad AI (`spec-reviewer`, `tester`, `code-reviewer`, `verifier`) passam a contar com os cenários `@outcome-parity` e `@invariant` como oráculo objetivo de aceite.
