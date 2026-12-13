# Política de Segurança — CodeSteer Reforge

## Versões Suportadas

| Versão | Suporte de Segurança |
| --- | --- |
| `main` (último commit) | ✅ Suportada |
| `0.1.x` | ✅ Suportada |

## Como Reportar uma Vulnerabilidade

**Não abra uma Issue pública** para relatar vulnerabilidades de segurança.

Use o canal privado oficial do GitHub:
1. Acesse a aba **Security** deste repositório;
2. Clique em **Advisories** → **Report a vulnerability** (GitHub Private Vulnerability Reporting);
3. Inclua:
   - Descrição clara do vetor de ataque ou vulnerabilidade;
   - Passos determinísticos para reproduzir (ou PoC mínimo);
   - Impacto estimado e versão/commit afetado;
   - Sugestão de mitigação, se disponível.

### Prazos de Resposta

- **Confirmação de recebimento:** até 72 horas;
- **Triagem e plano de correção:** até 7 dias úteis para severidade alta/crítica;
- **Divulgação coordenada:** após publicação do patch, com crédito ao pesquisador (caso deseje).

## Modelo de Segurança do CodeSteer Reforge

O CodeSteer Reforge adota os seguintes invariantes de segurança por construção:

1. **Imutabilidade do repositório legado analisado:** o framework nunca modifica arquivos do codebase alvo fora de `.reforge/` e do diretório explícito de handoff.
2. **Sem telemetria de produção nem acesso a banco ao vivo:** toda análise usa exclusivamente código-fonte estático, schemas/DDL locais, screenshots opcionais e artefatos de entrevista fornecidos pelo usuário.
3. **Execução determinística e segura de parsers:** adapters (`VB6Adapter`, `DelphiAdapter`, `DefaultAtlasAdapter`) operam apenas por leitura estática, sem `eval`, `exec` ou execução de código legado.
4. **Higiene de cadeia de suprimentos (Supply Chain):** dependências Python travadas em `uv.lock`, GitHub Actions pinadas por commit SHA com `permissions: contents: read` e `persist-credentials: false`, e gates obrigatórios em todo Pull Request (`CI Gate`, `Security Gate`, `CodeQL` e `Dependency Review`).

---

## English Summary

Please **do not** open public GitHub issues for security vulnerabilities. Report them privately via **Security → Advisories → Report a vulnerability** on this repository. We aim to acknowledge reports within 72 hours and coordinate disclosure once a fix is available.
