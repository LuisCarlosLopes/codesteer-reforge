# Artefatos Canônicos — CodeSteer Reforge

Este diretório mantém a fonte canônica de **skills** (`.reforge/skills/`) e **subagentes juízes read-only** (`.reforge/agents/`) do **CodeSteer Reforge**.

A distribuição para IDEs e harnesses suportados (Cursor, Claude Code, Antigravity, GitHub Copilot, Kiro e Codex) é feita via symlinks (e subagentes `.toml` gerados no Codex) pela CLI:

```bash
codesteer-reforge install --ide all
```
