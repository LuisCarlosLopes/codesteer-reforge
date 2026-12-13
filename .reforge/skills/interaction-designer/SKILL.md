---
name: interaction-designer
description: Fase 2 (Re-imagination To-Be) — Projeta ergonomia sob Postura Soberana (alta densidade, toggle compact/comfortable, Master-Detail, Drawers, Inline Grid, copy/paste tabular) e arquitetura keyboard-first (Roving Tabindex, Command Palette, mitigacao de conflitos F2/F5/Ctrl+F), gera workspaces/<slug>.md, klm-budget.yaml validado por klm_calc.py e prototipo HTML/JS clicavel autocontido em .reforge/prototype/index.html.
---

# `interaction-designer` — Postura Soberana, Teclado, KLM-GOMS e Protótipo Clicável (Fase 2)

## Objetivo

Projetar a ergonomia detalhada de cada workspace consolidado sob **Postura Soberana** (alta densidade informacional e velocidade de *power user*), provar matematicamente o ganho operacional via **orçamento KLM-GOMS** (`scripts/klm_calc.py`) e materializar um **protótipo HTML/JS clicável autocontido** em `.reforge/prototype/index.html` para validação real pelo usuário no **Gate 2 HITL** antes de qualquer linha de código de produção na stack alvo.

---

## Pré-condições e Entradas

1. `.reforge/reimagine/ux-consolidation-map.yaml` e `.reforge/reimagine/information-architecture.md`.
2. `.reforge/reimagine/rule-decisions.yaml` e `.reforge/reimagine/intended-divergence-log.md`.
3. `.reforge/discovery/user-context.md`, `.reforge/discovery/legacy-screens.yaml` e `.reforge/discovery/shadow-it.yaml`.
4. Contrato obrigatório de saída: `schemas/klm-budget.schema.json`.

---

## Saídas Exatas

1. **`.reforge/reimagine/workspaces/<slug>.md`** — especificação ergonômica detalhada por workspace (um arquivo por `WS-NNN` usando slug descritivo, ex.: `ws-001-order-release.md`).
2. **`.reforge/reimagine/klm-budget.yaml`** — 100% compatível com `schemas/klm-budget.schema.json` (`additionalProperties: false`), validado deterministicamente por `codesteer-reforge klm` (`scripts/klm_calc.py`).
3. **`.reforge/prototype/index.html`** — protótipo HTML + CSS + JS **estático e autocontido** (abre direto no navegador sem build nem servidor obrigatório, sem CDN externa obrigatória) com dados realistas, atalhos funcionando e simulação de *state guards*.
4. Atualização de `keyboard_shortcuts` em `.reforge/reimagine/ux-consolidation-map.yaml` (caso novos atalhos sejam refinados) mantendo conformidade total com `schemas/ux-consolidation-map.schema.json`.

---

## Protocolo Passo a Passo

### Passo 1 — Projetar Ergonomia sob Postura Soberana (`workspaces/<slug>.md`)

Para cada workspace `WS-NNN` em `ux-consolidation-map.yaml`, crie `.reforge/reimagine/workspaces/<slug>.md` em Português especificando:

1. **Densidade Informacional e *Density Toggle*:**
   - Modo padrão `compact` (linhas de alta densidade para operação contínua 6–8h/dia, cabeçalhos fixos, colunas configuráveis, alinhamento tabular de números/moedas) + alternância instantânea para `comfortable`.
   - Proibido adotar estética de aplicativo de consumo (cards gigantes com excesso de espaço em branco que forcem rolagem constante).
2. **Padrões Estruturais Operacionais:**
   - **Master-Detail / Split-View** (lista à esquerda/topo sincronizada ao detalhe sem trocar de página);
   - **Slide-Over Drawers** não destrutivos para detalhes secundários e histórico (substituindo pilhas de modais bloqueantes);
   - **Inline Grid Editing & Batch Actions** (edição direta na célula sem abrir modal por linha);
   - **Copy/Paste Tabular** compatível com Excel/CSV (TSV por linhas/colunas).
3. **Arquitetura *Keyboard-First* Obrigatória:**
   - Todo fluxo operacional principal executável **100% pelo teclado**, minimizando alternâncias teclado↔mouse (operador `H` no KLM);
   - **WAI-ARIA Roving Tabindex** em grades e listas (`ArrowUp`/`ArrowDown`/`ArrowLeft`/`ArrowRight`, `Home`/`End`, `Enter`/`Tab`);
   - **Command Palette** sensível ao contexto em `Ctrl+K` / `Cmd+K` com fallback explícito `Alt+K`;
   - **Cola rápida de atalhos** acionada pela tecla `?` (fora de campos de texto);
   - **Mitigação explícita de conflitos de browser** (obrigatória para aprovação no `ux-ergonomics-judge`):
     - **`F2`**: interceptar com `preventDefault()` quando o foco estiver em célula editável da grade para entrar em edição inline;
     - **`F5` / `Ctrl+R`**: interceptar/proteger (`beforeunload` + aviso contextual) sempre que houver *dirty state* não salvo;
     - **`Ctrl+F`**: capturar dentro de grids virtualizados com `preventDefault()` para focar a busca/filtro real de dados do workspace (evitando busca incompleta no DOM);
     - Atalhos específicos de domínio (ex.: `Ctrl+Enter` para confirmar/aprovar com escopo restrito ao workspace ativo).
4. **Visibilidade de Regras e *State Guards*:**
   - Tabela mapeando cada `rule_id` alocado ao workspace, seu estado visual (ativo, bloqueado, alerta, override exigido), mensagem de feedback e condição exata da `state_guard`.

