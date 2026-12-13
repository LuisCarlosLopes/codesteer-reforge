---
name: context-interviewer
description: Fase 1 (Discovery As-Is) — Conduz entrevista estruturada curta (maximo 8 perguntas focadas) sobre dores reais de UX, telas aposentaveis, regras tacitas/GAPs e Shadow IT, cataloga screenshots opcionais e atualiza user-context.md, shadow-it.yaml, legacy-screens.yaml e rule-ledger.yaml (entradas SH-NNN).
---

# `context-interviewer` — Entrevista de Contexto, Screenshots e *Shadow IT* (Fase 1)

## Objetivo

Capturar as duas fontes de verdade humanas e locais que o código-fonte sozinho nunca revela:
1. **Entrevista guiada e *Shadow IT*** — dores reais de operação, gargalos de produtividade, telas redundantes/obsoletas, resolução inicial de itens 🟡 `INFERRED` / 🔴 `GAP` e planilhas/macros/controles paralelos mantidos fora do sistema;
2. **Screenshots opcionais do sistema legado** — evidências visuais fornecidas pelo usuário sobre labels reais, densidade de dados e sequência atual de telas.

---

## Pré-condições e Entradas

1. `.reforge/discovery/modules.md` e `.reforge/discovery/rule-ledger.yaml` gerados por `cartographer` e `rule-excavator`.
2. `.reforge/discovery/legacy-screens.yaml` (rascunho inicial do `adapter_runner.py`, quando existente).
3. Screenshots e/ou exemplos de planilhas *Shadow IT* fornecidos localmente pelo usuário (opcionais).

> **Proibição absoluta:** não peça acesso a banco de dados de produção nem logs/telemetria ao vivo para descobrir "quais telas são usadas". Essa informação vem diretamente desta entrevista e dos artefatos locais.

---

## Saídas Exatas

1. **`.reforge/discovery/user-context.md`** — síntese estruturada das respostas da entrevista (perfis de operador, frequência de uso, dores de UX, atalhos valorizados, telas aposentáveis e esclarecimentos de 🟡/🔴).
2. **`.reforge/discovery/shadow-it.yaml`** — inventário estruturado de planilhas Excel, macros, controles paralelos e workarounds manuais (`SH-001`, `SH-002`, ...).
3. **`.reforge/discovery/legacy-screens.yaml`** — atualizado com catálogo completo de telas (`SCR-001`, `SCR-002`, ...), referência a screenshots locais quando fornecidos, frequência declarada e indicação de dor/redundância.
4. **`.reforge/discovery/rule-ledger.yaml`** — enriquecido com entradas `SH-NNN` (`origin.source: shadow_it` ou `interview`, e eventuais regras observadas em capturas com `origin.source: screenshot`), mantendo 100% de conformidade com `schemas/rule-ledger.schema.json`.

---

## Protocolo Passo a Passo

### Passo 1 — Preparar pauta focada (antes de perguntar)

Leia `.reforge/discovery/rule-ledger.yaml` e `.reforge/discovery/legacy-screens.yaml` para evitar perguntas genéricas sobre o que o código já confirmou. Liste:
- Os itens 🟡 `INFERRED` e 🔴 `GAP` mais críticos;
- As telas com suspeita de fragmentação (várias telas para 1 tarefa) ou baixo uso;
- Cálculos/conferências suspeitos de ocorrerem fora do sistema.

### Passo 2 — Conduzir a Entrevista Estruturada (**Máximo 8 Perguntas Focadas**)

Apresente ao usuário **no máximo 8 perguntas objetivas e numeradas** (idealmente em 1 rodada consolidada, ou 2 rodadas curtas somando ≤ 8 perguntas no total), cobrindo obrigatoriamente os 4 eixos abaixo:

1. **Jornada repetitiva e atrito de UX:** qual tarefa o operador executa dezenas/centenas de vezes por dia e quantas telas/modais precisa abrir para concluí-la?
2. **Postura operacional e teclado:** os operadores são *power users* que usam teclado intensivamente (atalhos `F2`, `Enter`, `Tab`, copiar/colar de Excel)? Quais atalhos ou densidades de tabela não podem ser perdidos?
3. **Shadow IT (planilhas, macros e controles paralelos):** existe alguma planilha Excel, macro, anotação externa ou relatório manual usado em paralelo para tomar decisão antes de clicar em salvar/aprovar? (Se sim, peça a fórmula/critério ou um exemplo anônimo local.)
4. **Telas redundantes ou obsoletas:** quais telas, abas, relatórios ou campos do legado ninguém mais usa ou existem apenas por limitação técnica antiga?
5. **Regras tácitas e exceções operacionais:** existe alguma regra que "todo mundo sabe de cabeça", mas não está clara no código (ex.: alçadas informais, exceções de cliente VIP, ordem obrigatória de conferência)?
6. **Resolução de itens 🟡 `INFERRED` e 🔴 `GAP`:** apresente de forma condensada os principais `INFERRED`/`GAP` encontrados pelo `rule-excavator` (incluindo eventuais `unreadable_binaries`) e pergunte qual é o comportamento real esperado.
7. **Screenshots opcionais do legado:** pergunte se o usuário possui screenshots locais das telas principais para catalogar labels, colunas e fluxos visuais (reforçando que é **opcional**).
8. **Prioridade de modernização (primeira fatia):** qual fluxo/módulo traz o maior alívio operacional imediato se entregue primeiro como *Thin Slice*?

> **Regra rígida:** nunca ultrapasse 8 perguntas no total. Se uma resposta já cobrir dois tópicos, elimine perguntas redundantes.

