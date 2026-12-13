# Decisões Arquiteturais (ADRs) — CodeSteer Reforge

Registro das decisões estruturantes que governam o desenho e a implementação do **CodeSteer Reforge**.

---

## ADR-001 — CodeSteer Atlas como Camada 0 Determinística via MCP
- **Status:** Aceito
- **Contexto:** Pipelines de engenharia reversa baseados apenas em leitura textual por LLM sofrem com estouro de janela de contexto, alto custo de tokens, perda de contexto entre arquivos (*lost in the middle*) e cegueira de dependências (*blast radius*).
- **Decisão:** Adotar o **CodeSteer Atlas** (via MCP: `atlas_brief`, `atlas_graph`, `atlas_search`, `atlas_context`, `atlas_expand`) como camada determinística padrão de descoberta estrutural, complementado por scripts Python locais (`trace.py`, `ledger_check.py`, `klm_calc.py`).
- **Alternativas descartadas:**
  - Construir um indexador AST/grafo próprio dentro do Reforge (duplicaria trabalho já resolvido pelo Atlas).
  - Varrer o repositório por busca textual pura via LLM (caro e impreciso).
- **Consequências:** Redução drástica de tokens na Fase 1, rastreabilidade real `caminho:linha` (selo 🟢) e suporte imediato às linguagens já indexadas pelo Atlas. Mantém modo fallback gracioso caso o MCP esteja offline.

---

## ADR-002 — Três Fontes de Verdade Locais (Exclusão de DB Profiling Vivo e Telemetria de Produção)
- **Status:** Aceito
- **Contexto:** Algumas abordagens de modernização exigem acesso direto a bancos de dados de produção (profiling estatístico de dados) e ingestão de logs/APM em runtime. Isso gera barreiras de segurança, LGPD, infraestrutura e atrasa a adoção em projetos onde só temos o código e os usuários.
- **Decisão:** Limitar as fontes de verdade do Reforge a **3 fontes locais**:
  1. Código-fonte e schemas/DDL estáticos presentes no repositório;
  2. Screenshots do sistema legado (opcionais);
  3. Entrevista estruturada com o usuário e inventário de *Shadow IT* (planilhas/workarounds).
- **Alternativas descartadas:** Exigir conexão com banco vivo ou logs de APM/produção para poda automática de código morto.
- **Consequências:** Zero dependência de infraestrutura produtiva; execução segura e portátil (inclusive offline no macOS). A identificação de rotinas obsoletas ou dados problemáticos passa a ser capturada de forma explícita na entrevista (`context-interviewer`) e validada no Gate 1.

---

## ADR-003 — Handoff Agnóstico de Harness via Dossiês Universais de *Thin Slices*
- **Status:** Aceito (Revisado para desacoplamento total de harness)
- **Contexto:** Equipes e desenvolvedores utilizam diferentes harnesses de codificação agêntica, IDEs (Claude Code, Cursor, Codex, Antigravity, Copilot, Kiro), frameworks *spec-driven* ou fluxos tradicionais de engenharia. Vincular a saída do Reforge exclusivamente a um harness específico limitaria a adoção e criaria acoplamento desnecessário; por outro lado, embutir um loop completo de implementação dentro do Reforge geraria duplicação de responsabilidades.
- **Decisão:** O Reforge encerra sua responsabilidade na entrega de dossiês autossuficientes e agnósticos de *Thin Slices* via `codesteer-reforge export` (`constitution.md`, `adrs/`, `slices/<slug>/HANDOFF.md`, `manifest.yaml`, `prd.md`, `spec.md`, `architecture.md`, `workspace-spec.md`, `prototype/index.html`, `contracts/`, `acceptance.feature`, `characterization-cases.yaml`). O layout padrão é `generic` (`reforge-handoff/slices/<slug>/`), com suporte configurável a `--output-dir` e ao layout opcional `--format memory-bank` para projetos que adotem a convenção `.memory-bank/`.
- **Alternativas descartadas:**
  - Vincular o export exclusivamente a um único harness ou diretório proprietário;
  - Construir um agente implementador próprio dentro do Reforge.
- **Consequências:** Cada camada mantém foco único e livre de *lock-in*: Atlas indexa (opcional/recomendado), Reforge reimagina e prova paridade, e **qualquer harness, IDE ou equipe** pode implementar cada *Thin Slice* até o PR e fechar o Gate 3 por evidências objetivas de *Outcome Parity*.

