# Handoff *Zero-Pause*: Full-Application Blueprint + Ordered Slices Bundle

Este documento define o contrato de saída do **CodeSteer Reforge v2**: um **dossiê completo da aplicação inteira** — composto pelo **Blueprint Global + `schema.sql` completo + fatia `000-foundation` + todas as fatias `001..NNN` ordenadas topologicamente** — compilado deterministicamente em Python e **100% agnóstico de modelo LLM e de harness de implementação**.

O pacote gerado por `codesteer-reforge export` pode ser executado de ponta a ponta por **qualquer harness agêntico, IDE (Cursor, Claude Code, Codex, Antigravity, GitHub Copilot, Kiro), framework *spec-driven* ou equipe de engenharia humana**, sem pausas artificiais por fatia.

---

## 1. Divisão Clara de Responsabilidades

| Camada | Ferramenta / Ator | O que faz | O que **NÃO** faz |
| --- | --- | --- | --- |
| **Descoberta Estrutural** | **CodeSteer Atlas** *(opcional/sugerido)* + `SourceAdapter`s + `data_extractor.py` | Indexa AST, SQL/DDL/ORM, Git e grafo de impacto | Não extrai intenção de negócio nem projeta UX |
| **Reengenharia e Paridade** | **CodeSteer Reforge v2** | Extrai regras e banco As-Is, projeta arquitetura, modelo de dados alvo e *Modern Task-First UX*, valida protótipo multi-view, executa os 2 juízes *read-only*, fecha as 8 Invariantes e compila o **Full-Application Bundle** em Python | Não impõe um harness/LLM específico nem escreve o código de produção da aplicação alvo |
| **Entrega de Código** | **Qualquer Harness, IDE Agêntica, Modelo LLM ou Equipe Humana** | Lê `HANDOFF.md` + `app-manifest.yaml` + `blueprint/` + `slices/execution-plan.yaml`, constrói `000-foundation` e cada fatia `001..NNN` em sequência (ou em paralelo onde o DAG permitir) e valida os testes de paridade | Não precisa voltar ao Reforge a cada fatia nem refazer arqueologia do legado |

---

## 2. Compilação *Zero-Pause* (`codesteer-reforge export`)

Aprovado o **Gate 2** (protótipo validado, 8 Invariantes fechadas e 2 juízes sem `BLOCK`), execute **um único comando**:

```bash
# Padrão v2 (Zero-Pause): compila o Blueprint Global + schema.sql + 000-foundation..NNN de uma só vez
codesteer-reforge export --repo /caminho/do/legado --target /caminho/do/novo-sistema

# Diretório customizado para qualquer convenção do repositório alvo
codesteer-reforge export --repo /caminho/do/legado --target /caminho/do/novo-sistema --output-dir docs/reforge-handoff

# Layout opcional compatível com convenção .memory-bank/ (specs/<000-foundation..NNN>/)
codesteer-reforge export --repo /caminho/do/legado --target /caminho/do/novo-sistema --format memory-bank

# Filtro opcional: exportar apenas uma fatia específica mantendo o Blueprint Global
codesteer-reforge export --repo /caminho/do/legado --target /caminho/do/novo-sistema --slice 001-order-release
```

### Por que o compilador é 100% Python determinístico (sem `slice-packager` LLM)
1. **Zero truncamento e zero alucinação:** `codesteer_reforge/slice_exporter.py` gera `schema.sql`, `db-delta.sql`, `data-dictionary.md`, `data-lineage.md`, `execution-plan.yaml`, `rule-subset.yaml`, `acceptance.feature` e `characterization-cases.yaml` por filtragem e ordenação topológica exatas a partir dos artefatos validados pelo `ledger_check.py`.
2. **Zero duplicação inline em `SLICE.md`:** na v2, cada `SLICE.md` é um guia enxuto que descreve objetivo, escopo, regras, guardas de estado, tabelas sob posse e links relativos para os arquivos estruturados (`rule-subset.yaml`, `db-delta.sql`, `contracts/*`, `acceptance.feature`, `characterization-cases.yaml`, `../../blueprint/...`), evitando repetir centenas de linhas de YAML/OpenAPI/Gherkin dentro de Markdown e economizando janela de contexto do harness implementador.
3. **Eliminação do loop serial bloqueante do `Gate 3`:** assim que o bundle completo é exportado sem `--slice`, `slice_exporter.py` registra o evento `bundle_exported` em `trace.jsonl` e conclui automaticamente `state.json` para `completed`. O comando `codesteer-reforge gate gate_3 --slice <id>` permanece disponível apenas como **registro opcional pós-handoff** caso o time deseje auditar entregas no repositório legado.

---

