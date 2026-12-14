---
name: ux-consolidator
description: Fase 2 (Re-imagination To-Be) — Aplica OOUX (processo ORCA) sobre os Read Models para consolidar N telas legadas em M workspaces orientados a objeto/decisao (proibida copia 1:1), gerando ux-consolidation-map.yaml conforme schema com alocacao fechada e state_guard explicito, e information-architecture.md.
---

# `ux-consolidator` — Consolidação de Telas via OOUX / ORCA (Fase 2)

## Objetivo

Reimaginar a arquitetura de informação do sistema legado aplicando **OOUX (*Object-Oriented UX* — método ORCA)** sobre os *Read Models* de decisão da Fase 1, fundindo **`N` telas fragmentadas em `M` workspaces modernos (`M << N`)** com **rastreabilidade matemática fechada** de todas as regras com impacto visual e **guardas explícitas de estado (`state_guard`)** para impedir estados ilegais após a remoção de sequências modais antigas.

---

## Pré-condições e Entradas

1. `.reforge/discovery/decision-flows.md` (*Read Models*, Comandos e Eventos) e `.reforge/discovery/invariants.yaml`.
2. `.reforge/discovery/legacy-screens.yaml` e `.reforge/discovery/rule-ledger.yaml`.
3. `.reforge/reimagine/rule-decisions.yaml` e `.reforge/reimagine/intended-divergence-log.md` (gerados pelo `value-curator`).
4. Contrato obrigatório de saída: `schemas/ux-consolidation-map.schema.json`.

> **Princípio Inviolável (P4 / ADR-004):** é **expressamente proibido** traduzir telas legadas em proporção `1:1` de forma mecânica (*Verb-Driven CRUD*). Qualquer caso excepcional em que uma tela permaneça isolada deve ser justificado por independência real de *Object Hub* e *Read Model*.

---

## Saídas Exatas

1. **`.reforge/reimagine/ux-consolidation-map.yaml`** — 100% compatível com `schemas/ux-consolidation-map.schema.json` (`additionalProperties: false`), garantindo alocação fechada de **100%** das regras `PRESERVE`, `EVOLVE` e `ABSORB_SHADOW` com `ui_impact: true`.
2. **`.reforge/reimagine/information-architecture.md`** — especificação em Português contendo a matriz **ORCA**, mapa de *Object Hubs*, árvore de navegação simplificada, justificativa de consolidação `N → M`, estratégia de *Progressive Disclosure* e absorção de *Shadow IT*.
3. Registro de conclusão no `scripts/trace.py`.

---

## Protocolo Passo a Passo

### Passo 1 — Aplicar o Método ORCA (OOUX) sobre os *Read Models*

Para cada *Read Model* de decisão em `decision-flows.md`:
1. **O — *Objects* (Objetos centrais / *Object Hubs*):** identifique os agregados reais do domínio ao redor dos quais o operador trabalha (ex.: `Order`, `Customer`, `Invoice`), em vez de listas de verbos/menus CRUD.
2. **R — *Relationships* (Relacionamentos no mesmo contexto):** mapeie os objetos relacionados que hoje obrigavam o usuário a abrir outras janelas (ex.: `Order` ↔ `CustomerCredit`, `OverdueTitles`, `OrderItems`, `MarginBreakdown`) e conecte-os via painéis laterais, abas sincronizadas ou *Slide-Over Drawers*.
3. **C — *Calls-to-Action* (Comandos contextuais):** traduza os Comandos do *Event Storming* em ações diretas com atalho de teclado no workspace (ex.: `Aprovar`, `Rejeitar`, `Editar Desconto Inline`).
4. **A — *Attributes* (Atributos com hierarquia de decisão):** separe rigorosamente:
   - **Camada primária (sempre visível):** dados críticos para a decisão imediata e indicadores de risco/margem (incluindo colunas absorvidas de *Shadow IT*);
   - **Revelação progressiva (*Progressive Disclosure*):** campos secundários, logs de auditoria e históricos colocados em *Slide-Over Drawers* ou seções recolhíveis.

### Passo 2 — Escolher Padrões Estruturais e Modo de Superfície (`surface_mode`)

Para cada workspace `WS-NNN`:
1. Classifique o **`surface_mode`** adequado ao uso real (padrão: **`operate`**):
   - `operate` *(padrão)*: ferramenta operacional/backoffice usada repetidamente → **Postura Soberana** obrigatória (alta densidade `compact` + `comfortable`, *keyboard-first*).
   - `read`: consulta/documentação/relatórios extensos → hierarquia de leitura e escaneabilidade.
   - `persuade`: portal externo/landing/conversão → clareza de proposta e ação guiada.
   - `experience`: vitrine/catálogo visual/experiência imersiva.
2. Selecione o padrão estrutural compatível:
   - `master-detail-with-risk-drawer` (lista densa + painel operacional completo + drawer de detalhes/risco);
   - `inline-grid-workspace` (grade editável inline com ações em lote, eliminando modais de edição por linha);
   - `split-view-object-hub` (navegação contextual entre objetos relacionados sem perder o registro ativo).

### Passo 3 — Fechar 100% da Alocação de Regras e Definir `state_guard`