---

## ADR-004 — Reengenharia de UX via Event Storming + OOUX + Postura Soberana + KLM-GOMS
- **Status:** Aceito
- **Contexto:** Traduzir telas antigas 1:1 perpetua fragmentação ("10 telas para fazer 1 tarefa"), *Smart UI* e baixa produtividade. Por outro lado, redesenhar "bonito" sem critério operacional destrói a velocidade de *power users* acostumados a teclado e alta densidade.
- **Decisão:** Toda modernização de UI passa obrigatoriamente por:
  1. *Event Storming* leve (`flow-synthesizer`) para descobrir *Read Models* de decisão;
  2. OOUX/ORCA (`ux-consolidator`) para consolidar `N → M` workspaces com alocação rastreável de regras;
  3. Postura Soberana + operação *keyboard-first* + orçamento **KLM-GOMS** (`interaction-designer` + `klm_calc.py`);
  4. Protótipo HTML clicável pré-código aprovado no Gate 2.
- **Alternativas descartadas:** Tradução automática tela-a-tela com preservação literal de layout antigo.
- **Consequências:** Redução estrutural de cliques, trocas de tela e tempo por tarefa sem perder regras de negócio nem eficiência de teclado.

---

## ADR-005 — Oráculo por *Outcome Parity*, *Intended Divergence Registry* e Fechamento via `ledger_check.py`
- **Status:** Aceito
- **Contexto:** Quando 10 telas viram 1 workspace e processos evoluem, testes visuais 1:1 de tela quebram por definição e geram falsos positivos.
- **Decisão:** Adotar **Outcome & Invariant Parity** na camada de domínio e estados, combinada com:
  - 5 vereditos de curadoria (`PRESERVE`, `EVOLVE`, `AUTOMATE`, `ABSORB_SHADOW`, `RETIRE`);
  - Registro obrigatório de mudanças intencionais (`intended-divergence-log.md`);
  - Validação determinística 100% fechada via `ledger_check.py`;
  - Dois juízes adversariais independentes *read-only* (`chesterton-sentinel` e `ux-ergonomics-judge`).
- **Consequências:** Impede que a consolidação de UX apague silenciosamente regras críticas ou abra transições de estado ilegais antes bloqueadas por fluxo modal.

---

## ADR-006 — Retrocompatibilidade Plugável via `SourceAdapter` (MVP Moderno, VB6/Delphi no M4)
- **Status:** Aceito
- **Contexto:** O framework precisa suportar no futuro stacks legadas clássicas (VB6, Delphi), mas o primeiro ciclo de validação será em um projeto de stack moderna.
- **Decisão:** Isolar qualquer particularidade de stack atrás da interface `SourceAdapter` em `adapters/`. Implementar no MVP apenas `DefaultAtlasAdapter` (integrado ao CodeSteer Atlas) e adiar `VB6Adapter` e `DelphiAdapter` para o Marco M4.
- **Consequências:** MVP enxuto e testável rapidamente, com garantia arquitetural de que adicionar VB6/Delphi no futuro não exigirá reescrever agentes ou schemas.

---

## ADR-007 — Empacotamento Python/`uv`/Typer, Portabilidade Linux/Windows/macOS e Distribuição Canônica `.reforge/`
- **Status:** Aceito
- **Contexto:** Manter coerência operacional com o restante do ecossistema CodeSteer em **Linux**, **Windows** e **macOS** e em múltiplas IDEs (Cursor, Claude Code, Antigravity, Copilot, Kiro e Codex).
- **Decisão:** Desenvolver o Reforge em Python 3.11+ puro com `uv` + `Typer` + `PyYAML` + `jsonschema` + `pytest`, mantendo skills/agentes canônicos em `.reforge/` e distribuindo pela CLI (`codesteer-reforge install`) via symlinks (com fallback automático para cópia gerenciada rastreada por SHA-256 quando o Windows não conceder privilégio de symlink) e arquivos TOML gerenciados no Codex.
- **Consequências:** Instalação uniforme e determinística em Linux, Windows e macOS, zero dependência de shell POSIX nos scripts, zero divergência de conteúdo entre IDEs e validação local sem custos extras de runtime.