## 3. Árvore Completa do Pacote Exportado (`reforge-handoff/`)

```text
<projeto-alvo>/reforge-handoff/               # ou .memory-bank/ com --format memory-bank
├── HANDOFF.md                                # Guia mestre executivo: ordem de leitura, DAG e critérios de aceite
├── app-manifest.yaml                         # Manifesto estruturado da aplicação (stack, contagens, grafo e índices)
├── constitution.md                           # Cláusulas invioláveis (merge idempotente por marcadores HTML)
├── adrs/                                     # Divergências intencionais divididas por DIV-NNN sem duplicação
│   └── ADR-reforge-DIV-001-*.md
├── blueprint/                                # Verdade global única da aplicação (nunca duplicada por fatia)
│   ├── system-architecture.md                # Arquitetura alvo, Bounded Contexts e stack
│   ├── database/
│   │   ├── schema.sql                        # DDL SQL executável completo gerado de target-data-model.yaml
│   │   ├── data-dictionary.md                # Dicionário de dados completo em Markdown
│   │   ├── data-lineage.md                   # Mapa completo de linhagem coluna-a-coluna (As-Is -> To-Be)
│   │   └── seed-data.yaml                    # Opcional: dados iniciais/domínio (seed_datasets)
│   ├── ux/
│   │   ├── DESIGN.md                         # Tokens semânticos, tipografia, WCAG AA e anti-slop
│   │   ├── navigation-and-shell.md           # App Shell, perfil UX, mapa de rotas multi-view e atalhos opt-in
│   │   └── prototype/                        # Cópia única do protótipo multi-view validado no Gate 2
│   │       ├── index.html
│   │       ├── tokens.css
│   │       ├── components.css
│   │       ├── app_shell.js
│   │       └── app.js
│   └── shared-contracts/
│       ├── auth-rbac.yaml                    # Matriz global de papéis e permissões
│       ├── domain-errors.yaml                # Catálogo consolidado de códigos ERR_*
│       └── events.schema.json                # Contratos de eventos de domínio
└── slices/                                   # (ou specs/ quando --format memory-bank)
    ├── execution-plan.yaml                   # Ordem topológica do DAG completo (000-foundation..NNN)
    ├── 000-foundation/                       # Fundação: schema/migrations base, auth/RBAC, App Shell, design tokens
    │   ├── SLICE.md                          # Guia enxuto da fatia (sem duplicação inline)
    │   ├── manifest.yaml                     # Metadados, dependências, artefatos e blueprint_refs
    │   ├── rule-subset.yaml                  # Regras, vereditos, cálculos e state_guards da fatia
    │   ├── db-delta.sql                      # DDL filtrado para owned_tables da fatia
    │   ├── contracts/                        # Contratos específicos da fatia (quando aplicável)
    │   ├── acceptance.feature                # Cenários Gherkin filtrados para a fatia
    │   └── characterization-cases.yaml       # Casos de caracterização filtrados para a fatia
    ├── 001-<slug>/
    │   ├── SLICE.md
    │   ├── manifest.yaml
    │   ├── rule-subset.yaml
    │   ├── db-delta.sql
    │   ├── contracts/
    │   ├── acceptance.feature
    │   └── characterization-cases.yaml
    └── NNN-<slug>/
        └── ...
```

> **Compatibilidade `--format memory-bank`:** quando `--format memory-bank` é escolhido, o diretório raiz padrão passa a ser `.memory-bank/`, a pasta de fatias chama-se `specs/` (em vez de `slices/`) e cada fatia recebe também um alias curto `HANDOFF.md` apontando para `SLICE.md` e `../../HANDOFF.md`.

---

## 4. Tabela de Origem → Destino no Export

