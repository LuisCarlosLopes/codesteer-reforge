# CHANGELOG

<!-- version list -->

## v0.1.0 (2026-12-28)

### Bug Fixes

- **ci**: Corrige tag da imagem Docker do TruffleHog para 3.100.1
  ([`76e5761`](https://github.com/LuisCarlosLopes/codesteer-reforge/commit/76e5761e30bc95b57aee81eac8170ca61ba3abd5))

- **security**: Elimina backtracking exponencial na validação de DEFAULT SQL (CodeQL)
  ([#11](https://github.com/LuisCarlosLopes/codesteer-reforge/pull/11),
  [`c2ee5d8`](https://github.com/LuisCarlosLopes/codesteer-reforge/commit/c2ee5d86f989bd58871da5ac95a5847fdbd6e6b1))

- **security**: Valida URL HTTPS/allowlist, binário git e argumentos em updater.py
  ([#4](https://github.com/LuisCarlosLopes/codesteer-reforge/pull/4),
  [`ac6ecd8`](https://github.com/LuisCarlosLopes/codesteer-reforge/commit/ac6ecd850578a51918c4efd1f4eb5c7c97b4d1af))

### Chores

- Renomeia _reforge para .reforge, adiciona CI GitHub Actions e melhora README
  ([`69d423e`](https://github.com/LuisCarlosLopes/codesteer-reforge/commit/69d423e9f7c14c98d3fc523d92651e1db6f05bc4))

- **governance**: Ajusta ruleset da main para fluxo solo maintainer mantendo todos os gates
  ([#5](https://github.com/LuisCarlosLopes/codesteer-reforge/pull/5),
  [`412f2c5`](https://github.com/LuisCarlosLopes/codesteer-reforge/commit/412f2c51a0509e4231682909693b24ee5a529dc1))

- **security**: Configura gates de segurança e governança de PR para abertura pública
  ([`1fc0d9d`](https://github.com/LuisCarlosLopes/codesteer-reforge/commit/1fc0d9ddb8f252ade9a845d42674da80f612f3a7))

### Documentation

- Adiciona link de instalação do CodeSteer Atlas no README
  ([`d5c39a2`](https://github.com/LuisCarlosLopes/codesteer-reforge/commit/d5c39a29f4ee05720b0d5c4b790ee0ff951213b7))

- Define arquitetura, contratos, schemas e contexto inicial do CodeSteer Reforge
  ([`f8eb97f`](https://github.com/LuisCarlosLopes/codesteer-reforge/commit/f8eb97f2145f8db638293947b922520a9c4bf4d8))

### Features

- Adiciona princípio P8 de portabilidade Linux/Windows e revisa scripts
  ([`b39c2d1`](https://github.com/LuisCarlosLopes/codesteer-reforge/commit/b39c2d12ad43e7c70a8623f1ed0c1cd5ddfc1f02))

- Adiciona suporte ao Codex no instalador multi-IDE
  ([`3e8ce77`](https://github.com/LuisCarlosLopes/codesteer-reforge/commit/3e8ce771bc90aae983ffe7554fdbf94f799bc24d))

- Adiciona suporte multi-módulo (--module) e documenta regras de uso com Atlas
  ([`67f420c`](https://github.com/LuisCarlosLopes/codesteer-reforge/commit/67f420c82bd478e9db2cc9ccc63cf606e106a422))

- Evidências autenticadas, autoridade epistêmica, doctor, inspect e plugins de marketplace
  ([#6](https://github.com/LuisCarlosLopes/codesteer-reforge/pull/6),
  [`d653863`](https://github.com/LuisCarlosLopes/codesteer-reforge/commit/d6538634e6df78a760b2258faee08d47d54bea51))

- Implementa MVP completo do CodeSteer Reforge (marcos M0 a M3)
  ([`4ad002d`](https://github.com/LuisCarlosLopes/codesteer-reforge/commit/4ad002d2847178760305b3fc0a1bccf618b0647c))

- Implementa Source Adapters retrocompatíveis VB6 e Delphi (marco M4)
  ([`18193e7`](https://github.com/LuisCarlosLopes/codesteer-reforge/commit/18193e7d1c6e6f3e48df4754bd3ab3eb60f89b15))

- **cli**: Abre lista interativa de seleção de IDE ao rodar codesteer-reforge install
  ([#8](https://github.com/LuisCarlosLopes/codesteer-reforge/pull/8),
  [`7f24bd0`](https://github.com/LuisCarlosLopes/codesteer-reforge/commit/7f24bd05643462acec1908cb19a14e74774b7261))

- **cli**: Adiciona comando update, verificação automática e revisa diagrama do README
  ([#4](https://github.com/LuisCarlosLopes/codesteer-reforge/pull/4),
  [`ac6ecd8`](https://github.com/LuisCarlosLopes/codesteer-reforge/commit/ac6ecd850578a51918c4efd1f4eb5c7c97b4d1af))

- **cli**: Comando update, verificação automática de atualizações e revisão do diagrama do README
  ([#4](https://github.com/LuisCarlosLopes/codesteer-reforge/pull/4),
  [`ac6ecd8`](https://github.com/LuisCarlosLopes/codesteer-reforge/commit/ac6ecd850578a51918c4efd1f4eb5c7c97b4d1af))

- **cli**: Lista interativa de seleção de IDE no codesteer-reforge install
  ([#8](https://github.com/LuisCarlosLopes/codesteer-reforge/pull/8),
  [`7f24bd0`](https://github.com/LuisCarlosLopes/codesteer-reforge/commit/7f24bd05643462acec1908cb19a14e74774b7261))

- **core**: 8 invariantes, 2 gates HITL, handoff full-application zero-pause e CLI v2
  ([#11](https://github.com/LuisCarlosLopes/codesteer-reforge/pull/11),
  [`c2ee5d8`](https://github.com/LuisCarlosLopes/codesteer-reforge/commit/c2ee5d86f989bd58871da5ac95a5847fdbd6e6b1))

- **data**: Adiciona extrator SQL/ORM, gerador DDL e extração profunda nos SourceAdapters
  ([#11](https://github.com/LuisCarlosLopes/codesteer-reforge/pull/11),
  [`c2ee5d8`](https://github.com/LuisCarlosLopes/codesteer-reforge/commit/c2ee5d86f989bd58871da5ac95a5847fdbd6e6b1))

- **design**: Contrato DESIGN.md, surface_mode, prototype-check determinístico e ponte opcional
  Impeccable (ADR-009) ([#7](https://github.com/LuisCarlosLopes/codesteer-reforge/pull/7),
  [`69ffdc8`](https://github.com/LuisCarlosLopes/codesteer-reforge/commit/69ffdc81e131f32e973b1abb05ec74e339e9357f))

- **release**: Implementa semantic release via Release PR com python-semantic-release
  ([#12](https://github.com/LuisCarlosLopes/codesteer-reforge/pull/12),
  [`46f5407`](https://github.com/LuisCarlosLopes/codesteer-reforge/commit/46f54076ca1e068257f4c5bf7892bc0153185147))

- **schemas**: Atualiza constituição v2 e cria contratos JSON de dados, linhagem e slices
  ([#11](https://github.com/LuisCarlosLopes/codesteer-reforge/pull/11),
  [`c2ee5d8`](https://github.com/LuisCarlosLopes/codesteer-reforge/commit/c2ee5d86f989bd58871da5ac95a5847fdbd6e6b1))

- **ux**: Implementa UI Foundation Kit multi-view, anti-spec-slop e atalhos opt-in
  ([#11](https://github.com/LuisCarlosLopes/codesteer-reforge/pull/11),
  [`c2ee5d8`](https://github.com/LuisCarlosLopes/codesteer-reforge/commit/c2ee5d86f989bd58871da5ac95a5847fdbd6e6b1))

- **v2**: Modern Task-First UX, linhagem 100% de banco de dados, handoff completo zero-pause e
  topologia 6+2 ([#11](https://github.com/LuisCarlosLopes/codesteer-reforge/pull/11),
  [`c2ee5d8`](https://github.com/LuisCarlosLopes/codesteer-reforge/commit/c2ee5d86f989bd58871da5ac95a5847fdbd6e6b1))

### Refactoring

- Desacopla handoff de Thin Slices do CodeSteer Squad AI para qualquer harness
  ([`bebcdcd`](https://github.com/LuisCarlosLopes/codesteer-reforge/commit/bebcdcdb1baa50fa015eec0063a8d16bcc239ee2))

- **agents**: Consolida 6 skills + 2 juízes read-only, portabilidade multi-IDE, exemplo v2 e evals
  ([#11](https://github.com/LuisCarlosLopes/codesteer-reforge/pull/11),
  [`c2ee5d8`](https://github.com/LuisCarlosLopes/codesteer-reforge/commit/c2ee5d86f989bd58871da5ac95a5847fdbd6e6b1))
