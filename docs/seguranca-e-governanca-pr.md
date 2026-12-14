# Segurança e Governança de Pull Requests

Este documento descreve as camadas de segurança e os gates automatizados configurados para proteger o repositório **CodeSteer Reforge** em modo público.

---

## 1. Gates Obrigatórios em Pull Requests

Todo Pull Request direcionado à branch `main` passa pelas seguintes verificações:

| Gate (Check Obrigatório) | Workflow | O que valida |
| --- | --- | --- |
| **`CI Gate`** | [`.github/workflows/ci.yml`](../.github/workflows/ci.yml) | Matriz Linux/Windows/macOS (Python 3.11 e 3.12): `pytest -W error`, fechamento determinístico do `ledger_check.py`, orçamento `klm_calc.py`, scripts standalone, suíte `evals/`, instalador multi-IDE e integridade do pacote `.whl`. |
| **`Security Gate`** | [`.github/workflows/security.yml`](../.github/workflows/security.yml) | Agrega 3 verificações: (1) **Secret Scan** com TruffleHog nos commits do PR, (2) **Python SAST & CVE Audit** (`ruff --select S`, `bandit -ll -ii`, `pip-audit` sobre `uv.lock`), e (3) **Workflow Security Audit** com `zizmor` em `.github/workflows` e `.github/dependabot.yml`. |
| **`Dependency Review`** | [`.github/workflows/dependency-review.yml`](../.github/workflows/dependency-review.yml) | Bloqueia PRs que introduzam dependências com vulnerabilidades `moderate` ou superiores, ou licenças copyleft fortes (`GPL`/`AGPL`/`LGPL`). Ativa automaticamente quando o repositório está público. |
| **`CodeQL (python)`** e **`CodeQL (actions)`** | [`.github/workflows/codeql.yml`](../.github/workflows/codeql.yml) | Análise estática profunda (SAST `security-extended`) sobre código Python e workflows do GitHub Actions. Ativa automaticamente quando o repositório está público. |

### Hardening dos Workflows

- **Privilégio mínimo:** todos os workflows declaram `permissions: contents: read` no topo (apenas o job de CodeQL eleva `security-events: write` no escopo do próprio job).
- **Credenciais não persistidas:** todo `actions/checkout` usa `persist-credentials: false`.
- **Pinagem por SHA imutável:** todas as GitHub Actions estão pinadas ao hash completo de commit, atualizadas semanalmente pelo Dependabot com cooldown de 7 dias ([`.github/dependabot.yml`](../.github/dependabot.yml)).
- **Proteção contra abuso de runners:** todos os jobs têm `timeout-minutes` explícito e `concurrency` com cancelamento de execuções obsoletas no mesmo PR.

---

## 2. Proteção da Branch `main` (GitHub Ruleset)

A política da branch `main` está versionada de forma declarativa em [`.github/rulesets/main-protection.json`](../.github/rulesets/main-protection.json):

- Proíbe deleção e *force push* na `main`.
- Exige Pull Request com **resolução de todas as conversas** e **descarte de aprovações obsoletas** em novos pushes (`required_approving_review_count: 0` e `require_code_owner_review: false` para permitir merge direto pelo mantenedor principal após todos os gates; [`.github/CODEOWNERS`](../.github/CODEOWNERS) segue ativo para atribuição automática de revisão em PRs externos).
- Exige branch atualizada com `main` (`strict_required_status_checks_policy: true`) e aprovação dos 5 checks obrigatórios (`CI Gate`, `Security Gate`, `Dependency Review`, `CodeQL (python)`, `CodeQL (actions)`).
- Exige ausência de alertas CodeQL `errors` ou vulnerabilidades `high_or_higher`.
- **Bypass de Admin (`RepositoryRole` Admin):** permite ao mantenedor principal operar exceções administrativas quando necessário, mantendo bloqueio total para contribuidores externos.

---

## 3. Ativação Pós-Abertura Pública do Repositório

Como o GitHub Free só libera Rulesets e recursos de segurança nativos após o repositório se tornar público, execute os comandos abaixo (ou peça ao agente para executar) imediatamente após alterar a visibilidade para **Public**:

```bash
# 1. Aplicar o Ruleset declarativo na branch main
gh api --method POST repos/LuisCarlosLopes/codesteer-reforge/rulesets \
  --input .github/rulesets/main-protection.json

# 2. Ativar Secret Scanning, Push Protection, Dependabot Security Updates e auto-delete de branches
gh api --method PATCH repos/LuisCarlosLopes/codesteer-reforge \
  --input - <<'JSON'
{
  "delete_branch_on_merge": true,
  "security_and_analysis": {
    "secret_scanning": { "status": "enabled" },
    "secret_scanning_push_protection": { "status": "enabled" },
    "dependabot_security_updates": { "status": "enabled" }
  }
}
JSON

# 3. Ativar alertas de vulnerabilidade (Dependabot Alerts) e reporte privado (Private Vulnerability Reporting)
gh api --method PUT repos/LuisCarlosLopes/codesteer-reforge/vulnerability-alerts
gh api --method PUT repos/LuisCarlosLopes/codesteer-reforge/private-vulnerability-reporting

# 4. Exigir aprovação manual antes de rodar Actions em PRs de colaboradores externos (forks)
#    e exigir ações pinadas por SHA nas configurações do repositório
gh api --method PUT repos/LuisCarlosLopes/codesteer-reforge/actions/permissions \
  -F enabled=true -f allowed_actions=all -F sha_pinning_required=true
gh api --method PUT repos/LuisCarlosLopes/codesteer-reforge/actions/permissions/workflow \
  -f default_workflow_permissions=read -F can_approve_pull_request_reviews=false
```

> **Nota sobre fork PR approval:** em *Settings → Actions → General → Fork pull request workflows from outside collaborators*, selecione **"Require approval for all external contributors"** para evitar execução automática de workflows em PRs maliciosos de forks públicos.
