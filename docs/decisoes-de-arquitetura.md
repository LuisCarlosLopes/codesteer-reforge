# Decisões Arquiteturais (ADRs) — CodeSteer Reforge

Registro das decisões estruturantes que governam o desenho e a implementação do **CodeSteer Reforge**.

---

## ADR-001 — CodeSteer Atlas como Acelerador Opcional/Sugerido de Camada 0 via MCP
- **Status:** Aceito (Revisado)
- **Contexto:** Pipelines de engenharia reversa baseados apenas em leitura textual massiva por LLM sofrem com estouro de janela de contexto, alto custo de tokens, perda de contexto entre arquivos (*lost in the middle*) e cegueira de dependências (*blast radius*). Ao mesmo tempo, exigir um indexador externo como pré-requisito obrigatório criaria atrito desnecessário em projetos pequenos ou ambientes sem MCP configurado.
- **Decisão:** Adotar o **CodeSteer Atlas** (via MCP: `atlas_brief`, `atlas_graph`, `atlas_search`, `atlas_context`, `atlas_expand`) como camada determinística **sugerida e opcional (nunca mandatória)** para descoberta estrutural, sempre complementada pelos scripts Python locais autônomos (`trace.py`, `ledger_check.py`, `klm_calc.py`, `adapter_runner.py`, `evidence.py`).
- **Alternativas descartadas:**
  - Tornar o CodeSteer Atlas um pré-requisito bloqueante para usar o Reforge;
  - Construir um indexador AST/grafo completo dentro do Reforge (duplicaria trabalho já resolvido pelo Atlas).
- **Consequências:** O Reforge funciona integralmente em modo autônomo sem Atlas (usando `SourceAdapter`, `codesteer-reforge inspect` paginado por orçamento de entrega e leitura cirúrgica), mas entrega maior velocidade, precisão `caminho:linha` e economia de tokens em bases médias/grandes quando o Atlas está presente.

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
- **Status:** Aceito (Evoluído pela ADR-010 para Full-Application Blueprint + Ordered Slices Bundle *Zero-Pause*)
- **Contexto:** Equipes e desenvolvedores utilizam diferentes harnesses de codificação agêntica, IDEs (Claude Code, Cursor, Codex, Antigravity, Copilot, Kiro), frameworks *spec-driven* ou fluxos tradicionais de engenharia. Vincular a saída do Reforge exclusivamente a um harness específico limitaria a adoção e criaria acoplamento desnecessário; por outro lado, embutir um loop completo de implementação dentro do Reforge geraria duplicação de responsabilidades.
- **Decisão:** O Reforge encerra sua responsabilidade na entrega de dossiês autossuficientes e agnósticos de *Thin Slices* via `codesteer-reforge export` (`constitution.md`, `adrs/`, `slices/<slug>/HANDOFF.md`, `manifest.yaml`, `prd.md`, `spec.md`, `architecture.md`, `workspace-spec.md`, `prototype/index.html`, `contracts/`, `acceptance.feature`, `characterization-cases.yaml`). O layout padrão é `generic` (`reforge-handoff/slices/<slug>/`), com suporte configurável a `--output-dir` e ao layout opcional `--format memory-bank` para projetos que adotem a convenção `.memory-bank/`.
- **Alternativas descartadas:**
  - Vincular o export exclusivamente a um único harness ou diretório proprietário;
  - Construir um agente implementador próprio dentro do Reforge.
- **Consequências:** Cada camada mantém foco único e livre de *lock-in*: Atlas indexa (opcional/sugerido), Reforge reimagina e prova paridade, e **qualquer harness, IDE ou equipe** pode implementar cada *Thin Slice* até o PR e fechar o Gate 3 por evidências objetivas de *Outcome Parity*.

---

## ADR-004 — Reengenharia de UX via Event Storming + OOUX + Postura Soberana + KLM-GOMS
- **Status:** Aceito (Substituído/Evoluído pela ADR-010 para *Modern Task-First UX*, atalhos *opt-in* e *UI Foundation Kit*)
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
- **Status:** Aceito (Evoluído pela ADR-010 para 8 Invariantes com linhagem 100% de dados, integridade de FKs, fatias e juízes 100% read-only via `record-judgement`)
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

---

