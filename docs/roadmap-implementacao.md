# Roadmap de Implementação — CodeSteer Reforge

Este roadmap organiza a construção do **CodeSteer Reforge** em 5 marcos incrementais (`M0` a `M4`), desenhados para execução incremental com validação determinística em qualquer harness ou fluxo de engenharia.

---

## M0 — Fundação, Schemas e Núcleo Determinístico
**Objetivo:** estabelecer a estrutura do pacote Python, validar todos os contratos JSON/YAML e garantir zero alucinação nos validadores matemáticos antes de escrever qualquer prompt/skill.

### Tasks do Marco M0
- [x] **M0.1 — Bootstrap do pacote Python (`uv` + `Typer`):** criar `pyproject.toml`, estrutura `codesteer_reforge/`, `scripts/`, `adapters/` e comando inicial `codesteer-reforge --help` e `status`.
- [x] **M0.2 — Máquina de estados e trace (`scripts/trace.py`):** implementar gerenciador de `.reforge/state.json` e `.reforge/trace.jsonl` (validação física de pré-condições por fase e registro de aprovação dos Gates 1, 2 e 3).
- [x] **M0.3 — Linter de fechamento (`scripts/ledger_check.py`):** validar `rule-ledger.yaml`, `rule-decisions.yaml`, `ux-consolidation-map.yaml`, `klm-budget.yaml` e `parity-matrix.yaml` contra `schemas/*.schema.json` + checar as 5 invariantes de fechamento 100%.
- [x] **M0.4 — Calculadora KLM-GOMS (`scripts/klm_calc.py`):** implementar cálculo determinístico de tempo legado vs. novo workspace ($K, P, H, M, W$) e relatório de ganho percentual e redução de trocas de tela.
- [x] **M0.5 — Camada base de adapters (`adapters/base.py`, `registry.py`, `default_atlas.py`, `scripts/adapter_runner.py`):** contrato `SourceAdapter` + adaptador padrão do MVP.
- [x] **M0.6 — Suíte de testes unitários (`tests/`):** cobrir `trace.py`, `ledger_check.py` (incluindo falha por regra órfã, GAP aberto e ausência de `DIV-*`), `klm_calc.py` e `default_atlas.py` via `pytest`.

**Critério de Aceite do M0:** `uv run pytest` 100% verde e CLI `codesteer-reforge check` validando com sucesso o exemplo de referência de [`docs/exemplos/exemplo-consolidacao-pedido.md`](exemplos/exemplo-consolidacao-pedido.md).

---

## M1 — Fase 1: Discovery Híbrido com CodeSteer Atlas
**Objetivo:** construir o orquestrador, o instalador multi-IDE e os 4 agentes da Fase 1 (*Discovery As-Is*).

### Tasks do Marco M1
- [x] **M1.1 — Instalador multi-IDE (`codesteer-reforge install`):** espelhar `.reforge/skills/` e `.reforge/agents/` via symlinks para Cursor, Claude Code, Antigravity, Copilot e Kiro, mais comando `init` no projeto alvo (verifica `atlas_status`).
- [x] **M1.2 — `reforge-orchestrator` (Fase 1 + Gate 1):** implementar `SKILL.md` com invocação obrigatória de `trace.py` e pausa no Gate 1.
- [x] **M1.3 — `cartographer` + `rule-excavator`:** skills instruídas a consultar `atlas_brief`, `atlas_graph`, `atlas_search`, `atlas_context` e `atlas_expand` (com fallback gracioso sem Atlas) gerando `surface.json` e `rule-ledger.yaml`.
- [x] **M1.4 — `context-interviewer` + `flow-synthesizer`:** roteiro estruturado de entrevista (máximo 8 perguntas focadas em dores de UX e *Shadow IT*), leitura opcional de screenshots e geração de *Event Storming* leve (`decision-flows.md` e `invariants.yaml`).

**Critério de Aceite do M1:** rodar a Fase 1 completa em um repositório piloto moderno pequeno/médio, gerando `rule-ledger.yaml` válido pelo `ledger_check.py --phase discovery` e pausando corretamente no Gate 1.

---

## M2 — Fase 2: Reimaginação de Domínio, UX Consolidada e Protótipo Clicável
**Objetivo:** transformar regras extraídas e *Read Models* em novos workspaces consolidados e arquitetura alvo.

