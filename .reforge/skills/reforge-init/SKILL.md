---
name: reforge-init
description: Inicializa o CodeSteer Reforge em um repositorio legado alvo de forma 100% read-only sobre o codigo original, verifica o CodeSteer Atlas MCP, executa bootstrap de estado e inventario inicial em .reforge/ e prepara o inicio do reforge-orchestrator.
---

# `reforge-init` — Inicialização do CodeSteer Reforge

## Objetivo

Preparar o ambiente isolado `.reforge/` dentro de um repositório legado alvo, validar a disponibilidade da Camada 0 determinística (**CodeSteer Atlas MCP** + **Source Adapters** + scripts Python) e produzir o estado inicial físico sem modificar **nenhum** arquivo do código legado.

---

## Pré-condições e Entradas

1. Repositório legado alvo acessível localmente no diretório de trabalho atual (`.`) ou em caminho informado pelo usuário (`--repo <caminho>`).
2. Ambiente Python 3.11+ com CLI `codesteer-reforge` instalada (via `uv` ou ambiente virtual ativo).
3. Fontes de verdade permitidas (**estritamente locais**):
   - Código-fonte e schemas/DDL estáticos do repositório;
   - Screenshots opcionais fornecidos pelo usuário (catalogados na Fase 1);
   - Entrevista e artefatos de *Shadow IT* fornecidos pelo usuário (capturados na Fase 1).

> **Proibição absoluta:** nunca solicite credenciais de banco de dados de produção, dumps vivos para profiling ou acesso a telemetria/APM em runtime.

---

## Saídas Exatas

Todas as escritas ficam estritamente confinadas a `<repo>/.reforge/`:

- `.reforge/state.json` — máquina de estados física gerenciada por `scripts/trace.py`.
- `.reforge/trace.jsonl` — trilha de auditoria append-only com timestamps reais do sistema.
- `.reforge/discovery/` — pasta de artefatos da Fase 1 (incluindo o rascunho inicial `.reforge/discovery/legacy-screens.yaml` quando gerado pelo adapter).
- `.reforge/reimagine/` e `.reforge/reimagine/workspaces/` — pasta de artefatos da Fase 2.
- `.reforge/prototype/` — destino do protótipo HTML/JS clicável pré-código.
- `.reforge/verification/` e `.reforge/verification/parity-tests/` — artefatos dos Juízes e do `parity-architect` (Fase 3).
- `.reforge/handoff/slices/` — dossiês de *Thin Slices* autossuficientes prontos para implementação em qualquer harness ou equipe de engenharia (Fase 4).
- `.reforge/staging/` — criado sob demanda apenas se um `SourceAdapter` precisar normalizar encoding ou arquivos binários (ex.: VB6/Delphi no Marco M4), preservando o código original intacto.

---

## Protocolo Passo a Passo

### Passo 1 — Verificar prontidão e a Camada 0 (CodeSteer Atlas MCP é opcional/sugerido)

1. *(Opcional, recomendado na primeira execução)* Rode `codesteer-reforge doctor --repo .` para diagnosticar ambiente Python, schemas, ativos canônicos, IDEs e ferramentas opcionais (o CodeSteer Atlas nunca bloqueia prontidão).
2. Se o servidor MCP do **CodeSteer Atlas** estiver conectado, invoque `atlas_status` sobre o repositório alvo:
   - **Índice presente e atualizado:** registre que o acelerador opcional Atlas está ativo (`atlas_brief`, `atlas_graph`, `atlas_search`, `atlas_context`, `atlas_expand`).
   - **Índice ausente ou desatualizado:** informe ao usuário que o **CodeSteer Atlas não é mandatório**, mas que em bases médias/grandes sugere-se rodar `atlas-index --workspace .` para menor consumo de tokens e mapa de *blast radius*.
   - **Sem servidor MCP do Atlas:** continue normalmente em **modo autônomo** usando `scripts/adapter_runner.py`, `codesteer-reforge inspect` (paginação sob orçamento de 32 KiB) e leitura cirúrgica local — jamais bloqueie o fluxo nem invente saídas de `atlas_status`.

### Passo 2 — Inicializar a estrutura física `.reforge/` (ou por módulo com `--module`)

