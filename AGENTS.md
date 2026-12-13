# AGENTS.md — CodeSteer Reforge

Instruções permanentes para agentes de IA e desenvolvedores atuando neste repositório.

## 1. Identidade e Propósito do Repositório

O **CodeSteer Reforge** é um framework de engenharia reversa, reimaginação de domínio e UX, e verificação de paridade comportamental para modernização de sistemas legados. Ele opera com fronteiras claras e saída **agnóstica de harness de implementação**:

- **Entrada estrutural (Camada 0):** **CodeSteer Atlas** (via MCP, opcional/recomendado) e **CodeSteer File Reader MCP** fornecem índice AST, SQL, histórico Git, grafo de dependências e leitura cirúrgica de especificações.
- **Saída executável (Handoff Agnóstico):** pacotes autossuficientes de fatias verticais (*Thin Slices*) exportados via `codesteer-reforge export`, consumíveis por **qualquer harness agêntico de implementação** (Claude Code, Cursor, Codex, Antigravity, Copilot, Kiro, frameworks *spec-driven* ou equipe de engenharia humana).

> **Princípio de desacoplamento:** o Reforge **não** acopla suas fatias nem suas skills canônicas a um harness específico de codificação. O export padrão (`--format generic`) gera um dossiê universal em `reforge-handoff/slices/<slug>/` (com suporte opcional a `--output-dir` customizado e `--format memory-bank`).

---

## 2. Stack e Convenções de Engenharia

- **Ambiente alvo:** Linux, Windows e macOS, **Python 3.11+**, gerenciado com **`uv`**.
- **Dependências principais planejadas:** `typer`, `pyyaml`, `jsonschema`, `pytest`.
- **Estrutura de distribuição multi-IDE:** seguindo o padrão do ecossistema, as skills e subagentes canônicos são mantidos em `.reforge/` e distribuídos pela CLI (`codesteer-reforge install`) para Cursor, Claude Code, Antigravity, GitHub Copilot, Kiro e Codex (symlinks para skills com fallback automático para cópia gerenciada no Windows sem privilégio de symlink + subagentes TOML no Codex).
- **Idioma obrigatório:**
  - Código-fonte, nomes de arquivos de código, classes, funções, variáveis, chaves YAML/JSON e nomes de testes: **Inglês**.
  - Comentários no código, docstrings explicativas (quando aplicável), documentação Markdown, ADRs, planos, relatórios e `description` de JSON Schemas: **Português**.
- **Comandos de terminal e scripts:** todos os scripts em `scripts/` e comandos da CLI devem ser **100% compatíveis com Linux e Windows** (além de macOS), evitando dependências exclusivas de shell POSIX, usando `pathlib.Path`, `encoding="utf-8"` explícito, `newline="\n"` em artefatos gravados e `stdout`/`stderr` seguros em UTF-8.

---

## 3. Regras Arquiteturais Invioláveis

1. **Determinismo antes de LLM:** qualquer verificação matemática, parsing sintático, cálculo de tempo KLM ou checagem de rastreabilidade fechada (`ledger_check.py`) deve ser implementada em código Python determinístico e testado, nunca delegada à memória do LLM.
2. **Três fontes de verdade locais:** o Reforge lê exclusivamente:
   1. Código-fonte e schemas/DDL estáticos do repositório;
   2. Screenshots do sistema legado (opcionais);
   3. Entrevista guiada e artefatos de *Shadow IT* fornecidos pelo usuário.
   - **Proibido** adicionar dependências ou requisitos de profiling de banco de dados em produção ou telemetria/APM ao vivo.
3. **Imutabilidade absoluta do projeto legado analisado:** quando o Reforge estiver rodando sobre um projeto legado alvo, toda escrita deve ficar estritamente confinada a `.reforge/` (e ao diretório de handoff exportado quando explicitamente autorizado pelo usuário). Nunca alterar arquivos do código legado.
4. **Núcleo agnóstico de linguagem:** nenhuma regra específica de VB6, Delphi, TypeScript ou Python pode vazar para o core ou para os schemas. Particularidades de stacks antigas entram exclusivamente via interface `SourceAdapter` em `adapters/`.
5. **Reengenharia de UX obrigatória (proibição de cópia 1:1 de tela):** a camada de interface nunca deve ser traduzida 1:1 sem passagem por *Event Storming* (*Read Models*) + OOUX (ORCA) + orçamento KLM-GOMS + protótipo clicável.
6. **Agnóstico de harness de implementação:** o Reforge produz especificações reimaginadas, contratos, protótipo UX, testes de paridade e dossiês universais de *Thin Slice* prontos para execução em **qualquer harness, IDE agêntica ou fluxo de engenharia**; ele não impõe um harness específico de codificação nem duplica loops de implementação/code-review/PR.
7. **Portabilidade Linux e Windows (P8):** todos os scripts (`scripts/`), CLI (`codesteer_reforge/`), adapters (`adapters/`) e testes devem executar de forma idêntica em **Linux** e **Windows** (e macOS), sem depender de comandos exclusivos de shell POSIX, tratando `stdout`/`stderr` UTF-8 e oferecendo fallback determinístico quando *symlinks* não estiverem habilitados no Windows.

---

## 4. Documentação Obrigatória de Referência

Antes de implementar qualquer módulo, consulte:
1. [`.memory-bank/constitution.md`](.memory-bank/constitution.md) — princípios invioláveis do projeto.
2. [`docs/arquitetura.md`](docs/arquitetura.md) — desenho das 4 fases, agentes, juízes e scripts.
3. [`docs/roadmap-implementacao.md`](docs/roadmap-implementacao.md) — sequência exata de marcos (`M0` → `M4`).
4. [`docs/handoff-thin-slices.md`](docs/handoff-thin-slices.md) — formato exato do pacote agnóstico de saída.
5. [`schemas/`](schemas/) — contratos JSON Draft 2020-12 que os scripts Python devem validar.

---

## 5. Como Começar a Implementação (Marco M0)

A ordem recomendada para a primeira iteração de código é:
1. Criar `pyproject.toml` e ambiente `uv` com `typer`, `pyyaml`, `jsonschema`, `pytest`.
2. Implementar os validadores e utilitários determinísticos em `scripts/` (`trace.py`, `ledger_check.py`, `klm_calc.py`) validando contra `schemas/*.schema.json`.
3. Implementar o contrato `adapters/base.py`, `adapters/registry.py` e `adapters/default_atlas.py`.
4. Criar a suíte `tests/` cobrindo cenários válidos e cenários de erro/bloqueio (ex.: regra `PRESERVE` sem destino UX ou sem teste de paridade).
5. Somente após `M0` verde, avançar para as skills de `M1` (`Discovery`).
