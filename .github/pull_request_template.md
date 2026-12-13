## Resumo

<!-- Descreva de forma objetiva o problema resolvido ou a funcionalidade adicionada. -->

## Issue relacionada

<!-- Ex.: Closes #123 (se aplicável) -->

## Tipo de mudança

- [ ] Correção de bug (`fix`)
- [ ] Nova funcionalidade (`feat`)
- [ ] Refatoração / melhoria interna (`refactor`)
- [ ] Segurança / CI / governança (`chore`, `security`)
- [ ] Documentação (`docs`)

## Checklist de Qualidade e Segurança

- [ ] **Sem segredos ou dados sensíveis:** nenhum token, chave privada, credencial ou caminho pessoal foi commitado.
- [ ] **Testes determinísticos passando:** `uv run pytest -W error` verde localmente.
- [ ] **Verificações do Reforge passando:** `codesteer-reforge check`, `klm` e `eval` verdes quando aplicável.
- [ ] **Portabilidade Linux e Windows (P8):** sem dependência de comandos exclusivos de shell POSIX; uso de `pathlib.Path`, UTF-8 explícito e `newline="\n"`.
- [ ] **Imutabilidade do legado preservada:** nenhuma alteração de arquivos fora de `.reforge/` / diretório de handoff autorizado.
- [ ] **Workflows seguros (se alterou `.github/`):** permissões mínimas (`contents: read`), `persist-credentials: false` e actions pinadas por commit SHA.
