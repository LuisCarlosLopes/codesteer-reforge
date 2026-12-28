# Artefatos Canônicos — CodeSteer Reforge (v2)

Este diretório mantém a fonte canônica agnóstica de modelo e de harness do **CodeSteer Reforge v2**:

- **6 Skills Canônicas (`.reforge/skills/`):**
  1. `reforge-orchestrator` — orquestração, guardrails globais, bootstrap (`init`), 2 Gates HITL e exportação *Zero-Pause* (`export`);
  2. `legacy-excavator` — escavação de domínio, regras, cálculos, máquinas de estado, RBAC, integrações e catálogo estático de banco (`rule-ledger.yaml`, `data-catalog.yaml`);
  3. `context-interviewer` — entrevista curta (≤ 8 perguntas), *Shadow IT* direto em `rule-ledger.yaml`, briefing de UX (atalhos *opt-in*) e stack alvo;
  4. `system-architect` — 5 vereditos, `intended-divergence-log.md`, `target-architecture.md`, `target-data-model.yaml` (linhagem 100% fechada), contratos e DAG `000-foundation..NNN` (`thin-slices.yaml`);
  5. `ux-reimaginer` — *Modern Task-First UX*, `ux-consolidation-map.yaml`, `DESIGN.md`, `klm-budget.yaml` e protótipo multi-view limpo sobre o *UI Foundation Kit* sem *Spec/AI Slop*;
  6. `parity-architect` — `parity-matrix.yaml`, cenários `.feature` e `characterization-cases.yaml`.

- **2 Juízes 100% Read-Only (`.reforge/agents/`):**
  1. `chesterton-sentinel` (`PASS | BLOCK`) — auditoria adversarial de regras, linhagem/precisão SQL, FKs/índices, fórmulas, estados e cobertura das fatias;
  2. `ux-quality-judge` (`PASS | WARN | BLOCK`) — auditoria adversarial de consolidação `N → M`, navegação multi-view, higiene anti-slop, WCAG AA e respeito ao *opt-in* de atalhos.

## Distribuição Multi-IDE

A distribuição nativa para as 6 IDEs/harnesses suportados (com fallback automático para cópia gerenciada no Windows) é feita pela CLI:

```bash
codesteer-reforge install --ide all
```

Formatos nativos gerados por IDE:
- **Cursor:** `.cursor/skills/` + `.cursor/agents/*.md` (`readonly: true`)
- **Claude Code:** `.claude/skills/` + `.claude/agents/*.md` (`disallowedTools: Write, Edit, MultiEdit`)
- **GitHub Copilot:** `.github/skills/` + `.github/agents/*.agent.md` (global: `~/.copilot/`)
- **Codex:** `.agents/skills/` + `.codex/agents/*.toml` (`sandbox_mode = "read-only"`)
- **Kiro:** `.kiro/skills/` + `.kiro/agents/*.json` (`tools: ["read"]`)
- **Antigravity:** `.agent/skills/` (incluindo os 2 juízes como skills invocáveis em contexto limpo) + `.agent/agents/*.md` (global: `~/.gemini/antigravity/`)