### Tasks do Marco M2
- [x] **M2.1 — `value-curator`:** skill de curadoria nos 5 vereditos (`PRESERVE`, `EVOLVE`, `AUTOMATE`, `ABSORB_SHADOW`, `RETIRE`) gerando `rule-decisions.yaml` e `intended-divergence-log.md`.
- [x] **M2.2 — `ux-consolidator`:** skill de aplicação de OOUX (ORCA) para consolidação `N → M` gerando `ux-consolidation-map.yaml` com alocação fechada de regras.
- [x] **M2.3 — `interaction-designer`:** especificações sob Postura Soberana (`workspaces/*.md`), `klm-budget.yaml` (verificado por `klm_calc.py`) e gerador de protótipo HTML/JS clicável autocontido em `.reforge/prototype/index.html`.
- [x] **M2.4 — `target-architect`:** escolha de paradigma, *Bounded Contexts*, `target-architecture.md`, `target-data-model.md` e fatiamento em `thin-slices.yaml`.

**Critério de Aceite do M2:** consolidação comprovada de múltiplas telas do piloto em 1–2 workspaces no protótipo clicável com redução objetiva no `klm_calc.py`.

---

## M3 — Fases 3 e 4: Oráculo de Paridade, Juízes Adversariais e Handoff Agnóstico de *Thin Slices*
**Objetivo:** fechar a malha de confiança (Gate 2) e exportar *Thin Slices* autossuficientes prontas para implementação em **qualquer harness, IDE agêntica ou equipe de engenharia**.

### Tasks do Marco M3
- [x] **M3.1 — Juízes independentes read-only (`.reforge/agents/`):** implementar `chesterton-sentinel.md` e `ux-ergonomics-judge.md` com critérios objetivos de `PASS` / `WARN` / `BLOCK`.
- [x] **M3.2 — `parity-architect`:** gerar `parity-matrix.yaml` e cenários em `parity-tests/*.feature` (*Characterization*, *Invariants*, *Outcome Parity*, *Intended Divergence*).
- [x] **M3.3 — `slice-packager` + comando `codesteer-reforge export`:** materializar dossiê universal da fatia (`HANDOFF.md`, `manifest.yaml`, `prd.md`, `spec.md`, `architecture.md`, `workspace-spec.md`, `prototype/`, `adrs/`, `constitution.md`) em formato padrão `generic` (`reforge-handoff/`), `--output-dir` customizado ou `--format memory-bank` (conforme `docs/handoff-thin-slices.md`) e suportar fechamento do Gate 3.
- [x] **M3.4 — Suíte `evals/` com defeitos plantados:** criar no mínimo 3 casos de teste com falhas plantadas (regra `PRESERVE` omitida na fusão `N → M`, transição ilegal exposta sem guarda de estado, regressão KLM por perda de atalhos) validando que os juízes e o `ledger_check.py` bloqueiam 100% dos casos defeituosos.

**Critério de Aceite do M3:** exportar uma *Thin Slice* completa do projeto piloto via `codesteer-reforge export` e iniciar sua implementação em qualquer harness/IDE alvo diretamente a partir de `HANDOFF.md` sem precisar reescrever especificações manualmente.

---

## M4 — Retrocompatibilidade: *Source Adapters* para VB6 e Delphi
**Objetivo:** habilitar a leitura e normalização determinística de sistemas desktop clássicos sem modificar o núcleo do Reforge.

### Tasks do Marco M4
- [x] **M4.1 — `adapters/vb6/`:** detecção de `.vbp/.frm/.bas/.cls`, normalização `cp1252 → utf-8` em `.reforge/staging/`, extração de controles e event handlers para `legacy-screens.yaml`, e marcação automática de `.frx`/OCX/ActiveX/Crystal Reports como 🔴 `GAP`.
- [x] **M4.2 — `adapters/delphi/`:** detecção de `.dpr/.pas/.dfm`, parser de `.dfm` binário (`TPF0`) → texto em `.reforge/staging/`, normalização de encoding e ligação `TForm` ↔ `.pas` para `legacy-screens.yaml`.
- [x] **M4.3 — Testes de regressão com fixtures reais/sintéticas de VB6 e Delphi** garantindo imutabilidade absoluta dos arquivos originais.

---

## Sugestão de Primeiro Projeto Piloto (Pós-M3)

Para o primeiro teste end-to-end antes do M4, recomenda-se escolher um projeto web/API interno já em stack moderna (ex.: React/Next.js + Node/Python/C#) que possua **um módulo com fluxo fragmentado (4–8 páginas/modais de cadastro/aprovação)** e regras de negócio claras, permitindo validar toda a esteira **Atlas → Reforge → Implementação da Thin Slice (em qualquer harness)** em ciclo curto.
