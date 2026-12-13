---
name: rule-excavator
description: Fase 1 (Discovery As-Is) — Extrai regras de negocio, validacoes Smart UI, calculos, maquinas de estado e restricoes DDL/SQL estatico modulo a modulo via CodeSteer Atlas MCP (atlas_search, atlas_context, atlas_expand), gerando rule-ledger.yaml conforme schema e state-machines.md.
---

# `rule-excavator` — Escavação de Regras, *Smart UI* e SQL Estático (Fase 1)

## Objetivo

Extrair com precisão forense todas as regras de negócio, cálculos, travas de permissão, validações escondidas na interface (*Smart UI*), máquinas de estado implícitas e restrições de banco de dados (DDL/SQL estático) do sistema legado, **módulo a módulo**, produzindo um livro-razão verificável (`rule-ledger.yaml`) com citações exatas `caminho:linha`.

---

## Pré-condições e Entradas

1. Artefatos do `cartographer`: `.reforge/discovery/surface.json` e `.reforge/discovery/modules.md`.
2. Inventário inicial (se existente): `.reforge/discovery/legacy-screens.yaml`.
3. Contrato obrigatório de saída: `schemas/rule-ledger.schema.json`.
4. Fontes permitidas: **exclusivamente código-fonte e schemas/DDL estáticos do repositório** (além de screenshots se já referenciados).

> **Proibição absoluta:** é proibido realizar ou solicitar profiling de banco de dados em produção, leitura de logs produtivos ou telemetria/APM ao vivo. Toda análise de banco deve ocorrer somente sobre arquivos estáticos (migrations, DDL, stored procedures, triggers, views, modelos ORM) presentes no repositório.

---

## Saídas Exatas

1. **`.reforge/discovery/rule-ledger.yaml`** — 100% compatível com `schemas/rule-ledger.schema.json` (`additionalProperties: false`).
2. **`.reforge/discovery/state-machines.md`** — documentação em Português das máquinas de estado encontradas (com diagramas Mermaid `stateDiagram-v2`), evidenciando explicitamente quais transições hoje são protegidas apenas por **sequência modal de telas** (risco crítico para a futura fusão `N → M`).
3. Validação determinística executada com `codesteer-reforge check --phase discovery --repo .` (`scripts/ledger_check.py`) e registro no `scripts/trace.py`.

---

## Protocolo Passo a Passo

### Passo 1 — Escavar módulo a módulo via CodeSteer Atlas MCP

Siga a ordem priorizada definida em `.reforge/discovery/modules.md`. Para cada módulo:

1. **`atlas_search`**: localize pontos de decisão de negócio — validações, cálculos fiscais/financeiros, verificações de papel/alçada, mudanças de status, handlers de UI (`OnClick`, `OnBlur`, `OnExit`, `onSubmit`, `useEffect` de validação) e objetos SQL estáticos (`CREATE PROCEDURE`, `CREATE TRIGGER`, `CHECK`, `CONSTRAINT`).
2. **`atlas_context`**: monte um pacote compacto de símbolos relacionados (chamadores, chamados, tipos e constantes) sem ler arquivos inteiros desnecessários.
3. **`atlas_expand`**: abra o corpo exato das funções, métodos, handlers ou procedures críticas para obter o intervalo real de linhas (`caminho:linha_inicio-linha_fim`) e provar cada regra com selo 🟢 `CONFIRMED`.

> **Higiene de contexto:** em módulos extensos, escave um módulo por vez, persista imediatamente as entradas no `.reforge/discovery/rule-ledger.yaml` e sugira ao usuário uma pausa limpa (retomando via `reforge-orchestrator`) caso o volume de símbolos comece a saturar a conversa.

### Passo 2 — Caçar Antipadrões *Smart UI* e Travas Implícitas

Dedique atenção especial a regras frequentemente esquecidas em modernizações:
- Validações disparadas somente em eventos visuais (`OnExit`, `OnBlur`, `Button_Click`, desabilitação condicional de botão) — marque obrigatoriamente `ui_impact: true`.
- Regras que só funcionavam porque a Tela B só abria depois de concluir a Tela A (proteção acidental por sequência modal) — documente no `state-machines.md` para que `ux-consolidator` crie `state_guard` explícita e `chesterton-sentinel` possa auditar depois.
- Regras em triggers/procedures/constraints DDL estático — use `origin.source: sql_static`.
- Pontos opacos (ex.: chamada a DLL binária, serviço externo sem especificação local, fórmula mágica com constante sem explicação) — registre explicitamente com `confidence: GAP` (🔴) ou `confidence: INFERRED` (🟡), nunca invente a semântica.

### Passo 3 — Escrever `.reforge/discovery/rule-ledger.yaml` (aderência estrita ao schema)

