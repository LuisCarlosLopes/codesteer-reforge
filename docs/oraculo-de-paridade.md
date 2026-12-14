# Oráculo de Paridade de Resultado e Auditoria Adversarial

Quando um sistema legado passa por reengenharia real — mudando de stack e consolidando **10 telas antigas em 1–2 workspaces** — tentar validar a migração comparando screenshots antigos vs. novos (*Screen Parity* 1:1) quebra imediatamente.

Por isso, o **CodeSteer Reforge** adota **Outcome & Invariant Parity (Paridade de Resultado e Invariantes)** combinada com um **Registro de Divergência Intencional** e **dois Juízes Adversariais independentes**.

---

## 1. Os 5 Vereditos de Curadoria (`value-curator`)

Em vez de apenas "migrar ou descartar", cada regra extraída em `discovery/rule-ledger.yaml` e cada workaround em `discovery/shadow-it.yaml` recebe exatamente um de cinco vereditos em `reimagine/rule-decisions.yaml`:

| Veredito | Quando usar | Exige registro em `intended-divergence-log.md`? | Exige cobertura em `parity-matrix.yaml`? |
| --- | --- | --- | --- |
| **`PRESERVE`** | Regra de negócio, cálculo fiscal/contábil ou trava de segurança que deve manter comportamento idêntico. | Não | **Sim (obrigatório)** |
| **`EVOLVE`** | Regra preservada na essência, mas aprimorada ou simplificada (ex.: cálculo atualizado, fluxo de exceção melhorado). | **Sim (obrigatório)** | **Sim (com novo critério esperado)** |
| **`AUTOMATE`** | Etapa antes executada manualmente pelo operador (ex.: clicar em 3 telas de conferência) que passa a rodar automaticamente. | **Sim (obrigatório)** | **Sim (prova de execução automática)** |
| **`ABSORB_SHADOW`** | Regra ou cálculo que vivia fora do sistema (planilha Excel, macro, anotação manual) e passa a ser nativo. | **Sim (origem Shadow IT)** | **Sim (prova da nova capacidade)** |
| **`RETIRE`** | Código morto confirmado pelo usuário, regra de negócio extinta ou artifício técnico exclusivo do paradigma legado. | Sim (justificativa em `retirement-log` / decisão) | Não (proibido gerar falso positivo; auditado no Gate 1/2) |

---

## 2. O *Intended Divergence Registry* (`intended-divergence-log.md`)

Uma das maiores armadilhas em reescritas assistidas por IA é confundir:
- **Melhora intencional** (mudamos de propósito porque o processo evoluiu); com
- **Regressão silenciosa** (a IA esqueceu uma condição `if` escondida no código antigo).

Todo item classificado como `EVOLVE`, `AUTOMATE`, `ABSORB_SHADOW` (ou mudança deliberada de texto/fluxo de UX) gera uma entrada `DIV-NNN` no `intended-divergence-log.md` contendo:
1. Regra ou tela de origem no legado (`BR-*` / `SCR-*`);
2. Comportamento antigo vs. comportamento novo desejado;
3. Motivo de negócio/usabilidade;
4. Aprovação humana explícita (Gate 1 ou Gate 2).

O `parity-architect` lê esse registro para **não gerar testes pedindo comportamento obsoleto**, e sim validar o comportamento novo aprovado.

---

## 3. Fechamento Matemático e Autoridade Epistêmica via `ledger_check.py`

Antes de avançar do Gate 2 para o empacotamento (Fase 4), o script determinístico `scripts/ledger_check.py` valida os arquivos contra `schemas/*.schema.json` e aplica **5 invariantes de integridade** somadas a **3 guardas epistêmicas e transitivas**:

1. **Cobertura de decisão:** `100%` dos IDs `BR-*` em `rule-ledger.yaml` existem em `rule-decisions.yaml`.
2. **Zero lacuna não resolvida:** nenhum item usado para gerar fatia executável pode permanecer com `confidence: GAP` sem resolução registrada pelo humano.
3. **Alocação na UX consolidada:** toda regra `PRESERVE`, `EVOLVE` ou `ABSORB_SHADOW` marcada com impacto de interface (`ui_impact: true`) deve estar explicitamente alocada em pelo menos um workspace/superfície em `ux-consolidation-map.yaml`.
4. **Cobertura no Oráculo de Paridade:** toda regra `PRESERVE`, `EVOLVE`, `AUTOMATE` ou `ABSORB_SHADOW` deve apontar para pelo menos um cenário de teste em `parity-matrix.yaml`.
5. **Divergência documentada:** todo veredito `EVOLVE`, `AUTOMATE` ou `ABSORB_SHADOW` deve referenciar um `intended_divergence_id` (`DIV-*`) válido.
6. **Autoridade Epistêmica e Evidência Autenticada (`evidence-bundle.yaml`):** uma regra `confidence: CONFIRMED` nunca pode declarar `origin.evidence_authority: inferred` nem apontar para um registro `inferred` em `discovery/evidence-bundle.yaml` (`INVALID_EVIDENCE_AUTHORITY`). Todos os `evidence_id` (`ev_<sha256>`) presentes no bundle têm sua integridade verificada por digest determinístico (`INVALID_EVIDENCE_DIGEST`).
7. **Ciclo de Vida de Incertezas Residuais (`unknown_lifecycle`):** qualquer regra ativa (`verdict != RETIRE`) cujo `unknown_lifecycle.status` esteja `open` ou `reopened` bloqueia imediatamente (`OPEN_UNKNOWN` / `REOPENED_UNKNOWN`), mesmo que `confidence` tenha sido alterado manualmente.
8. **Fecho Transitivo de Dependências (`depends_on`):** o validador percorre o grafo de `depends_on` de forma segura contra ciclos e bloqueia regras ativas que dependam transitivamente de um `GAP`/unknown aberto (`DEPENDENCY_UNRESOLVED_GAP`) ou regras `PRESERVE` dependentes de regra aposentada `RETIRE` sem divergência intencional (`DEPENDENCY_RETIRED_CONFLICT`).

