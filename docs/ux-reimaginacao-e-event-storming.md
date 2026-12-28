# Reengenharia de UX Moderna (*Modern Task-First UX*), Event Storming, OOUX e UI Foundation Kit

Este guia explica como o **CodeSteer Reforge v2** elimina a tradução mecânica 1:1 de telas legadas e transforma fluxos fragmentados (por exemplo, **6 a 10 janelas/modais antigos**) em **uma aplicação web moderna multi-view centrada na tarefa**, limpa, acessível (WCAG AA), **livre de *AI/Spec Slop*** e validada em navegador antes de escrever a primeira linha de código de produção.

---

## 1. Por que sistemas legados têm telas demais (e por que a v2 superou o dogma *keyboard-first*)

Sistemas legados (VB6, Delphi, WinForms, PHP/ASP clássicos) acumulam dois problemas estruturais:
1. **Design orientado a tabela (*Verb-Driven CRUD*):** cada tabela do banco virava uma janela isolada (Cliente, Limite, Títulos, Estoque, Pedido, Liberação), forçando o operador a abrir e fechar várias telas para uma única decisão.
2. **Antipadrão *Smart UI*:** validações e cálculos moravam dentro de eventos visuais (`Button_Click`, `OnExit`, `Form_Load`), induzindo equipes a copiar cada tela 1:1 por medo de quebrar regras ocultas.

Por outro lado, impor uma única postura rígida (*keyboard-first* com atalhos artificiais como `j`/`k`, `F2` ou interceptação de `Ctrl+F` em toda aplicação) também cria fricção quando os usuários reais trabalham em fluxos modernos com mouse + teclado nativo do navegador. Por isso, o **Reforge v2** adota **Modern Task-First UX**:
- **Ergonomia guiada pela tarefa e pelo Briefing de UX do usuário** (nunca por dogma estético);
- **Consolidação real `N → M`** comprovada pela redução de `screen_switches` e passos redundantes;
- **Acessibilidade web nativa obrigatória** (`Tab`, `Shift+Tab`, `Enter`, `Escape`, `:focus-visible`, landmarks semânticos e contraste WCAG 2.1 AA);
- **Atalhos de teclado customizados 100% *opt-in***;
- **Zero *Spec/AI Slop* visível na interface**.

---

## 2. *Event Storming* Leve → *Read Models* → OOUX (ORCA)

O Reforge parte da pergunta *"o que o usuário precisa enxergar e decidir?"* em vez de *"quais telas existiam?"*:

| Bloco (*Event Storming*) | Significado | Exemplo real (Liberação de Pedidos) |
| --- | --- | --- |
| **Evento de Domínio** | Fato relevante já ocorrido no negócio | `PedidoCriado`, `CreditoVerificado`, `PedidoAprovado` |
| **Comando** | Ação disparada por pessoa ou sistema | `AprovarPedido`, `RejeitarPedido`, `AjustarDesconto` |
| **Política / Invariante** | Regra que autoriza, calcula ou bloqueia | *"Se total > limite disponível ou inadimplência > 15 dias, exige alçada de gerente"* |
| **Read Model** | Conjunto exato de informações necessárias para decidir naquele instante | *Pedido + limite disponível + títulos vencidos + margem líquida* |

```mermaid
flowchart LR
    subgraph Legacy["Legado - 6 Telas Separadas por Tabela"]
        T1["1. Buscar Pedido"]
        T2["2. Ficha do Cliente"]
        T3["3. Titulos em Aberto"]
        T4["4. Estoque"]
        T5["5. Liberacao Credito"]
        T6["6. Planilha Margem (Shadow IT)"]
    end

    subgraph EventStorming["Event Storming - Momento de Decisao"]
        RM["Read Model Unificado - Pedido + Risco + Margem"]
        CMD["Comando - Aprovar ou Rejeitar"]
        INV["Invariante - Alcada e Inadimplencia"]
        RM --> CMD --> INV
    end

    subgraph ModernUX["Modern Task-First UX - App Multi-View OOUX"]
        WS["App Shell (Sidebar/Topbar) - Fila Operacional + Detalhe Contextual + Drawers"]
    end

    Legacy --> EventStorming --> ModernUX
```