Siga **exatamente** `schemas/rule-ledger.schema.json` (nenhuma chave extra é permitida devido a `additionalProperties: false`):

```yaml
version: 1
project: nome-do-projeto-legado
rules:
  - id: BR-001
    domain: credit_control
    title: "Exigir alcada gerencial acima do limite disponivel"
    statement: "Se pedido.total > cliente.limite_disponivel, somente usuario com papel MANAGER pode aprovar."
    confidence: CONFIRMED
    ui_impact: true
    origin:
      source: code
      location: "src/orders/approval.ts:48-73"
      legacy_screens: ["SCR-005"]
    invariants:
      - "order.status == 'APPROVED' => (order.total <= customer.available_credit OR order.approved_by_role == 'MANAGER')"

  - id: BR-002
    domain: credit_control
    title: "Bloquear aprovacao automatica com titulo vencido ha mais de 15 dias"
    statement: "Clientes com qualquer titulo vencido > 15 dias ficam impedidos de liberacao normal."
    confidence: CONFIRMED
    ui_impact: true
    origin:
      source: sql_static
      location: "db/procedures/sp_check_overdue.sql:12-39"
      legacy_screens: ["SCR-003", "SCR-005"]
    invariants:
      - "customer.max_overdue_days > 15 => order.requires_financial_override == true"
```

Regras obrigatórias de preenchimento:
- `id`: sequencial `BR-001`, `BR-002`, ... (padrão `^(BR|SH)-[0-9]{3,}$`; `SH-*` é reservado para o `context-interviewer`).
- `confidence`: exclusivamente `CONFIRMED`, `INFERRED` ou `GAP`.
- `ui_impact`: `true` se a regra afeta exibição, validação, bloqueio de botão/ação ou feedback visual na interface; `false` se for puramente interna/batch sem reflexo direto em tela.
- `origin.source`: `code` ou `sql_static` (nesta skill; `screenshot`, `shadow_it` e `interview` entram no `context-interviewer`).
- `origin.location`: sempre `caminho/relativo:linha` ou `caminho/relativo:inicio-fim` para itens 🟢 `CONFIRMED`.
- `invariants`: sempre que houver trava lógica/matemática ou de transição de estado, escreva o invariante de forma verificável.

### Passo 4 — Escrever `.reforge/discovery/state-machines.md`

Documente em Português cada entidade com ciclo de vida relevante:
1. Diagrama Mermaid `stateDiagram-v2` com estados, gatilhos e guardas observadas;
2. Tabela de **Transições e Proteções Atuais**, diferenciando:
   - Protegida no backend/DDL (🟢);
   - Protegida apenas na UI / sequência de telas modais (⚠️ risco de estado ilegal na consolidação `N → M`);
   - Comportamento incerto ou externo (🟡/🔴).

### Passo 5 — Executar validação determinística e registrar trace

Ao concluir a escavação, execute obrigatoriamente:

```bash
codesteer-reforge check --phase discovery --repo .
```

Se `scripts/ledger_check.py` reportar qualquer erro de schema, ID duplicado ou campo fora do padrão, corrija imediatamente e reexecute até obter código de saída `0`. Em seguida, atualize o estado/trace via `scripts/trace.py` e verifique com `codesteer-reforge status --repo .`.

---

## Guardrails Anti-Alucinação e Invariantes

1. **Zero citação inventada:** toda entrada `confidence: CONFIRMED` deve ter `origin.location` verificada diretamente via `atlas_expand` (ou leitura direta cirúrgica em fallback). Nunca cite números de linha de memória.
2. **Honestidade epistemológica:** código ambíguo ou condicional sem contexto de negócio vira 🟡 `INFERRED`; código externo/compilado/ausente vira 🔴 `GAP`. Jamais "complete lacunas por intuição".
3. **Sem DB profiling vivo ou APM:** ignore qualquer tentação de inferir "regra nunca executada" sem prova estática ou confirmação do usuário.
4. **Imutabilidade:** nunca altere código legado; escreva apenas em `.reforge/discovery/`.

---

## Critérios de Pronto (Definition of Done)

- [ ] Todos os módulos prioritários de `modules.md` foram escavados com `atlas_search`, `atlas_context` e `atlas_expand` (ou fallback documentado).
- [ ] `.reforge/discovery/rule-ledger.yaml` criado com IDs `BR-NNN`, selos 🟢/🟡/🔴, `origin.location` verificável e 100% aderente a `schemas/rule-ledger.schema.json`.
- [ ] `.reforge/discovery/state-machines.md` criado com diagramas Mermaid e alertas explícitos de proteções dependentes de sequência modal.
- [ ] `codesteer-reforge check --phase discovery --repo .` executado com código de saída `0`.
- [ ] Trace atualizado via `scripts/trace.py`.