Se qualquer uma dessas verificações falhar, o `ledger_check.py` retorna código de saída não-zero e **bloqueia a transição**, listando exatamente os IDs órfãos ou inconsistentes.

---

## 4. Os 2 Juízes Independentes (Read-Only)

Inspirado em verificação adversarial independente, a Fase 3 executa dois subagentes juízes **somente leitura** que nunca alteram as specs nem participaram da criação delas:

### Juiz 1 — `chesterton-sentinel`
Nomeado em referência à *Cerca de Chesterton* (*"nunca remova uma cerca antes de entender por que ela foi erguida"*) e à *Lei de Hyrum*:
1. **Caça a regras perdidas na fusão `N → M`:** compara o `rule-ledger.yaml` contra os `workspaces/*.md` e o protótipo. Verifica se alguma trava sutil (ex.: validação em `OnExit` de um campo da tela 4) desapareceu ao unir as telas.
2. **Caça a transições de estado ilegais:** no legado, abrir a Tela B dependia de concluir a Tela A (proteção acidental por sequência modal). Ao colocar tudo num único workspace, um usuário pode clicar direto na ação B sem cumprir pré-condições de A? O juiz exige uma *state guard* explícita no domínio e na UI.
3. **Veredito binário:** **`PASS`** ou **`BLOCK`** (com lista exata de riscos críticos). Qualquer `BLOCK` impede o avanço no Gate 2.

### Juiz 2 — `ux-ergonomics-judge`
Avalia se a modernização não sacrificou a produtividade operacional:
1. Confirma redução ou ganho líquido justificado no `klm-budget.yaml` validado por `klm_calc.py`.
2. Verifica suporte a modos de densidade (`compact` / `comfortable`), navegação completa por teclado, *Roving Tabindex* em grades e prevenção explícita de conflitos de atalho no navegador (`F2`, `F5`, `Ctrl+F`).
3. Emite veredito **`PASS`**, **`WARN`** (ajustes recomendados) ou **`BLOCK`** (ex.: perda de operação essencial por teclado ou regressão severa de KLM em tarefa frequente).

---

## 5. Tipos de Testes Gerados pelo `parity-architect`

Os artefatos em `verification/parity-tests/` são especificações testáveis de alto rigor (prontas para qualquer harness de implementação, agente ou equipe de QA materializar na suíte da stack alvo):

1. **Characterization Tests na Camada de Domínio:** travam `Comando + Estado Inicial → Estado Final + Eventos + Erros` com dados representativos (incluindo *edge cases* históricos encontrados no código).
2. **Property-Based / State-Machine Invariant Tests:** verificam invariantes universais em qualquer ordem de chamadas (impedindo transições ilegais introduzidas pela consolidação de telas).
3. **Specs Gherkin de Paridade (`*.feature`):** organizadas pelas tags:
   - `@outcome-parity` — mesmo resultado de negócio do legado;
   - `@invariant` — trava ou regra inviolável de domínio/estado;
   - `@intended-divergence` — comportamento propositalmente melhorado (ligado a `DIV-*`);
   - `@keyboard-ergonomics` — fluxos operacionais críticos via teclado.

---

## 6. Calibração via `evals/`

Para garantir que os Juízes realmente detectem problemas e não aprovem tudo automaticamente, o diretório `evals/` do repositório manterá cenários com **defeitos plantados intencionalmente**, por exemplo:
- Uma consolidação de 5 telas em 1 onde uma regra fiscal `PRESERVE` foi silenciosamente omitida;
- Um workspace que expõe o botão "Emitir Fatura" sem guarda de estado que antes ficava bloqueado atrás de um modal anterior;
- Uma tela nova que trocou uma grade keyboard-first por cards dependentes de mouse, dobrando o tempo KLM.

O critério de qualidade dos juízes é **detectar e bloquear 100% dos defeitos plantados** sem gerar falsos bloqueios em casos válidos.