Sobre os *Read Models*, a skill **`ux-reimaginer`** aplica **OOUX (método ORCA)** — **O**bjects (Object Hubs), **R**elationships (conexões navegáveis sem perder contexto), **C**alls-to-Action (ações contextuais) e **A**ttributes (dados críticos imediatos + *Progressive Disclosure* em drawers/abas) — e grava `reimagine/ux-consolidation-map.yaml` em uma única passagem limpa.

---

## 3. Perfis de UX, Modos de Superfície e *App Shell*

Em `reimagine/ux-consolidation-map.yaml`, cada projeto e workspace escolhe conscientemente sua identidade operacional conforme o **Briefing de Visão de UX** coletado na Fase 1:

- **Perfis UX (`ux_profile`):**
  - `modern-saas` *(padrão)*: visual SaaS contemporâneo equilibrado, espaçamento confortável, cards de KPI sóbrios, tabela limpa e painel/drawer de detalhe;
  - `executive-clean`: foco gerencial/analítico com hierarquia clara e leitura rápida;
  - `guided-workflow`: fluxos assistidos por etapas, formulários progressivos e validação contextual;
  - `dense-operations`: alta densidade informacional com alternância `compact` / `comfortable` para mesas de operação intensiva (evolução opt-in da antiga Postura Soberana).
- **Modos de Superfície (`surface_mode`):** `operate` *(padrão)*, `read`, `persuade` ou `experience`.
- **Shell de Navegação (`navigation_shell`):** `sidebar` *(padrão)*, `topbar` ou `focused`, renderizando rotas reais multi-view (`#/fila`, `#/clientes`, `#/configuracoes`, etc.) a partir das `views` declaradas no mapa de consolidação.

---

## 4. Atalhos de Teclado Estritamente *Opt-In*

No Reforge v2, **nenhum atalho customizado é imposto por padrão**:

1. **Sem solicitação explícita no Briefing de UX (`keyboard_shortcuts` vazio):**
   - A aplicação oferece navegação web nativa completa (`Tab`, `Enter`, `Space`, `Escape`, foco visível com `:focus-visible`, `aria-label` e landmarks `<header>`, `<nav>`, `<main>`).
   - É **estritamente proibido** sequestrar atalhos nativos do navegador (`Ctrl+F`, `F5`, `Ctrl+R`). O validador determinístico `prototype_check.py` falha imediatamente com **`PROTO_UNREQUESTED_BROWSER_HIJACK`** se detectar `preventDefault()` não solicitado nessas teclas.
   - Evita-se poluição visual com dezenas de badges `<kbd>` espalhados pela tela (`PROTO_EXCESSIVE_KBD_CLUTTER`).
2. **Quando o usuário solicita atalhos *opt-in* explicitamente:**
   - Os atalhos são declarados em `ux-consolidation-map.yaml`;
   - Apenas esses atalhos declarados exigem mitigação explícita de conflito com o navegador (`preventDefault()` / guarda `beforeunload` para estado sujo) e documentação discreta.

---

## 5. *UI Foundation Kit* (`scaffold-prototype` + `preview`)

Para evitar que cada LLM gere HTML monolítico inconsistente do zero, o Reforge v2 embarca o ***UI Foundation Kit*** 100% offline em `codesteer_reforge/ui_kit/`:

- `tokens.css`: sistema de design tokens semânticos em `:root` com contraste validado WCAG 2.1 AA (`>= 4.5:1`), `font-variant-numeric: tabular-nums` e suporte a tema/densidade;
- `components.css`: biblioteca de componentes modernos (App Shell, sidebar/topbar responsiva, filtros, tabela limpa, master-detail, drawers, modais, badges semânticos, estados `empty`/`loading`/`error`/`disabled`/`dirty` e widget recolhido `[data-reforge-inspector]`);
- `app_shell.js`: roteador hash multi-view, gerenciamento de estado local de simulação, controle de drawer/modal acessível e painel recolhido **`Reforge Preview Tools`**;
- `icons.py`: ícones SVG inline leves (zero CDN, zero fontes externas);
- `scaffolder.py` + `preview_server.py`: geram `.reforge/prototype/` e servem localmente em `127.0.0.1` em Python puro.

