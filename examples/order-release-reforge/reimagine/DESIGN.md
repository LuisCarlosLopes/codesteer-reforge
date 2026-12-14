# DESIGN.md — Sistema Visual de Referência (`WS-001` — Liberação de Pedidos)

- **Workspace:** `WS-001` — Workspace de Liberação de Pedidos
- **Modo de Superfície (`surface_mode`):** `operate` (Postura Soberana — uso contínuo 6–8h/dia por analistas financeiros e gerentes comerciais)
- **Protótipo de Referência:** `prototype/index.html`
- **Acessibilidade Alvo:** WCAG 2.1 AA (texto normal `>= 4.5:1`, texto grande e controles `>= 3.0:1`, operação 100% *keyboard-first*)

---

## 1. Direção Visual e Princípios Anti-Slop

- **Princípio regente:** precisão operacional, escaneabilidade imediata e contenção visual — os dados financeiros (total, limite disponível, inadimplência e margem líquida `SH-001`) conduzem a hierarquia, nunca ornamentos ou cards decorativos.
- **Anti-slop obrigatório:**
  - Proibido usar gradientes decorativos, cards aninhados em cards ou excesso de espaço em branco que force rolagem horizontal/vertical em operação normal;
  - Proibido usar cinza de baixo contraste sobre fundo colorido;
  - Toda coluna numérica, monetária ou percentual deve aplicar `font-variant-numeric: tabular-nums` e alinhamento à direita para comparação vertical instantânea;
  - Anéis de foco (`:focus-visible`) devem ser nítidos e nunca removidos com `outline: none` sem substituto equivalente.

---

## 2. Tokens Semânticos de Cor (`:root`)

| Token | Valor | Papel Semântico | Contraste Alvo |
| --- | --- | --- | --- |
| `--bg-app` | `#f4f6f8` | Fundo geral da aplicação | Superfície neutra fria |
| `--bg-surface` | `#ffffff` | Superfície principal de grade e painéis | Base para `--text-primary` (`17.85:1`) |
| `--bg-subtle` | `#f8fafc` | Cabeçalhos de tabela e blocos secundários | Base para `--text-secondary` (`7.58:1` sobre `#ffffff`) |
| `--bg-hover` | `#eff6ff` | Realce de hover na grade operacional | Sutil sem perder leitura |
| `--bg-selected` | `#dbeafe` | Linha ativa selecionada | Diferenciação clara do foco |
| `--border` | `#d8e0ea` | Divisórias sutis de grade e painéis | Separador discreto |
| `--border-strong` | `#94a3b8` | Bordas de controles e inputs ativos | Visível em monitores corporativos |
| `--text-primary` | `#0f172a` | Texto principal e valores críticos | `17.85:1` sobre `--bg-surface` (`16.48:1` sobre `--bg-app`) |
| `--text-secondary` | `#475569` | Metadados e rótulos auxiliares | `7.58:1` sobre `--bg-surface` |
| `--accent` | `#1d4ed8` | Ação primária e anel de foco | `>= 4.5:1` com texto branco (`#ffffff`) |
| `--ok-bg` / `--ok-text` | `#dcfce7` / `#166534` | Pedido apto / margem saudável | `6.49:1` (`>= 4.5:1`) |
| `--warn-bg` / `--warn-text` | `#fef3c7` / `#92400e` | Alçada gerencial (`BR-001`) / atenção | `6.37:1` (`>= 4.5:1`) |
| `--danger-bg` / `--danger-text` | `#fee2e2` / `#991b1b` | Bloqueio por atraso (`BR-002`) / erro | `6.80:1` (`>= 4.5:1`) |
| `--info-bg` / `--info-text` | `#e0f2fe` / `#075985` | Contexto de risco e *Shadow IT* (`SH-001`) | `6.59:1` (`>= 4.5:1`) |

---

## 3. Tipografia e Escala de Densidade

- **Família Sans (sistema, 0 CDN):** `-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif`
- **Família Mono / Numérica:** `ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace` com `font-variant-numeric: tabular-nums`
- **Modos de Densidade:**
  - `compact` *(padrão operacional)*: `--font-size-base: 13px`, `--row-pad-y: 6px`, `--row-pad-x: 10px`, `--panel-gap: 10px`, `--card-pad: 12px`.
  - `comfortable` *(alternativa acessível)*: `--font-size-base: 14px`, `--row-pad-y: 11px`, `--row-pad-x: 14px`, `--panel-gap: 16px`, `--card-pad: 16px`.

---

## 4. Matriz de Estados Obrigatórios da Interface

| Estado | Comportamento Visual e Operacional Obrigatório |
| --- | --- |
| **Normal / Ativo** | Grade densa à esquerda + painel de decisão à direita; linha ativa com `tabindex="0"` (*Roving Tabindex*). |
| **Vazio (*Empty State*)** | Mensagem clara indicando filtro sem resultados e ação direta para limpar filtros (`Esc` ou botão explícito). |
| **Carregamento (*Loading*)** | Esqueleto discreto mantendo dimensões estáveis da grade (sem *layout shift*). |
| **Bloqueado por `state_guard`** | Botão/atalho desabilitado com explicação específica da regra (`BR-001` ou `BR-002`) e próximo passo objetivo (ex.: exigir justificativa ou perfil `MANAGER`). |
| **Erro de Validação / Rede** | Banner inline com `--danger-bg`/`--danger-text`, sem apagar dados digitados pelo operador. |
| **Edição Pendente (*Dirty State*)** | Indicador explícito de alteração não salva + proteção `beforeunload` contra `F5`/`Ctrl+R`. |

---

## 5. Consumo na Nova Stack (Handoff)

- Ao implementar a *Thin Slice* no repositório alvo, mapeie os tokens `:root` acima para o sistema de estilo da stack escolhida (CSS Variables, Tailwind theme tokens, Design Tokens JSON ou tema nativo).
- Preserve integralmente o modo `operate` (densidade `compact` + `comfortable`, *keyboard-first* e visibilidade de `BR-001`, `BR-002` e `SH-001`); qualquer refinamento visual posterior deve manter o ganho validado em `klm-budget.yaml`.
