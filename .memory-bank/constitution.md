# Constituição do Projeto — CodeSteer Reforge

Esta Constituição define os princípios permanentes e inegociáveis do **CodeSteer Reforge (v2)**. Regras registradas aqui prevalecem sobre qualquer plano de feature, skill ou decisão local de implementação dentro deste repositório.

---

## 1. Missão e Fronteira de Responsabilidade

1. **Propósito único:** transformar sistemas legados em especificações completas e reimaginadas (domínio, modelo de dados com linhagem 100% fechada, UX moderna multi-view sem *AI/Spec Slop*, arquitetura alvo e testes de paridade de resultado) empacotadas em um **Blueprint Completo da Aplicação + Todas as Thin Slices Ordenadas (`000-foundation` até `NNN`)** pronto para construção ponta a ponta por qualquer IA ou equipe.
2. **Fronteira explícita:**
   - **Entrada estrutural (opcional/recomendada):** **CodeSteer Atlas** (MCP) para bases médias/grandes; operação 100% autônoma via `SourceAdapter`s locais (incluindo extração determinística de SQL/DDL/ORM/VB6/Delphi) e `codesteer-reforge inspect` paginado em 32 KiB.
   - **Processamento:** **CodeSteer Reforge** (este repositório), operando com **2 Gates HITL obrigatórios** (Gate 1 pós-Discovery e Gate 2 pós-Reimaginação/Juízes) seguidos por compilação e exportação **100% completa e sem pausas** (*Zero-Pause Full-Application Handoff*).
   - **Execução de código alvo (agnóstica de harness e de modelo):** qualquer harness agêntico de desenvolvimento, IDE com agentes, modelo LLM ou equipe de engenharia humana que consuma o pacote exportado (`HANDOFF.md`, `app-manifest.yaml`, `blueprint/`, `schema.sql`, `slices/000-foundation..NNN`).
3. **Separação clara entre especificação e implementação:** o Reforge não impõe nem duplica um loop proprietário de codificação de produção, code review ou PR; ele entrega um dossiê completo, íntegro e verificável de toda a aplicação para qualquer harness de implementação escolhido pelo usuário.

---

## 2. Princípios Arquiteturais Invioláveis

### P1 — Determinismo antes de LLM
- Toda extração estrutural possível (inventário de telas, DDL SQL/migrations/ORM, cálculo de métricas), validação de schema, fechamento matemático (`ledger_check.py`), verificação anti-slop (`prototype_check.py`) e compilação do pacote de handoff (`slice_exporter.py` + `schema.sql`) deve ser executada por código Python determinístico e coberta por testes automatizados.
- Nenhum gate de qualidade pode depender apenas de autoavaliação textual do agente LLM.

### P2 — Três Fontes de Verdade Locais (Sem Dependência de Produção)
- O pipeline de descoberta do Reforge opera exclusivamente sobre:
  1. Código-fonte e schemas/DDL/migrations estáticos presentes no repositório;
  2. Screenshots do sistema legado fornecidos pelo usuário (opcionais);
  3. Entrevista estruturada com o usuário, briefing de visão de UX e inventário de *Shadow IT* (planilhas, fluxos manuais).
- É expressamente fora de escopo exigir acesso a bancos de produção para profiling vivo ou coleta de telemetria/APM em runtime.

### P3 — Imutabilidade do Código Legado Analisado
- Durante toda a execução do Reforge sobre um projeto alvo, a leitura do código legado é estritamente *read-only*.
- Escritas acontecem apenas em `.reforge/` (e na pasta de exportação explicitamente autorizada quando o usuário executa `codesteer-reforge export`).

### P4 — Reengenharia de UX Moderna Centrada na Tarefa (*Modern Task-First UX*, Sem Tradução 1:1 nem *AI/Spec Slop*)
- O framework impede a conversão mecânica tela-a-tela como fluxo padrão.
- Toda consolidação de UI deve ser derivada de momentos de decisão e *Read Models* (*Event Storming* + OOUX/ORCA), demonstrar redução real de trocas de tela (`screen_switches`) e passos manuais redundantes, atender acessibilidade web nativa (`Tab`, `:focus-visible`, ARIA, contraste WCAG AA) e materializar um **protótipo multi-view navegável moderno** validado no Gate 2 antes do handoff.
- **Atalhos de teclado customizados são estritamente opcionais (*opt-in*):** só entram quando solicitados explicitamente pelo usuário no briefing de UX. É proibido sequestrar por padrão atalhos nativos do navegador (`Ctrl+F`, `F5`, `Ctrl+R`) ou impor atalhos artificiais (`j/k`, `F2`) fora da realidade do produto.
- **Zero *Spec Slop* na UI:** códigos internos do Reforge (`BR-*`, `SH-*`, `SCR-*`, `DIV-*`, `WS-*`, `KLM:`, `Roving Tabindex`, variáveis `snake_case`) são proibidos no texto visível da interface do produto; a rastreabilidade determinística usa atributos silenciosos (`data-reforge-*`) e ferramentas de simulação do Gate 2 ficam isoladas em widget recolhido (`Reforge Preview Tools`).