Cruze `.reforge/discovery/rule-ledger.yaml` com `.reforge/reimagine/rule-decisions.yaml`:
1. Liste **todas** as regras cujo `verdict` seja `PRESERVE`, `EVOLVE` ou `ABSORB_SHADOW` e que tenham `ui_impact: true`.
2. Aloque **100%** delas em `rule_allocation[]` de pelo menos um workspace `WS-NNN`, especificando:
   - `rule_id`: ID exato (`BR-*` ou `SH-*`);
   - `target_surface`: componente ou superfície exata no workspace (ex.: `WS-001.RiskPanel + ApproveCommand`, `WS-001.MarginBreakdownColumn`);
   - `state_guard`: guarda explícita de estado ou permissão que **impede transições ilegais** — dando atenção máxima às regras marcadas com `modal_sequence_dependency: true` em `invariants.yaml` (se antes o legado só impedia o clique porque o botão ficava na Tela 5 após passar pela Tela 3, agora a guarda precisa ser explícita na UI e no domínio).
3. Verifique também que todo item `SH-*` com veredito `ABSORB_SHADOW` conste em `absorbs_shadow_it` do workspace correspondente.

### Passo 4 — Escrever `.reforge/reimagine/ux-consolidation-map.yaml` (aderência estrita ao schema)

Siga **exatamente** `schemas/ux-consolidation-map.schema.json` (`additionalProperties: false`):

```yaml
version: 1
workspaces:
  - id: WS-001
    name: "Workspace de Liberacao de Pedidos"
    primary_object: "Order"
    replaces_legacy_screens: ["SCR-001", "SCR-002", "SCR-003", "SCR-004", "SCR-005", "SCR-006"]
    absorbs_shadow_it: ["SH-001"]
    layout_pattern: "master-detail-with-risk-drawer"
    surface_mode: "operate"
    design_system_ref: "reimagine/DESIGN.md"
    density_modes: ["compact", "comfortable"]
    keyboard_shortcuts:
      - key: "F2"
        action: "inline_edit_discount"
        browser_conflict_mitigation: "preventDefault dentro da celula da grade"
      - key: "Ctrl+Enter"
        action: "approve_order"
        browser_conflict_mitigation: "escopo restrito ao workspace ativo"
    rule_allocation:
      - rule_id: BR-001
        target_surface: "WS-001.RiskPanel + ApproveCommand"
        state_guard: "Botao/Atalho Ctrl+Enter exige role MANAGER se total > available_credit"
      - rule_id: BR-002
        target_surface: "WS-001.OverdueBadge + RiskPanel"
        state_guard: "Bloqueia comando Aprovar sem justificativa financeira quando max_overdue_days > 15"
      - rule_id: SH-001
        target_surface: "WS-001.MarginBreakdownColumn"
        state_guard: "Calculo read-only em tempo real a partir dos custos da linha"
```

*(Observação: os `keyboard_shortcuts` e o `surface_mode` definidos aqui formam o contrato inicial que o `interaction-designer` detalhará em `reimagine/DESIGN.md`, `workspaces/*.md` e no protótipo clicável.)*

### Passo 5 — Escrever `.reforge/reimagine/information-architecture.md`

Documente em Português:
1. **Resumo de Consolidação (`N` telas → `M` workspaces)** com tabela comparativa Antes vs. Depois;
2. **Matriz ORCA** (*Objects*, *Relationships*, *Calls-to-Action*, *Attributes*: Primários vs. *Progressive Disclosure*);
3. **Diagrama Mermaid** (`flowchart TB`) da nova navegação centrada em *Object Hubs*;
4. **Matriz de Proteção contra Estados Ilegais** mapeando cada dependência modal antiga para sua nova `state_guard` (preparando evidência clara para o `chesterton-sentinel`).

### Passo 6 — Registrar trace e preparar mão-de-obra para `interaction-designer`

Atualize `.reforge/trace.jsonl` / `.reforge/state.json` via `scripts/trace.py` e verifique integridade preliminar da alocação de regras antes de acionar o `interaction-designer`.

---

## Guardrails Anti-Alucinação e Invariantes

1. **Proibição de tradução 1:1 cega:** nunca crie um workspace por tabela do banco nem replique pilhas de modais de confirmação (`RETIRE`) do legado.
2. **Fechamento 100% de regras visuais:** se uma única regra `PRESERVE`/`EVOLVE`/`ABSORB_SHADOW` com `ui_impact: true` ficar fora de `rule_allocation`, o `scripts/ledger_check.py` **bloqueará** a Fase 2.
3. **Zero regra `RETIRE` alocada como requisito ativo:** não reintroduza em `rule_allocation` comportamentos explicitamente aposentados no `rule-decisions.yaml`.
4. **Conformidade estrita de schema:** `id` no formato `WS-NNN`, `density_modes` apenas `compact`/`comfortable`, todos os campos obrigatórios presentes e zero chave extra.

---

## Critérios de Pronto (Definition of Done)

- [ ] Método ORCA (OOUX) aplicado aos *Read Models* sem cópia 1:1 de telas legadas.
- [ ] `.reforge/reimagine/ux-consolidation-map.yaml` gerado e 100% aderente a `schemas/ux-consolidation-map.schema.json`.
- [ ] 100% das regras `PRESERVE`, `EVOLVE` e `ABSORB_SHADOW` com `ui_impact: true` alocadas com `target_surface` e `state_guard` explícitos.
- [ ] Todo item `SH-*` com veredito `ABSORB_SHADOW` listado em `absorbs_shadow_it`.
- [ ] `.reforge/reimagine/information-architecture.md` gerado em Português com matriz ORCA e diagrama de navegação.
- [ ] Trace atualizado via `scripts/trace.py`.