## ADR-008 — Evidências Autenticadas, Autoridade Epistêmica, Orçamento de Entrega, `doctor` e Plugins de Marketplace
- **Status:** Aceito
- **Contexto:** Para elevar o rigor determinístico e a ergonomia operacional do Reforge mantendo plena aderência à Constituição (`P1–P8`), identificou-se a necessidade de cinco aprimoramentos integrados:
  1. Evidências autenticadas por hash/digest com distinção estrita de autoridade (`observed` vs. `derived` vs. `inferred`) para impedir promoção silenciosa de hipóteses em fatos confirmados;
  2. Ciclo de vida versionado de incertezas residuais (`unknown_lifecycle`: `open` / `resolved` / `reopened`) e fecho transitivo de dependências (`depends_on`) entre regras;
  3. Orçamento de entrega inline (*Delivery Budget* de 32 KiB) com paginação (`codesteer-reforge inspect`) para manter a janela de contexto controlada mesmo operando de forma autônoma sem CodeSteer Atlas;
  4. Diagnóstico estruturado de prontidão (`codesteer-reforge doctor --json`) separando requisitos obrigatórios de ferramentas opcionais/sugeridas;
  5. Empacotamento nativo de plugins de marketplace (`.claude-plugin/`, `.codex-plugin/`, `.cursor-plugin/`) apontando para os ativos canônicos em `.reforge/`.
- **Decisão:** Incorporar essas cinco capacidades de forma 100% retrocompatível em `scripts/evidence.py`, `schemas/evidence-bundle.schema.json`, `schemas/rule-ledger.schema.json`, `scripts/ledger_check.py`, `codesteer_reforge/doctor.py` e na CLI (`doctor`, `inspect`, `evidence import`, `evidence verify`). Manter o **CodeSteer Atlas** estritamente como **ferramenta complementar opcional/sugerida**, preservando o núcleo focado em domínio, UX e paridade.
- **Alternativas descartadas:**
  - Embutir bridges de decompilers, captura de rede ou instrumentação runtime dentro do Reforge (violaria `P2`/`P3` e diluiria o foco de domínio/UX);
  - Tornar campos de evidência obrigatórios em `rule-ledger.yaml` (quebraria retrocompatibilidade com dossiês v1).
- **Consequências:** Blindagem epistêmica verificável deterministicamente (calibrada em `evals/cases/04-planted-inferred-authority-and-reopened-unknown/`), controle rigoroso de contexto para agentes, diagnóstico de ambiente com remediação exata e suporte agnóstico para importar evidências locais ou JSONs estruturados externos sem nunca modificar o código legado.

---

## ADR-009 — Sistema Visual (`DESIGN.md`), Modos de Superfície, `prototype_check.py` e Integração Opcional com Impeccable
- **Status:** Aceito (Evoluído pela ADR-010 com *UI Foundation Kit*, bloqueio `PROTO_VISIBLE_SPEC_SLOP`, rastreabilidade `data-reforge-*` e `ux-quality-judge`)
- **Contexto:** O Reforge já cobre com alto rigor arquitetura de fluxo (*Event Storming*), consolidação `N → M` (OOUX/ORCA), Postura Soberana, orçamento KLM-GOMS e paridade de regras. Contudo, sem um contrato visual explícito (`DESIGN.md`), sem distinção de modo de superfície (*Operate* vs. *Read*/*Persuade*/*Experience*) e sem auditoria determinística do HTML/CSS do protótipo, os protótipos gerados ficam sujeitos a inconsistência visual (*AI slop*), violações silenciosas de contraste WCAG e falta de especificação visual portátil no handoff para a nova stack. Por outro lado, acoplar obrigatoriamente uma ferramenta externa como o `pbakaus/impeccable` (Node/`npx` + engine Rust) violaria a portabilidade Python pura (`P8`), ambientes offline/corporativos e a imutabilidade da raiz do projeto legado (`P3`).
- **Decisão:** Adotar uma **arquitetura híbrida plugável** no mesmo padrão do CodeSteer Atlas (`ADR-001` / `ADR-008`):
  1. **Núcleo visual e determinístico próprio (100% Python, offline, zero dependência nova):**
     - Contrato explícito de sistema visual em `.reforge/reimagine/DESIGN.md` (tokens semânticos CSS, tipografia com `tabular-nums`, escala de densidade, estados `empty`/`loading`/`error`/`disabled`/`dirty`, contraste WCAG AA e diretrizes anti-slop), exportado na *Thin Slice* via `codesteer-reforge export`;
     - Propriedades opcionais e retrocompatíveis `surface_mode` (`operate` padrão, `read`, `persuade`, `experience`) e `design_system_ref` em `schemas/ux-consolidation-map.schema.json`;
     - Validador determinístico `scripts/prototype_check.py` (CLI `codesteer-reforge prototype-check`) verificando autocontenção (0 CDN), densidade `compact`/`comfortable` em modo `operate`, mitigação real de teclado (`preventDefault`/`beforeunload`/ARIA), cobertura de `SH-*`, contraste WCAG AA de tokens CSS e higiene anti-slop.
  2. **Integração opcional plugável com `pbakaus/impeccable` (`scripts/impeccable_bridge.py`):**
     - Detectado como ferramenta opcional/sugerida em `codesteer-reforge doctor` (`optional_impeccable`, nunca bloqueando `healthy`);
     - Acionável sob demanda (`codesteer-reforge prototype-check --with-impeccable`) exclusivamente em modo *read-only* sobre `.reforge/prototype/index.html` (nunca na raiz do projeto legado), com fallback gracioso quando ausente;
     - Precedência inviolável: em workspaces `operate`, **`klm_calc.py` e `ux-ergonomics-judge` mantêm poder de veto** sobre qualquer ajuste estético que introduza regressão KLM ou remova densidade `compact`.