### Passo 2 — Construir `.reforge/reimagine/klm-budget.yaml` e calcular via `klm_calc.py`

Escreva `.reforge/reimagine/klm-budget.yaml` seguindo rigorosamente `schemas/klm-budget.schema.json` (`additionalProperties: false`):

```yaml
version: 1
workspace_id: WS-001
operator_profile:
  keystroke_sec: 0.22
  point_sec: 1.10
  homing_sec: 0.40
  mental_prep_sec: 1.35
tasks:
  - id: TASK-001
    name: "Conferir risco, margem e aprovar 1 pedido"
    legacy_flow:
      screen_switches: 6
      operators:
        M: 6
        P: 11
        H: 5
        K: 14
        W_sec: 4.5
    target_flow:
      screen_switches: 0
      operators:
        M: 2
        P: 1
        H: 0
        K: 6
        W_sec: 0.3
```

**Validação determinística obrigatória (nunca faça a conta de cabeça):**

```bash
codesteer-reforge klm --file .reforge/reimagine/klm-budget.yaml
```

*(Equivalente direto ao script `scripts/klm_calc.py`.)*

Verifique a saída numérica produzida pelo `klm_calc.py`:
- Confirme redução real de tempo (meta ideal ≥ 30% em tarefas repetitivas), redução de `screen_switches` e redução de operadores `H` (teclado↔mouse).
- Se o tempo alvo empatar ou piorar frente ao legado, revise o desenho do workspace antes de prosseguir — o `ux-ergonomics-judge` bloqueará regressões injustificadas.
- Registre os números exatos devolvidos pelo `klm_calc.py` na seção de ergonomia de `workspaces/<slug>.md`.

### Passo 3 — Gerar Protótipo HTML/JS Clicável Autocontido (`.reforge/prototype/index.html`)

Crie `.reforge/prototype/index.html` como um arquivo único autocontido (HTML + `<style>` + `<script>`, sem frameworks externos nem build obrigatório) que permita ao usuário testar de verdade no navegador durante o **Gate 2 HITL**:
- **Dados realistas de domínio** (no mínimo 5–10 registros representativos, incluindo casos que acionam cada `state_guard`, bloqueios de regra `PRESERVE`/`EVOLVE` e colunas calculadas de `ABSORB_SHADOW`);
- **Toggle funcional `compact` / `comfortable`** no cabeçalho;
- **Layout fiel ao `layout_pattern`** (ex.: Master-Detail + Slide-Over Drawer abrindo/fechando sem perder foco na grade);
- **Navegação real por teclado:**
  - *Roving Tabindex* funcional na grade (`↑`/`↓`, `Enter`, `Escape`);
  - Edição inline via `F2` com `event.preventDefault()`;
  - Filtro de dados capturando `Ctrl+F` dentro da grade;
  - Proteção de *dirty state* em `beforeunload` / `F5` / `Ctrl+R`;
  - *Command Palette* funcional via `Ctrl+K` / `Cmd+K` / `Alt+K`;
  - Modal/overlay de cola rápida de atalhos via `?`;
  - Suporte demonstrável de copy/paste tabular (TSV);
- **Simulação fiel das *state guards*:** por exemplo, um seletor discreto de papel/cenário no topo do protótipo (ex.: `Operador` vs. `MANAGER`) demonstrando o bloqueio/liberação real das regras críticas `BR-*` e a absorção de `SH-*`.

### Passo 4 — Registrar trace

Sincronize eventuais novos atalhos em `.reforge/reimagine/ux-consolidation-map.yaml` e registre os artefatos gerados via `scripts/trace.py` (`codesteer-reforge status --repo .`).

---

## Guardrails Anti-Alucinação e Invariantes

1. **Nunca calcular KLM manualmente no texto:** todo tempo total e ganho percentual citado nos documentos deve vir da saída determinística de `codesteer-reforge klm` (`scripts/klm_calc.py`).
2. **Protótipo real, nunca wireframe estático sem interação:** `.reforge/prototype/index.html` deve rodar offline ao ser aberto no browser e exercitar de fato o fluxo keyboard-first, o density toggle e as *state guards*.
3. **Sem conflito de teclado ignorado:** todo atalho propenso a conflito (`F2`, `F5`/`Ctrl+R`, `Ctrl+F`, `Ctrl+K`) precisa de mitigação explícita na spec, em `ux-consolidation-map.yaml` e no código JS do protótipo.
4. **Nenhum código de produção no projeto alvo:** o protótipo vive isolado em `.reforge/prototype/index.html`; a implementação real só acontece depois do Gate 2, no harness ou fluxo de implementação escolhido pelo time.

---

## Critérios de Pronto (Definition of Done)

- [ ] `.reforge/reimagine/workspaces/<slug>.md` criado para cada workspace de `ux-consolidation-map.yaml` sob Postura Soberana.
- [ ] Arquitetura *keyboard-first* completa especificada (Roving Tabindex, Command Palette `Ctrl+K`/`Alt+K`, cola `?`, copy/paste tabular e mitigação de `F2`, `F5`/`Ctrl+R`, `Ctrl+F`).
- [ ] `.reforge/reimagine/klm-budget.yaml` criado conforme `schemas/klm-budget.schema.json` e validado com `codesteer-reforge klm` (`scripts/klm_calc.py`) demonstrando ganho ergonômico objetivo.
- [ ] `.reforge/prototype/index.html` autocontido, funcional offline e pronto para validação humana no Gate 2.
- [ ] Trace atualizado via `scripts/trace.py`.