```bash
# 1. Gerar base multi-view moderna a partir de reimagine/ux-consolidation-map.yaml
codesteer-reforge scaffold-prototype --repo /caminho/do/legado

# 2. Customizar apenas os dados e interações de domínio em .reforge/prototype/app.js e index.html
# 3. Validar deterministicamente (0 CDN, zero Spec Slop, WCAG AA, multi-view)
codesteer-reforge prototype-check /caminho/do/legado --strict

# 4. Abrir no navegador para aprovação humana no Gate 2 (somente loopback 127.0.0.1)
codesteer-reforge preview --repo /caminho/do/legado --port 8765
```

---

## 6. Zero *Spec/AI Slop* na UI, Rastreabilidade Invisível `data-reforge-*` e Widget `[data-reforge-inspector]`

Um protótipo apresentado ao cliente no Gate 2 deve parecer **um produto real de software**, nunca um rascunho técnico de engenharia reversa:

1. **Proibição determinística de *Spec Slop* visível (`PROTO_VISIBLE_SPEC_SLOP`):**
   O `scripts/prototype_check.py` extrai o texto visível da UI do produto (ignorando `<script>`, `<style>` e o widget isolado `[data-reforge-inspector]`) e **bloqueia** qualquer ocorrência de:
   - Códigos internos do Reforge (`BR-001`, `SH-001`, `SCR-001`, `DIV-001`, `WS-001`);
   - Jargão interno de especificação (`KLM:`, `Roving Tabindex`, `state_guard`, `beforeunload`);
   - Códigos internos de erro (`ERR_*`);
   - Identificadores técnicos em `snake_case` (como `net_total`, `discount_pct`, `financial_override_reason` ou termos `(snake_case)`).
2. **Rastreabilidade determinística invisível (`data-reforge-*`):**
   Em vez de imprimir `SH-001` ou `BR-002` na tela, o protótipo usa atributos HTML silenciosos nos elementos de domínio:
   - `data-reforge-shadow="SH-001"` — comprova que a regra de *Shadow IT* absorvida está presente na UI;
   - `data-reforge-rule="BR-002"` — vincula o elemento/validação à regra do ledger.
3. **Widget Isolado Recolhido (`[data-reforge-inspector]` — *Reforge Preview Tools*):**
   Controles exclusivos da revisão do Gate 2 (como trocar perfil simulado `Analista` / `Gerente`, alternar estados `vazio`/`erro` ou inspecionar quais regras/Shadow IT estão mapeados na tela) vivem dentro de um drawer/botão discreto e recolhido por padrão marcado com `data-reforge-inspector`. Assim, a interface do produto fica 100% limpa e pronta para validação real.

---

## 7. Orçamento KLM-GOMS e Juiz `ux-quality-judge` (100% Read-Only)

- **`scripts/klm_calc.py`:** mede a redução real de tempo operacional ($K, P, H, M, W$) e de trocas de tela (`screen_switches`) frente ao baseline legado, sem punir interações naturais com mouse quando o fluxo consolidado entrega ganho claro ao usuário.
- **`ux-quality-judge` (100% read-only):** substitui o antigo `ux-ergonomics-judge` na v2. Avalia em paralelo ao `chesterton-sentinel`:
  1. Consolidação real `N → M` e queda de `screen_switches`;
  2. Clareza do *App Shell* e navegação multi-view funcional;
  3. Ausência total de *Spec/AI Slop* visível (`prototype-check --strict` limpo);
  4. Acessibilidade web nativa (WCAG 2.1 AA, foco visível, semântica) e conformidade com `DESIGN.md`;
  5. Mitigação correta apenas para atalhos *opt-in* declarados (e zero sequestro não solicitado do browser).
- **Integração Opcional com [`pbakaus/impeccable`](https://github.com/pbakaus/impeccable):** permanece suportada em modo *read-only* via `codesteer-reforge prototype-check . --with-impeccable` quando instalada, sem ser dependência obrigatória.