Execute o comando determinístico de bootstrap da CLI (que aciona `scripts/trace.py` internamente):

```bash
# Projeto pequeno ou médio (escopo único em .reforge/)
codesteer-reforge init --repo .

# Projeto grande / monolito (isola o módulo em .reforge/modules/<slug>/)
codesteer-reforge init --repo . --module <slug-do-modulo>
```

Verifique que `state.json` e `trace.jsonl` foram criados no diretório isolado com a fase inicial `init` pronta e com os 3 Gates HITL (`gate_1`, `gate_2`, `gate_3`) marcados como pendentes.

### Passo 3 — Detectar stack e gerar inventário inicial de UI (Read-Only)

Execute o runner determinístico de adaptadores (`scripts/adapter_runner.py` via CLI):

```bash
codesteer-reforge adapt --repo . --write-inventory
# Em projetos grandes por módulo:
codesteer-reforge adapt --repo . --module <slug-do-modulo> --write-inventory
```

Avalie o resultado retornado:
- Confirme qual `SourceAdapter` foi selecionado (`default_atlas` para stacks modernas como TS/JS, Python, Java, C#, Go e SQL; `vb6` ou `delphi` para sistemas desktop clássicos, normalizando encoding/DFM binário em `staging/`).
- Verifique se `discovery/legacy-screens.yaml` foi inicializado com o inventário base de telas/rotas/componentes.
- Se `unreadable_binaries` não estiver vazio (ex.: `.frx`, `.ocx`, `.rpt`, `.bpl`, `.dcu`), destaque `discovery/unreadable-binaries-gaps.yaml` imediatamente como itens 🔴 `GAP` para triagem no Gate 1 — nunca tente adivinhar seu comportamento. *(Quando houver relatório de inspeção estática externa, importe a evidência autenticada via `codesteer-reforge evidence import <arquivo.json>`.)*

### Passo 4 — Conferir estado inicial e orientar o próximo passo

Execute:

```bash
codesteer-reforge status --repo .
# Ou para um módulo específico:
codesteer-reforge status --repo . --module <slug-do-modulo>
```

Apresente ao usuário um resumo objetivo contendo:
1. Status do **CodeSteer Atlas MCP** (ativo vs. modo autônomo — deixando claro que Atlas é sugerido/opcional e não mandatório);
2. Adaptador selecionado, escopo (raiz ou `--module <slug>`) e quantidade inicial de telas/módulos detectados;
3. Mapa da árvore criada em `.reforge/` (ou `.reforge/modules/<slug>/`);
4. Instrução exata para acionar a skill **`reforge-orchestrator`** e iniciar a **Fase 1 — Discovery As-Is** (começando pelo `cartographer`).

---

## Guardrails Anti-Alucinação e Invariantes

1. **Imutabilidade absoluta do projeto legado:** é estritamente proibido criar, editar, renomear ou formatar qualquer arquivo fora de `.reforge/` (e, no futuro, fora do diretório de exportação explicitamente autorizado na Fase 4).
2. **Zero invenção de índice:** se `atlas_status` falhar ou não estiver disponível, documente o fallback gracioso explicitamente; jamais invente saídas de `atlas_status`.
3. **Sem dependência de produção:** nunca peça conexão a banco vivo, logs de produção ou APM.
4. **Higiene de escopo:** `reforge-init` não extrai regras de negócio, não inicia entrevista e não desenha UX — sua responsabilidade termina quando `.reforge/` está íntegro e pronto para o `reforge-orchestrator`.

---

## Critérios de Pronto (Definition of Done)

- [ ] `atlas_status` verificado (ou fallback gracioso explicitamente registrado com aviso ao usuário).
- [ ] `codesteer-reforge init --repo .` executado com código de saída `0`.
- [ ] `codesteer-reforge adapt --repo . --write-inventory` executado com código de saída `0` em modo estritamente *read-only* sobre o legado.
- [ ] `.reforge/state.json` e `.reforge/trace.jsonl` válidos e confirmados via `codesteer-reforge status --repo .`.
- [ ] Nenhum arquivo do código legado foi alterado (`git status` limpo fora de `.reforge/`).
- [ ] Usuário orientado a iniciar o fluxo completo via `reforge-orchestrator`.