### P5 — Oráculo de Paridade de Resultado, Invariantes e Linhagem 100% de Dados (*Outcome & Data Parity*)
- Quando a UX e a arquitetura evoluem, a equivalência é provada na camada de domínio, fórmulas/arredondamentos, máquinas de estado, invariantes e **linhagem completa de banco de dados (`As-Is → To-Be`)** — nunca por comparação visual 1:1.
- Toda mudança proposital de regra, fluxo ou granularidade de dados deve constar no `intended-divergence-log.md` (`DIV-NNN`) aprovado pelo humano.
- O validador determinístico `ledger_check.py` deve fechar em 100% as **8 invariantes**: regras ↔ decisões, zero `GAP` ativo, cobertura UX, cobertura de paridade (incluindo existência física dos cenários `.feature`), registro de divergências, **cobertura 100% de tabelas/colunas As-Is → To-Be**, **integridade referencial fechada do banco alvo (FKs e índices)** e **cobertura 100% de regras (UI e backend), tabelas e estados nas Thin Slices (`000-foundation`..`NNN`)**.

### P6 — Julgamento Adversarial Independente (*100% Read-Only*)
- A verificação exige 2 subagentes juízes verdadeiramente *read-only* isolados (`chesterton-sentinel` e `ux-quality-judge`), executáveis em paralelo e calibrados com casos de defeitos plantados em `evals/`.
- Os juízes nunca escrevem arquivos em disco — retornam parecer estruturado ao orquestrador para registro via CLI.
- O `chesterton-sentinel` tem poder de veto (`BLOCK`) sobre perdas silenciosas de regras, colunas/precisão de banco de dados, fórmulas intermediárias ou estados ilegais/órfãos.

### P7 — Retrocompatibilidade Plugável via `SourceAdapter` e Agnosticismo de Modelo/IDE
- O núcleo e os schemas JSON/YAML são 100% agnósticos de linguagem, modelo LLM e harness de implementação.
- Suporte específico a stacks antigas (como **VB6** e **Delphi**) entra exclusivamente como implementação de `SourceAdapter` em `adapters/` (extraindo inventário de UI e catálogo estático de dados/SQL), sem condicionais específicos no núcleo.
- Nenhuma skill ou script pode acoplar o Reforge a um modelo LLM específico ou exigir geração monolítica excessiva quando código Python determinístico resolve o problema.

### P8 — Portabilidade Multiplataforma Obrigatória (Linux e Windows)
- Todos os scripts determinísticos (`scripts/`), a CLI (`codesteer_reforge/`), os `SourceAdapter`s (`adapters/`) e a suíte de testes (`tests/`) devem ser **100% compatíveis com Linux e Windows** (além de macOS).
- É proibido depender de ferramentas ou sintaxe exclusivas de shell POSIX (`bash`, `zsh`, `ln -s`, `chmod`, `sed`, `awk`, `open`/`xdg-open`) dentro dos scripts executáveis; toda manipulação de arquivos, caminhos e processos deve usar Python puro (`pathlib.Path`, `shutil`, `encoding="utf-8"` explícito e `newline="\n"` em artefatos gerados).
- Toda saída de terminal (`stdout`/`stderr`) dos scripts e da CLI deve suportar UTF-8 de forma segura mesmo em consoles/pipes Windows com codepage legado (como `cp1252`/`cp850`).
- Operações com diferenças entre sistemas de arquivos (como *symlinks* no Windows sem privilégios de Administrador ou Modo Desenvolvedor, separadores `\` vs. `/`, prefixo estendido `\\?\`, caminhos entre unidades/drives distintos e nomes reservados do Windows) devem possuir tratamento determinístico com fallback seguro e cobertura de testes automatizados.

---

## 3. Padrões de Código, Documentação e Qualidade

- **Código:** Python 3.11+, tipado com `type hints`, código e identificadores em **Inglês**, comentários e docstrings explicando o "porquê" em **Português**.
- **Documentação e Schemas:** textos em **Português**; propriedades de JSON Schema em **Inglês** com `description` em **Português**.
- **Compatibilidade de SO:** scripts, CLI, instalador multi-IDE (Cursor, Claude Code, Codex, Copilot, Kiro, Antigravity) e exemplos testados e compatíveis com **Linux**, **Windows** e **macOS** (com validação automatizada em CI).
- **Critério de pronto por entrega:** todo módulo determinístico novo exige testes unitários (`pytest -W error`) cobrindo caminho feliz e casos de falha/bloqueio; toda alteração em juízes ou invariantes exige validação em `evals/` e aprovação nos gates de segurança (Ruff S, Bandit, secret scan).