| Origem em `.reforge/` | Destino no Formato `generic` (padrão) | Destino no Formato `memory-bank` | Papel para o Harness / Equipe |
| --- | --- | --- | --- |
| *(Compilado)* | `reforge-handoff/HANDOFF.md` | `.memory-bank/HANDOFF.md` | Ponto de entrada único com guia executivo e ordem de construção da aplicação |
| *(Compilado)* | `reforge-handoff/app-manifest.yaml` | `.memory-bank/app-manifest.yaml` | Metadados legíveis por máquina (`target_stack`, `counts`, `execution_graph`, `slices`, `artifacts`) |
| `handoff/constitution-patch.md` *(ou gerado)* | `reforge-handoff/constitution.md` | `.memory-bank/constitution.md` | Invariantes globais (merge idempotente por marcadores HTML, isolado por `--module`) |
| `reimagine/intended-divergence-log.md` | `reforge-handoff/adrs/ADR-reforge-*.md` | `.memory-bank/adrs/ADR-reforge-*.md` | Split determinístico por `DIV-NNN` evitando reversões acidentais |
| `reimagine/target-architecture.md` | `reforge-handoff/blueprint/system-architecture.md` | `.memory-bank/blueprint/system-architecture.md` | Arquitetura global, fronteiras de módulos e decisões de stack |
| `reimagine/target-data-model.yaml` | `reforge-handoff/blueprint/database/{schema.sql,data-dictionary.md,data-lineage.md,seed-data.yaml}` | `.memory-bank/blueprint/database/...` | DDL executável completo, dicionário de dados e linhagem 100% As-Is → To-Be |
| `reimagine/DESIGN.md`, `ux-consolidation-map.yaml`, `prototype/` | `reforge-handoff/blueprint/ux/{DESIGN.md,navigation-and-shell.md,prototype/}` | `.memory-bank/blueprint/ux/...` | Sistema visual, arquitetura de navegação e protótipo multi-view único global |
| `reimagine/contracts/` *(ou compilado)* | `reforge-handoff/blueprint/shared-contracts/{auth-rbac.yaml,domain-errors.yaml,events.schema.json}` | `.memory-bank/blueprint/shared-contracts/...` | Contratos transversais de segurança, erros e eventos |
| `reimagine/thin-slices.yaml` | `reforge-handoff/slices/execution-plan.yaml` | `.memory-bank/specs/execution-plan.yaml` | DAG ordenado topologicamente com todas as fatias (`000-foundation..NNN`) |
| `thin-slices.yaml` + `rule-ledger` + `rule-decisions` + `target-data-model` + `parity-*` | `reforge-handoff/slices/<id>/{SLICE.md,manifest.yaml,rule-subset.yaml,db-delta.sql,contracts/,acceptance.feature,characterization-cases.yaml}` | `.memory-bank/specs/<id>/...` (+ alias `HANDOFF.md`) | Especificação cirúrgica e executável de cada fatia sem duplicação inline |

---

## 5. Fluxo Operacional Ponta a Ponta (Qualquer Harness ou Equipe)

1. **No repositório legado (Reforge v2):**
   - Execute `init`, `extract-data --write`, Fase 1 (`legacy-excavator` + `context-interviewer`) e aprove o **Gate 1**.
   - Execute Fase 2 (`system-architect` + `ux-reimaginer`), valide `prototype-check --strict` e `klm`, rode os 2 juízes *read-only* (`record-judgement`) e `parity-architect`, confirme `check --phase all` (8 Invariantes), navegue no protótipo via `preview` e aprove o **Gate 2**.
2. **Compilar e exportar toda a aplicação de uma vez (*Zero-Pause*):**
   ```bash
   codesteer-reforge export --repo /caminho/do/legado --target /caminho/do/novo-sistema
   ```
3. **No projeto alvo (com qualquer harness, IDE agêntica, modelo LLM ou equipe humana):**
   ```text
   Leia reforge-handoff/HANDOFF.md, reforge-handoff/constitution.md, reforge-handoff/app-manifest.yaml e reforge-handoff/blueprint/ (incluindo blueprint/database/schema.sql e blueprint/ux/).
   Siga a ordem de reforge-handoff/slices/execution-plan.yaml começando por 000-foundation até a última fatia.
   Para cada fatia, leia slices/<id>/SLICE.md e os arquivos referenciados em manifest.yaml, aplique state_guards autoritativos no domínio/API, garanta 100% dos cenários de acceptance.feature e characterization-cases.yaml verdes e nunca reverta divergências de adrs/.
   ```
4. **Registro pós-handoff opcional (`gate_3`):**
   - Não bloqueia a implementação entre fatias. Se o time quiser registrar auditoria de entrega no repositório legado, pode opcionalmente rodar:
     ```bash
     codesteer-reforge gate gate_3 --repo /caminho/do/legado --slice 001-order-release --approved-by "<revisor>"
     ```

---

## 6. Suporte a Projetos Grandes (Multi-Módulo)

Quando múltiplos módulos de um monolito legado (`--module faturamento`, `--module estoque`) exportam seus bundles para o **mesmo repositório alvo**:
- `constitution.md` utiliza marcadores HTML isolados por módulo (`<!-- codesteer-reforge:<module>:start -->` … `<!-- codesteer-reforge:<module>:end -->`), realizando merge 100% idempotente sem sobrescrever outros módulos nem regras próprias do projeto alvo;
- ADRs são prefixados por módulo (`ADR-reforge-<module>-DIV-NNN-*.md`), eliminando colisões de nomes;
- Recomenda-se usar `--output-dir reforge-handoff/<module>` (ou manter o mesmo diretório quando os slugs de fatia forem disjuntos) para manter cada módulo claramente organizado.