- **Alternativas descartadas:**
  - Tornar `pbakaus/impeccable` dependência obrigatória do Reforge (quebraria instalação Python pura, ambientes air-gapped e `P3`/`P8`);
  - Reimplementar integralmente o engine Rust de 63 regras + renderização headless/extensão de browser do Impeccable dentro do Reforge (alto custo de manutenção fora do core de domínio/UX/paridade).
- **Consequências:** Todo dossiê passa a ter piso visual e de acessibilidade garantido deterministicamente em qualquer máquina Linux/Windows/macOS (calibrado em `evals/cases/05-planted-prototype-slop-and-accessibility-defect/`), exporta `DESIGN.md` pronto para qualquer harness ou equipe na nova stack, e permite somar o detector e o vocabulário de refinamento do Impeccable quando o time optar por tê-lo instalado.

---

## ADR-010 — Reforge v2: Modern Task-First UX, Linhagem 100% de Banco de Dados, Handoff Full-Application *Zero-Pause*, Topologia 6+2 e Portabilidade Multi-IDE
- **Status:** Aceito
- **Contexto:** O uso prático da arquitetura v1 revelou cinco gargalos estruturais em projetos reais:
  1. **Excesso de dogmatismo *keyboard-first* e *Spec Slop* na UI:** impor atalhos artificiais (`j`/`k`, `F2`, interceptação de `Ctrl+F`) e expor códigos internos (`BR-*`, `SH-*`, `KLM:`, `snake_case`) no protótipo degradava a avaliação humana no Gate 2 e gerava protótipos com aparência de rascunho técnico.
  2. **Risco de perda silenciosa de dados:** descrever o modelo alvo apenas em Markdown livre (`target-data-model.md`) impedia validar deterministicamente cobertura coluna-a-coluna (`As-Is → To-Be`), preservação de precisão decimal e integridade referencial de FKs/índices.
  3. **Fricção e fragmentação no handoff:** o loop serial bloqueante de `Gate 3` por fatia e a duplicação inline de YAML/OpenAPI/Gherkin dentro de `SLICE.md`/`spec.md` interrompiam harnesses agênticos e consumiam janela de contexto sem entregar o *Blueprint Global* da aplicação de uma só vez.
  4. **Sobrecarga de coordenação com 12 skills e juízes que escreviam em disco:** 12 skills fragmentavam fases coesas em múltiplos handoffs repetitivos, enquanto permitir escrita direta pelos juízes enfraquecia a garantia de isolamento *read-only* entre IDEs.
  5. **Diferenças reais de formato entre IDEs/harnesses:** cada IDE exige uma convenção nativa para restringir ferramentas de escrita em subagentes (Claude Code `disallowedTools`, Codex `sandbox_mode = "read-only"`, Copilot `.agent.md`, Kiro `.json` com `tools: ["read"]`, Antigravity com skills invocáveis em contexto limpo).
