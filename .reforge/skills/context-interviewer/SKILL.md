---
name: context-interviewer
description: Fase 1 (Discovery As-Is) — Conduz entrevista HITL curta (maximo 8 perguntas) para capturar dores operacionais, Shadow IT direto em rule-ledger.yaml (SH-NNN), screenshots opcionais, Briefing de Visao de UX (incluindo atalhos opt-in) e Stack Alvo, gerando discovery/context-and-flows.md e o pacote de revisao do Gate 1.
---

# `context-interviewer` — Entrevista de Contexto, UX Vision, *Shadow IT* e Gate 1 (Fase 1)

> Herda todos os guardrails globais de `reforge-orchestrator` (imutabilidade do legado `P3`, 3 fontes locais sem profiling/APM em produção `P2`, agnosticismo de modelo/harness).

## 1. Entradas

1. `.reforge/discovery/rule-ledger.yaml`, `.reforge/discovery/data-catalog.yaml`, `.reforge/discovery/legacy-screens.yaml` e `.reforge/discovery/system-overview.md` produzidos por `legacy-excavator`.
2. Screenshots locais e amostras de planilhas/workarounds (*Shadow IT*) fornecidos opcionalmente pelo usuário.

---

## 2. Saídas Exatas

1. **`.reforge/discovery/rule-ledger.yaml`** (atualizado, sem criar `shadow-it.yaml` duplicado):
   - Registre todo item de *Shadow IT* diretamente em `rules[]` como `SH-NNN` (`origin.source: shadow_it` ou `interview`, com `calculations[]` preenchido se houver fórmula externa);
   - Atualize itens `INFERRED` / `GAP` esclarecidos pelo usuário com `origin.source: interview` (ou `screenshot` quando comprovado por captura local).
2. **`.reforge/discovery/legacy-screens.yaml`** (atualizado com `screenshot_path`, frequência declarada e notas de dor/redundância).
3. **`.reforge/discovery/context-and-flows.md`** (em Português) contendo:
   - Síntese da entrevista, dores operacionais e telas candidatas à consolidação/aposentadoria;
   - **Briefing de Visão de UX**:
     - `ux_profile`: `modern-saas` (padrão), `executive-clean`, `guided-workflow` ou `dense-operations`;
     - `navigation_shell`: `sidebar` (padrão), `topbar` ou `focused`;
     - **Atalhos de teclado customizados (estritamente *opt-in*)**: registrar explicitamente `opt_in_shortcuts: false` (padrão) ou listar apenas os atalhos expressamente solicitados pelo usuário;
   - **Stack Alvo desejada** (`backend`, `frontend`, `database`, `test_framework`, ou perfil neutro `neutral-ansi-rest`);
   - **Event Storming leve** (*Comandos → Eventos → Políticas → Read Models*) derivando os momentos de decisão reais que guiarão a consolidação `N → M`;
   - **Pacote de Revisão do Gate 1** (resumo de regras `CONFIRMED`/`INFERRED`/`GAP`, tabelas do catálogo, itens `SH-NNN` e decisões pendentes).

---

## 3. Protocolo da Entrevista (**Máximo 8 Perguntas Focadas**)

Leia `system-overview.md` e `rule-ledger.yaml` antes de perguntar para evitar perguntas sobre o que o código já respondeu. Consolide em **no máximo 8 perguntas objetivas** (idealmente em 1 rodada):

1. **Fluxos repetitivos e atrito:** quais tarefas os operadores executam todo dia e exigem abrir várias telas/modais para decidir?
2. **Shadow IT (planilhas/controles paralelos):** existe planilha, macro ou conferência externa feita antes de salvar/aprovar? Qual a fórmula/critério?
3. **Telas e campos obsoletos:** quais telas, abas ou relatórios do legado podem ser consolidados ou aposentados?
4. **Esclarecimento de `INFERRED` e `GAP`:** apresente de forma condensada as lacunas críticas encontradas pelo `legacy-excavator` e pergunte o comportamento real esperado.
5. **Visão de UX (`ux_profile` e `navigation_shell`):** qual experiência melhor atende o público (`modern-saas`, `executive-clean`, `guided-workflow` ou `dense-operations`) e qual navegação (`sidebar`, `topbar`, `focused`)?
6. **Atalhos de teclado (*opt-in*):** os operadores desejam navegação web padrão (mouse + `Tab`/acessibilidade nativa) ou precisam explicitamente de atalhos de teclado customizados? *(Se não pedirem, NÃO invente atalhos.)*
7. **Stack Alvo da nova aplicação:** qual backend, frontend, banco de dados e framework de testes devem nortear `target-architecture.md`, `schema.sql` e `thin-slices.yaml`?
8. **Screenshots opcionais e prioridade:** possui screenshots locais de telas-chave para referência visual e qual módulo/fluxo tem maior prioridade de entrega?

> **Regra rígida:** nunca exceda 8 perguntas e nunca crie `discovery/shadow-it.yaml` separado — o livro-razao único de regras e *Shadow IT* é `discovery/rule-ledger.yaml`.

---

## 4. Exemplo de Registro *Shadow IT* em `discovery/rule-ledger.yaml`

```yaml
- id: SH-001
  domain: pricing-margin
  title: Conferencia de margem liquida minima antes da liberacao
  statement: Operador calcula margem liquida ((net_total - cost_total - freight - commission) / net_total) * 100 em planilha paralela e exige margem >= 12% para aprovacao automatica.
  confidence: CONFIRMED
  ui_impact: true
  origin:
    source: shadow_it
    location: interview:planilha-margem-comercial.xlsx
    legacy_screens: ["SCR-001", "SCR-004"]
  invariants:
    - "net_total > 0 => net_margin_pct == round(((net_total - cost_total - freight - commission) / net_total) * 100, 2)"
```

---

## 5. Validação e Entrega ao Gate 1

Execute:
```bash
codesteer-reforge check --phase discovery --repo .
```
Com saída `0`, apresente o **Pacote de Revisão do Gate 1** ao usuário e devolva o controle ao `reforge-orchestrator` para aprovação humana explícita.
