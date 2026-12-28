# Releases Automatizadas (Semantic Release)

O **CodeSteer Reforge** utiliza **`python-semantic-release`** integrado a um fluxo baseado em **Pull Request de Release**, respeitando integralmente o ruleset de proteção da branch `main` ([`docs/seguranca-e-governanca-pr.md`](seguranca-e-governanca-pr.md)) e mantendo todas as referências de versão do repositório sincronizadas.

---

## 1. Como Funciona o Fluxo

```text
PR com Conventional Commits ──▶ Merge na main
                                     │
                                     ▼
                    Workflow "Semantic Release" (analyze)
                     ├── HEAD é Release PR sem tag? ──▶ [publish-release]
                     │                                   • Verifica versões e uv.lock
                     │                                   • uv build (.whl + .tar.gz)
                     │                                   • Gera SHA256SUMS.txt
                     │                                   • Cria tag vX.Y.Z + GitHub Release
                     │
                     └── Novos commits releasables? ──▶ [release-pr]
                                                         • Calcula próxima versão SemVer
                                                         • Atualiza pyproject.toml, __init__.py,
                                                           3 plugin.json, uv.lock e CHANGELOG.md
                                                         • Abre/atualiza PR "chore(release): vX.Y.Z"
                                                           na branch release/next
                                                         • Passa pelos 5 gates obrigatórios na main
```

1. **Validação de PRs:** o workflow [`.github/workflows/conventional-pr.yml`](../.github/workflows/conventional-pr.yml) valida que o título de todo PR aberto para `main` segue **Conventional Commits** (`feat:`, `fix:`, `perf:`, `chore:`, `docs:`, `refactor:`, `test:`, `ci:`, `build:`, `style:`, `revert:`).
2. **Abertura automática do Release PR:** quando commits com impacto semântico (`feat:`, `fix:`, `perf:` ou `BREAKING CHANGE` / `!`) chegam à `main`, o workflow [`.github/workflows/release.yml`](../.github/workflows/release.yml) executa `python-semantic-release` e o sincronizador determinístico [`scripts/release_sync.py`](../scripts/release_sync.py), abrindo ou atualizando o Pull Request `chore(release): vX.Y.Z` a partir da branch `release/next`.
3. **Publicação automática ao fazer merge:** após todos os 5 gates obrigatórios (`CI Gate`, `Security Gate`, `Dependency Review`, `CodeQL (python)`, `CodeQL (actions)`) aprovarem o Release PR e ele ser mergeado na `main`, o mesmo workflow detecta o commit de release, valida a integridade das versões, gera os artefatos de distribuição (`.whl`, `.tar.gz` e `SHA256SUMS.txt`), cria a tag `vX.Y.Z` e publica a **GitHub Release** — imediatamente detectável por `codesteer-reforge update`.

---

## 2. Regras de Versionamento (SemVer + Conventional Commits)

A configuração canônica fica em `[tool.semantic_release]` no [`pyproject.toml`](../pyproject.toml):

| Prefixo do Commit | Efeito na Versão | Aparece no `CHANGELOG.md`? |
| --- | --- | --- |
| `fix:`, `perf:` | **Patch** (`0.1.0 → 0.1.1`) | Sim |
| `feat:` | **Minor** (`0.1.0 → 0.2.0`) | Sim |
| `feat!:`, `fix!:` ou rodapé `BREAKING CHANGE:` | **Major** (`0.2.0 → 1.0.0`) | Sim |
| `docs:`, `refactor:`, `test:`, `build:`, `style:`, `chore:` | Sem bump automático | Sim (exceto `chore(release):`, `chore(deps):`, `chore(ci):`) |

### Arquivos Sincronizados Automaticamente

O script [`scripts/release_sync.py`](../scripts/release_sync.py) garante alinhamento estrito de versão (também validado no CI em Linux e Windows):

- [`pyproject.toml`](../pyproject.toml) (`[project].version`)
- [`codesteer_reforge/__init__.py`](../codesteer_reforge/__init__.py) (`__version__`)
- [`.claude-plugin/plugin.json`](../.claude-plugin/plugin.json)
- [`.codex-plugin/plugin.json`](../.codex-plugin/plugin.json)
- [`.cursor-plugin/plugin.json`](../.cursor-plugin/plugin.json)
- [`uv.lock`](../uv.lock) (atualizado via `uv lock` para manter `uv sync --frozen` válido)
- `CHANGELOG.md` (gerado e mantido pelo `python-semantic-release`)

---

## 3. Configuração Única no Repositório GitHub (`RELEASE_TOKEN`)

Como a branch `main` exige 5 checks obrigatórios e o GitHub não dispara workflows `on: pull_request` em PRs abertos pelo `GITHUB_TOKEN` padrão (nem permite criar PRs quando `can_approve_pull_request_reviews` está desativado), configure o secret **`RELEASE_TOKEN`** em *Settings → Secrets and variables → Actions*:

1. Crie um **Fine-grained Personal Access Token** (ou GitHub App) restrito exclusivamente ao repositório `LuisCarlosLopes/codesteer-reforge` com as permissões mínimas:
   - **Contents:** `Read and write`
   - **Pull requests:** `Read and write`
2. Salve o token como Repository Secret chamado **`RELEASE_TOKEN`**.

Com `RELEASE_TOKEN` configurado:
- O job `release-pr` abre/atualiza o PR `chore(release): vX.Y.Z` automaticamente e dispara os 5 gates obrigatórios (`CI Gate`, `Security Gate`, `Dependency Review`, `CodeQL (python)`, `CodeQL (actions)`).
- O job `publish-release` usa apenas o `GITHUB_TOKEN` nativo com `contents: write` no escopo do job (privilégio mínimo) para criar a tag e a GitHub Release.

---

## 4. Disparo Manual e Promoção de Versão (ex.: `0.x → 1.0.0`)

É possível disparar o workflow **Semantic Release** manualmente em *Actions → Semantic Release → Run workflow* escolhendo o parâmetro `force_bump`:

- `auto` — calcula a próxima versão a partir dos Conventional Commits desde a última tag.
- `patch` / `minor` / `major` — força o incremento correspondente (ex.: promover de `0.x.y` para `1.0.0` via Release PR revisável).

### Comandos Locais Úteis

```bash
# Verificar se todas as versões do repositório estão alinhadas
uv run python scripts/release_sync.py verify --json

# Simular qual será a próxima versão semântica (sem alterar arquivos)
uvx --from python-semantic-release==10.7.0 semantic-release version --print

# Validar um título de PR localmente
uv run python scripts/release_sync.py check-pr-title --title "feat(cli): adiciona novo comando"
```
