# AGENTS.md — CodeSteer Reforge

Instruções permanentes para agentes de IA e desenvolvedores atuando neste repositório.

## 1. Identidade e Propósito do Repositório

O **CodeSteer Reforge (v2)** é um framework híbrido de engenharia reversa, reimaginação de domínio, dados e UX moderna, e verificação de paridade comportamental para modernização de sistemas legados. Ele opera com fronteiras claras e saída **agnóstica de modelo LLM e de harness de implementação**:

- **Entrada estrutural (Camada 0):** `SourceAdapter`s locais determinísticos (UI + extração estática de SQL/DDL/migrations/ORM + VB6/Delphi), paginação `codesteer-reforge inspect` (32 KiB) e **CodeSteer Atlas** (via MCP, opcional/sugerido para bases médias e grandes).
- **Saída executável (Full-Application Handoff Agnóstico, Zero-Pause):** após a aprovação do Gate 2, `codesteer-reforge export` compila em Python — de uma só vez e sem pausas — o **Blueprint Global da Aplicação + DDL SQL completo (`schema.sql`) + fatia `000-foundation` + todas as fatias `001..NNN` ordenadas**, consumíveis por **qualquer harness agêntico de implementação** (Claude Code, Cursor, Codex, Antigravity, Copilot, Kiro, frameworks *spec-driven* ou equipe humana).

> **Princípio de desacoplamento:** o Reforge **não** acopla suas fatias, prompts nem skills canônicas a um modelo LLM específico ou a um harness específico de codificação. O export padrão (`--format generic`) gera o dossiê completo da aplicação em `reforge-handoff/` (com suporte opcional a `--output-dir`, `--format memory-bank` e filtro opcional `--slice`).

---

## 2. Stack e Convenções de Engenharia

- **Ambiente alvo:** Linux, Windows e macOS, **Python 3.11+**, gerenciado com **`uv`**.
- **Dependências principais:** `typer`, `pyyaml`, `jsonschema`, `pytest`.
- **Estrutura de distribuição multi-IDE:** as **6 skills canônicas** e **2 juízes 100% read-only** são mantidos em `.reforge/` e distribuídos pela CLI (`codesteer-reforge install`) para Cursor, Claude Code, Antigravity, GitHub Copilot (`.agent.md`), Kiro (`.json`) e Codex (`.toml` com `sandbox_mode = "read-only"`), com fallback automático para cópia gerenciada no Windows.
- **Idioma obrigatório:**
  - Código-fonte, nomes de arquivos de código, classes, funções, variáveis, chaves YAML/JSON e nomes de testes: **Inglês**.
  - Comentários no código, docstrings explicativas (quando aplicável), documentação Markdown, ADRs, planos, relatórios e `description` de JSON Schemas: **Português**.
- **Comandos de terminal e scripts:** todos os scripts em `scripts/` e comandos da CLI devem ser **100% compatíveis com Linux e Windows** (além de macOS), evitando dependências exclusivas de shell POSIX, usando `pathlib.Path`, `encoding="utf-8"` explícito, `newline="\n"` em artefatos gravados e `stdout`/`stderr` seguros em UTF-8.

---

## 3. Regras Arquiteturais Invioláveis

1. **Determinismo antes de LLM:** extração de DDL/SQL/UI, validação de schemas, checagem das 8 invariantes (`ledger_check.py`), verificação anti-slop (`prototype_check.py`), cálculo KLM (`klm_calc.py`), scaffolding do *UI Foundation Kit* e compilação do handoff (`slice_exporter.py`) devem rodar em código Python determinístico e testado.
2. **Três fontes de verdade locais:** o Reforge lê exclusivamente:
   1. Código-fonte e schemas/DDL/migrations estáticos do repositório;
   2. Screenshots do sistema legado (opcionais);
   3. Entrevista guiada, briefing de visão de UX e artefatos de *Shadow IT* fornecidos pelo usuário.
   - **Proibido** adicionar dependências ou requisitos de profiling de banco de dados em produção ou telemetria/APM ao vivo.
3. **Imutabilidade absoluta do projeto legado analisado:** toda escrita fica estritamente confinada a `.reforge/` (e ao diretório de handoff exportado quando autorizado pelo usuário). Nunca alterar arquivos do código legado.
4. **Núcleo agnóstico de linguagem, modelo e harness:** particularidades de stacks antigas entram exclusivamente via `SourceAdapter` em `adapters/`. Nunca hardcodar nomes de modelos ou ferramentas exclusivas de um vendor nos ativos canônicos.
5. **UX Moderna Centrada na Tarefa (*Modern Task-First UX*):** proibição de cópia 1:1 de tela, consolidação `N → M` via *Event Storming* + OOUX, acessibilidade WCAG AA, protótipo multi-view limpo sobre o *UI Foundation Kit*, **atalhos de teclado customizados estritamente *opt-in*** e **zero *Spec/AI Slop* visível na UI**.
6. **Fidelidade 100% de Dados e Handoff Completo *Zero-Pause*:** toda tabela/coluna do banco legado (`data-catalog.yaml`) deve ter destino validado em `target-data-model.yaml` (com integridade referencial fechada e `schema.sql` gerado), e o handoff pós-Gate 2 entrega 100% da aplicação (`000-foundation`..`NNN`) sem pausas entre fatias.
7. **Portabilidade Linux e Windows (P8):** 100% dos scripts, CLI, adapters e testes devem executar de forma idêntica em Linux, Windows e macOS, com zero warnings (`pytest -W error`) e conformidade com Ruff `S` e Bandit.

---

## 4. Documentação Obrigatória de Referência

Antes de implementar qualquer módulo, consulte:
1. [`.memory-bank/constitution.md`](.memory-bank/constitution.md) — princípios invioláveis do projeto (v2).
2. [`docs/arquitetura.md`](docs/arquitetura.md) — desenho das fases, topologia `6 skills + 2 juízes`, scripts e extração de dados.
3. [`docs/handoff-thin-slices.md`](docs/handoff-thin-slices.md) — contrato do *Full-Application Blueprint + Ordered Slices Bundle*.
4. [`docs/ux-reimaginacao-e-event-storming.md`](docs/ux-reimaginacao-e-event-storming.md) — diretrizes de *Modern Task-First UX*, *UI Foundation Kit* e anti-slop.
5. [`schemas/`](schemas/) — contratos JSON Draft 2020-12 que os scripts Python validam.