### Passo 3 — Catalogar Screenshots Opcionais (se fornecidos)

Se o usuário fornecer caminhos locais de imagens/screenshots:
1. Inspecione cada imagem localmente para registrar título real, campos visíveis, badges/alertas, botões de ação e fluxo sequencial;
2. Vincule cada screenshot ao seu `SCR-NNN` em `.reforge/discovery/legacy-screens.yaml` com `screenshot_path`;
3. Se uma regra visual relevante aparecer apenas no screenshot (e não tiver sido localizada no código), adicione-a em `rule-ledger.yaml` com `origin.source: screenshot` e `origin.location: "screenshot:<nome-do-arquivo>"`, avaliando honestamente `CONFIRMED` vs. `INFERRED`.

### Passo 4 — Materializar Artefatos da Entrevista

1. **`.reforge/discovery/user-context.md`** (em Português):
   - Perfil dos operadores e frequência de uso;
   - Resumo estruturado das respostas às perguntas;
   - Lista de dores de UX e atalhos críticos desejados;
   - Mapa de esclarecimentos sobre itens 🟡 `INFERRED` e 🔴 `GAP`;
   - Sugestão de prioridade inicial para fatiamento.

2. **`.reforge/discovery/shadow-it.yaml`**:
   ```yaml
   version: 1
   items:
     - id: SH-001
       title: "Planilha paralela de margem liquida por pedido"
       artifact_type: excel_spreadsheet
       owner_role: "Analista Comercial"
       frequency: "A cada aprovacao de pedido"
       pain_point: "Operador exporta itens manualmente para conferir margem antes de aprovar."
       formula_or_logic: "((net_total - cost_total - freight - commission) / net_total) * 100"
       related_legacy_screens: ["SCR-001", "SCR-004"]
       desired_disposition: ABSORB_SHADOW
       confidence: CONFIRMED
   ```

3. **`.reforge/discovery/legacy-screens.yaml`** (atualizado, preservando IDs já detectados pelo adapter):
   ```yaml
   version: 1
   screens:
     - screen_id: SCR-001
       title: "Consulta de Pedidos"
       source_path: "src/ui/OrderSearch.tsx"
       screenshot_path: "docs/screenshots/scr-001-pedidos.png"
       usage_frequency: high
       user_pain_notes: "Obriga abrir 5 outras telas para aprovar 1 pedido."
       retirement_candidate: false
       related_rules: ["BR-001", "SH-001"]
   ```

4. **Atualizar `.reforge/discovery/rule-ledger.yaml`**:
   - Adicione cada item de *Shadow IT* e cada regra tácita revelada na entrevista usando IDs sequenciais `SH-001`, `SH-002`, ... (ou `BR-NNN` para regra tácita pura de negócio, com `origin.source: interview`).
   - Exemplo compatível com `schemas/rule-ledger.schema.json`:
     ```yaml
       - id: SH-001
         domain: pricing_margin
         title: "Planilha paralela de margem liquida por pedido"
         statement: "Operador exporta itens e calcula margem liquida descontando comissao e frete no Excel antes de aprovar."
         confidence: CONFIRMED
         ui_impact: true
         origin:
           source: shadow_it
           location: "interview:operacao-comercial"
           legacy_screens: ["SCR-001", "SCR-004"]
         invariants:
           - "order.net_margin_pct == ((order.net_total - order.cost_total - order.freight - order.commission) / order.net_total) * 100"
     ```
   - Atualize a `confidence` de itens `BR-*` anteriormente `INFERRED` ou `GAP` somente quando o usuário fornecer resposta inequívoca — documentando o esclarecimento no `user-context.md`.

### Passo 5 — Revalidar com `ledger_check.py` e atualizar trace

Execute:

```bash
codesteer-reforge check --phase discovery --repo .
```

Corrija qualquer erro de schema em `rule-ledger.yaml` até saída `0` e registre a conclusão no `scripts/trace.py`.

---

## Guardrails Anti-Alucinação e Invariantes

1. **Nunca responda pelo usuário:** se o usuário não souber responder sobre um item 🔴 `GAP`, mantenha-o como `confidence: GAP` para decisão formal no Gate 1.
2. **Teto estrito de 8 perguntas:** respeite o tempo do usuário; perguntas enxutas, concretas e ancoradas nos achados reais do código.
3. **Screenshots são opcionais:** nunca bloqueie o pipeline se o usuário não tiver capturas de tela.
4. **Conformidade total de schema:** ao adicionar `SH-NNN` ou regras de `interview`/`screenshot` em `rule-ledger.yaml`, respeite rigorosamente `schemas/rule-ledger.schema.json` (incluindo `additionalProperties: false` e enums válidos).
5. **Imutabilidade:** escreva somente em `.reforge/discovery/`.

---

## Critérios de Pronto (Definition of Done)

- [ ] Entrevista concluída com **no máximo 8 perguntas** focadas respondidas pelo usuário.
- [ ] Screenshots opcionais catalogados em `.reforge/discovery/legacy-screens.yaml` (ou ausência registrada explicitamente).
- [ ] `.reforge/discovery/user-context.md` e `.reforge/discovery/shadow-it.yaml` gerados.
- [ ] Entradas `SH-NNN` (e regras tácitas de `interview`/`screenshot`) incorporadas em `.reforge/discovery/rule-ledger.yaml`.
- [ ] `codesteer-reforge check --phase discovery --repo .` executado com código de saída `0`.
- [ ] Trace atualizado via `scripts/trace.py`.