- **Decisão:** Evoluir o framework para o **CodeSteer Reforge v2** sobre cinco pilares determinísticos integrados:
  1. ***Modern Task-First UX* e *UI Foundation Kit*:** substituir a obrigatoriedade de Postura Soberana *keyboard-first* por perfis UX (`modern-saas`, `executive-clean`, `guided-workflow`, `dense-operations`), atalhos de teclado 100% *opt-in* (`PROTO_UNREQUESTED_BROWSER_HIJACK`), scaffolding offline multi-view em `codesteer_reforge/ui_kit/` (`scaffold-prototype` + `preview` em `127.0.0.1`), rastreabilidade silenciosa via `data-reforge-*`, widget recolhido `[data-reforge-inspector]` (`Reforge Preview Tools`), bloqueio `PROTO_VISIBLE_SPEC_SLOP` e substituição do juiz de UX por `ux-quality-judge`.
  2. **Fidelidade 100% de Banco de Dados:** introduzir `scripts/data_extractor.py` (`extract-data`), método opcional `extract_data_inventory(...)` + `LegacyDataInventory` nos `SourceAdapter`s (capturando DDL `.sql`, migrations, Prisma/SQLAlchemy/Django/TypeORM, VB6 `DataField`/`MaxLength` e Delphi `TField`/`extract_sql_fragments`), schemas `data-catalog.schema.json` e `target-data-model.schema.json`, e geração determinística de `blueprint/database/schema.sql`, `data-dictionary.md` e `data-lineage.md`.
  3. **Fechamento em 8 Invariantes (`ledger_check.py`) e Juízes 100% Read-Only:** expandir o validador determinístico para incluir linhagem coluna-a-coluna As-Is→To-Be (com detecção de `DATA_PRECISION_LOSS`), integridade referencial de FKs/índices/views, cobertura 100% das fatias em `thin-slices.schema.json` (`000-foundation..NNN`) e existência física dos arquivos e cenários `Scenario:` em `.feature`. Os 2 juízes (`chesterton-sentinel` e `ux-quality-judge`) tornam-se estritamente *read-only* e têm seus pareceres persistidos pelo orquestrador via `codesteer-reforge record-judgement`.
  4. **Handoff *Full-Application Zero-Pause* em Python puro:** eliminar o agente `slice-packager` e o loop bloqueante do `Gate 3` (mantido apenas como registro pós-handoff opcional). Após o Gate 2, `codesteer-reforge export` (`slice_exporter.py`) compila de uma só vez `HANDOFF.md`, `app-manifest.yaml`, `constitution.md`, `adrs/`, `blueprint/` (`system-architecture.md`, `database/schema.sql`, `ux/DESIGN.md`, `ux/prototype/`, `shared-contracts/`) e `slices/execution-plan.yaml` + `000-foundation..NNN` (com `SLICE.md` enxuto sem duplicação inline), concluindo automaticamente `state.json` para `completed` (`--slice` opcional).
  5. **Topologia Enxuta 6+2 e Instalador Nativo Multi-IDE:** consolidar as 12 skills em **6 skills canônicas** (`reforge-orchestrator`, `legacy-excavator`, `context-interviewer`, `system-architect`, `ux-reimaginer`, `parity-architect`) + **2 juízes 100% read-only** (`chesterton-sentinel`, `ux-quality-judge`), materializados nos formatos nativos de `cursor`, `claude`, `copilot`, `codex`, `kiro` e `antigravity` em Linux, Windows e macOS.
- **Alternativas descartadas:**
  - Manter o modelo de 12 skills + export serial fatia-por-fatia com `Gate 3` bloqueante (gerava pausas excessivas e perda de contexto arquitetural global);
  - Gerar `schema.sql` e `rule-subset.yaml` via LLM em vez de código Python determinístico (risco de truncamento e divergência entre fatias);
  - Usar bibliotecas externas ou CDN no protótipo do Gate 2 (violaria operação offline e `P1`/`P8`).
- **Consequências:** Menor consumo de tokens, protótipos com qualidade real de produto sem *Spec Slop*, garantia matemática de 100% das tabelas/colunas/FKs/regras até o DDL executável, distribuição nativa realmente *read-only* nas 6 IDEs e handoff *Zero-Pause* completo consumível por qualquer LLM ou harness de implementação.

