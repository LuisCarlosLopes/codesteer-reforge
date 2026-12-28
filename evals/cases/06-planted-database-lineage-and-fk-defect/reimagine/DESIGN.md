# DESIGN.md — Sistema Visual de Referência (`WS-001` — Central de Liberação de Pedidos)

- **Workspace:** `WS-001` — Central de Liberação de Pedidos
- **Perfil de Experiência (`ux_profile`):** `modern-saas` sobre *UI Foundation Kit*
- **Estrutura de Navegação (`navigation_shell`):** `sidebar` multi-view (`Visão Geral`, `Liberação de Pedidos`, `Clientes & Crédito`)
- **Protótipo de Referência:** `prototype/index.html` (+ `tokens.css`, `components.css`, `app_shell.js`, `prototype-data.js`)
- **Acessibilidade Alvo:** WCAG 2.1 AA (contraste de texto normal `>= 4.5:1`, foco visível via `:focus-visible`, navegação nativa por teclado sem sequestro de atalhos do navegador)

---

## 1. Direção Visual, *Modern Task-First UX* e Anti-Slop

- **Princípio regente:** clareza hierárquica, escaneabilidade imediata e decisão em contexto — o analista enxerga fila, risco de crédito, inadimplência e margem líquida na mesma superfície com painel lateral (*Slide-Over Drawer*), sem janelas bloqueantes e sem planilhas paralelas.
- **Zero *Spec/AI Slop* visível na interface:**
  - É proibido exibir códigos internos de especificação (`BR-*`, `SH-*`, `WS-*`, `SCR-*`, `DIV-*`), códigos técnicos de erro (`ERR_*`), jargão KLM ou nomes de coluna em `snake_case` no texto visível do produto;
  - A rastreabilidade de regras e *Shadow IT* vive exclusivamente em atributos semânticos invisíveis (`data-reforge-rule`, `data-reforge-shadow`) e no painel recolhido `[data-reforge-inspector]`;
  - Atalhos de teclado customizados são estritamente *opt-in* (`keyboard_shortcuts: []` neste projeto), preservando 100% dos atalhos nativos do navegador (`Ctrl+F`, `F5`, `Ctrl+R`).
- **Higiene visual:**
  - Zero dependências de CDN ou fontes externas;
  - Alinhamento numérico consistente com `font-variant-numeric: tabular-nums` em valores monetários e percentuais;
  - Anéis de foco nítidos com `:focus-visible` (nunca remover foco sem substituto equivalente).

---

## 2. Tokens Semânticos de Cor (`prototype/tokens.css`)

| Token | Valor | Papel Semântico | Contraste Alvo |
| --- | --- | --- | --- |
| `--bg-app` | `#f5f7fb` | Fundo geral da aplicação | Superfície neutra limpa |
| `--bg-surface` | `#ffffff` | Superfície principal de tabelas, cards e drawer | Base para `--text-primary` (`17.85:1`) |
| `--bg-subtle` | `#f8fafc` | Cabeçalhos de tabela e blocos auxiliares | Base para `--text-secondary` (`7.58:1` sobre `#ffffff`) |
| `--border` | `#e2e8f0` | Divisórias sutis de tabela e painéis | Separação limpa |
| `--border-strong` | `#94a3b8` | Bordas de controles e inputs ativos | Leitura clara em monitores corporativos |
| `--text-primary` | `#0f172a` | Títulos, nomes e valores principais | `>= 16.0:1` |
| `--text-secondary` | `#475569` | Metadados, subtítulos e legendas | `7.58:1` sobre `--bg-surface` |
| `--text-muted` | `#526075` | Informações terciárias | `>= 6.0:1` sobre `--bg-surface` |
| `--accent` / `--accent-text` | `#1d4ed8` / `#ffffff` | Ação primária e item ativo de navegação | `6.70:1` (`>= 4.5:1`) |
| `--ok-bg` / `--ok-text` | `#dcfce7` / `#166534` | Pedido apto para liberação / margem saudável | `6.49:1` (`>= 4.5:1`) |
| `--warn-bg` / `--warn-text` | `#fef3c7` / `#92400e` | Pedido aguardando alçada gerencial | `6.37:1` (`>= 4.5:1`) |
| `--danger-bg` / `--danger-text` | `#fee2e2` / `#991b1b` | Pendência financeira (> 15 dias) / rejeição | `6.80:1` (`>= 4.5:1`) |
| `--info-bg` / `--info-text` | `#e0f2fe` / `#075985` | Indicadores financeiros e margem calculada | `6.59:1` (`>= 4.5:1`) |

---

## 3. Tipografia e Espaçamento

- **Família Sans (sistema, 0 CDN):** `-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif`
- **Família Numérica / Mono:** `ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace` com `font-variant-numeric: tabular-nums`
- **Escala padrão `modern-saas`:** `--font-size-base: 14px`, `--row-pad-y: 12px`, `--row-pad-x: 16px`, `--card-pad: 20px`, `--radius-md: 10px`.

---

## 4. Matriz de Estados Obrigatórios da Interface

| Estado | Comportamento Visual e Operacional Obrigatório |
| --- | --- |
| **Normal / Ativo** | Navegação lateral fixa + área principal com indicadores, busca/filtro e tabela de pedidos; clique na linha abre o *Slide-Over Drawer* sem perder posição nem filtros. |
| **Vazio (*Empty State*)** | Mensagem humana orientando a ajustar a busca ou limpar filtros com ação direta. |
| **Carregamento (*Loading*)** | Esqueleto estável de linhas preservando altura da grade sem *layout shift*. |
| **Bloqueado por Alçada ou Inadimplência** | Botão de aprovação desabilitado com explicação clara em linguagem de negócio (ex.: requer aprovação gerencial ou justificativa financeira mínima de 10 caracteres). |
| **Erro de Validação / Rede** | Banner inline com `--danger-bg`/`--danger-text`, preservando filtros e texto digitado pelo usuário. |
