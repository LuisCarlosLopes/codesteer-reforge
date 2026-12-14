# Reengenharia de UX, Event Storming, OOUX e Orçamento KLM-GOMS

Este guia explica **por que** e **como** o **CodeSteer Reforge** evita a tradução mecânica 1:1 de telas e transforma fluxos legados fragmentados (por exemplo, **10 telas/modais antigos**) em **1 ou 2 workspaces modernos, rápidos e ergonômicos**, sem perder nenhuma regra de negócio.

---

## 1. Por que sistemas legados têm telas demais?

Sistemas desktop e web antigos (VB6, Delphi, WinForms, PHP/ASP clássicos) foram desenhados quase sempre com dois padrões históricos:

1. **Design orientado a tabela (*Verb-Driven CRUD*):** cada tabela do banco ganhava seu próprio formulário (Cadastro de Cliente, Endereços, Limite de Crédito, Consulta de Títulos, Pedido, Itens, Liberação, Faturamento). Para completar **uma única tarefa**, o operador precisava abrir e fechar 6 a 10 janelas.
2. **Antipadrão *Smart UI*:** regras de cálculo, validações fiscais e queries SQL ficavam escondidas dentro de eventos visuais (`Button_Click`, `OnBlur`, `Form_Load`). Por medo de quebrar essas regras escondidas, equipes costumavam apenas "copiar cada tela antiga para React" — preservando a lentidão e a fragmentação no sistema novo.

---

## 2. O que é *Event Storming* (explicado de forma direta)

**Event Storming** (criado por Alberto Brandolini) é uma técnica de modelagem de domínio que **esquece temporariamente telas, menus e tabelas** e foca apenas **no que acontece no negócio em ordem cronológica**.

No Reforge, o agente `flow-synthesizer` aplica uma versão enxuta de *Event Storming* usando apenas **4 blocos**:

| Bloco | O que significa | Exemplo real (Faturamento) |
| --- | --- | --- |
| **Evento de Domínio** *(passado)* | Algo importante que acabou de acontecer no negócio | `PedidoCriado`, `CreditoVerificado`, `PedidoAprovado`, `NotaEmitida` |
| **Comando** *(ação)* | O gatilho que uma pessoa ou sistema dispara | `SolicitarAprovacao`, `AprovarPedido`, `RejeitarPedido` |
| **Política / Invariante** *(regra)* | A regra que autoriza, bloqueia ou reage a um evento | *"Se total > limite disponível, exige aprovação de gerente"* |
| **Read Model** *(visão para decidir)* | **O conjunto exato de dados que o usuário precisa enxergar naquele instante para tomar a decisão** | *Resumo do pedido + limite do cliente + títulos vencidos + margem* |

### O pulo do gato: do *Read Model* para a Consolidação de Telas

```mermaid
flowchart LR
    subgraph Legacy["Legado - 6 Telas Separadas por Tabela"]
        T1["1. Buscar Pedido"]
        T2["2. Abrir Ficha Cliente"]
        T3["3. Abrir Titulos em Aberto"]
        T4["4. Checar Estoque"]
        T5["5. Tela Liberacao Credito"]
        T6["6. Tela Emitir Nota"]
    end

    subgraph EventStorming["Event Storming - Fluxo de Decisao"]
        RM["Read Model Unificado - Pedido + Limite + Inadimplencia + Estoque"]
        CMD["Comando - Aprovar ou Rejeitar Pedido"]
        INV["Invariante - Regra de Alcada e Saldo"]
        EVT["Evento - PedidoAprovado"]
        RM --> CMD
        CMD --> INV
        INV --> EVT
    end

    subgraph ModernUX["Workspace Unico - OOUX"]
        WS["Workspace Liberacao de Pedidos - Lista Lateral + Painel de Risco + Acao em 1 Atalho"]
    end

    Legacy --> EventStorming
    EventStorming --> ModernUX
```

Quando você mapeia o **Read Model**, fica óbvio que o operador não queria "navegar por 6 telas": ele queria **tomar uma decisão informada**. Tudo que alimenta aquela decisão pertence ao mesmo workspace.

---

## 3. Do Event Storming ao OOUX (Processo ORCA)

Depois que o `flow-synthesizer` identifica os *Read Models* e *Comandos*, o agente `ux-consolidator` aplica **OOUX (*Object-Oriented UX* — método ORCA)** para organizar a interface em volta dos **objetos reais do negócio**, e não de menus fragmentados:

1. **O — *Objects* (Objetos centrais):** os agregados principais viram **Object Hubs** (ex.: `Pedido`, `Cliente`, `Fatura`).
2. **R — *Relationships* (Relacionamentos):** conexões navegáveis no mesmo contexto (ex.: dentro do `Pedido`, vejo `Cliente`, `Títulos` e `Itens` em painéis laterais ou abas sem perder o contexto).
3. **C — *Calls-to-Action* (Ações/Comandos):** os *Comandos* do Event Storming viram ações contextuais com atalho de teclado (ex.: `Aprovar`, `Rejeitar`, `Editar Item`).
4. **A — *Attributes* (Atributos):** exatamente os campos do *Read Model* necessários para operar com segurança, divididos em:
   - **Visíveis imediatamente** (críticos para a decisão);
   - **Revelação progressiva (*Progressive Disclosure*)** em *drawers* ou seções recolhíveis (campos raros, auditoria, históricos).

### Padrões Estruturais de Consolidação no Reforge
- **Master-Detail / Split-View:** lista densa à esquerda/topo e detalhe operacional completo no painel principal (elimina idas e vindas entre "Tela de Busca" e "Tela de Edição").
- **Slide-Over Drawers:** substituem pilhas de modais bloqueantes quando é preciso consultar detalhes secundários sem sair do fluxo.
- **Inline Grid Editing & Batch Actions:** substitui o padrão antigo de "clicar na linha → abrir modal → alterar 1 campo → salvar → voltar para a grade".
- **Absorção de *Shadow IT*:** colunas ou conferências que o operador fazia numa planilha Excel paralela passam a existir nativamente como colunas calculadas ou alertas no workspace.

---

## 4. Postura Soberana e Eficiência de *Power Users*

Um erro grave ao modernizar sistemas corporativos é aplicar estética de **aplicativo de consumo** (muito espaço em branco, cards gigantes, tudo escondido em menus de mouse) num sistema que o operador usa **6 a 8 horas por dia**.

O agente `interaction-designer` segue o princípio da **Postura Soberana** (Alan Cooper, *About Face*):

1. **Alta Densidade Informacional com *Density Toggle*:** grades tabulares ricas, cabeçalhos fixos, colunas configuráveis e alternância entre modo `compact` (padrão operacional) e `comfortable`.
2. **Arquitetura *Keyboard-First*:**
   - Todo fluxo principal deve ser executável **100% pelo teclado** (sem forçar alternância constante teclado↔mouse).
   - Uso de **WAI-ARIA Roving Tabindex** em grades e **Command Palette** sensível ao contexto (`Ctrl+K` / `Cmd+K` com fallback `Alt+K`).
   - Suporte a **copy/paste tabular compatível com Excel/CSV**.
3. **Prevenção de Conflitos de Browser:** aplicações desktop antigas usavam teclas de função que colidem com navegadores modernos. A especificação de interação declara explicitamente o tratamento de cada conflito:
   - **`F2`:** interceptar com `preventDefault()` dentro de células de grid para entrar em modo de edição inline.
   - **`F5` / `Ctrl+R`:** interceptar/proteger quando houver *dirty state* não salvo.
   - **`Ctrl+F`:** capturar dentro de grids virtualizados para abrir a busca/filtro real de dados (não apenas o texto visível no DOM).
   - **`?`:** abrir cola rápida de atalhos do workspace.

---

## 5. Orçamento KLM-GOMS (Prova Objetiva de Melhoria)

Não basta "achar que a tela nova ficou melhor". O Reforge mede o ganho ergonômico usando o modelo clássico **KLM-GOMS (*Keystroke-Level Model*)** executado deterministicamente pelo script `scripts/klm_calc.py`.

### Tempos-padrão do modelo KLM utilizados em `klm_calc.py`
| Operador | Significado | Duração Padrão |
| --- | --- | --- |
| `K` | Pressionamento de tecla ou clique simples | `0.28s` (ajustável por perfil, ex.: digitador experiente `0.20s`) |
| `P` | Apontar o mouse para um elemento/botão na tela | `1.10s` |
| `H` | *Homing* — mover a mão entre teclado e mouse | `0.40s` |
| `M` | Preparo mental / decisão ou busca visual entre telas | `1.35s` |
| `W` | Espera de sistema / troca de janela modal / carregamento | Informado por tarefa (ex.: `0.50s`–`2.00s`) |

### Critério de Aprovação no `ux-ergonomics-judge`
Para aprovar uma consolidação `N → M`, o novo workspace deve:
- Reduzir ou manter o tempo KLM estimado frente ao baseline legado (idealmente queda >= 30% em fluxos repetitivos);
- Reduzir trocas de tela/modal e operadores `H` (teclado↔mouse);
- Não introduzir conflitos de atalho não tratados nem perder visibilidade de regras críticas.

---

## 6. Regra do Protótipo Clicável Pré-Código (Gate 2)

Antes que qualquer linha de código de produção seja gerada na stack alvo, o `interaction-designer` produz um **protótipo HTML/JS estático e autocontido** em `.reforge/prototype/index.html` com dados de exemplo realistas e atalhos funcionando.

No **Gate 2 (HITL)**, o usuário ou operador real testa esse protótipo para responder:
1. *"Tudo o que eu precisava ver das antigas 10 telas está aqui sem poluição?"*
2. *"Os atalhos e a sequência de digitação funcionam no meu ritmo de trabalho?"*
3. *"Faltou algum campo ou exceção que eu só fazia na planilha paralela?"*

Ajustar um protótipo HTML antes do código custa minutos; refazer frontend + BFF + testes depois custa dias.

---

## 7. Sistema Visual (`DESIGN.md`), `surface_mode`, `prototype_check.py` e Impeccable Opcional (ADR-009)

Além da consolidação estrutural e do ganho KLM-GOMS, o Reforge garante um piso determinístico de qualidade visual e acessibilidade:

1. **Modos de Superfície (`surface_mode`):** cada workspace em `ux-consolidation-map.yaml` pode declarar `operate` *(padrão — Postura Soberana)*, `read`, `persuade` ou `experience`, evitando impor grades densas em fluxos externos de leitura/conversão sem relaxar o rigor em módulos operacionais.
2. **Contrato Visual (`.reforge/reimagine/DESIGN.md`):** criado antes do HTML (sempre dentro de `.reforge/`, preservando **P3**), define tokens semânticos CSS em `:root`, tipografia com `tabular-nums`, escala de densidade `compact`/`comfortable`, matriz de estados (`empty`, `loading`, `error`, `disabled`, `dirty`), contraste WCAG 2.1 AA (`>= 4.5:1`) e regras anti-slop. No `codesteer-reforge export`, esse `DESIGN.md` segue junto dentro da *Thin Slice* para orientar a implementação na nova stack.
3. **Validador Determinístico (`codesteer-reforge prototype-check` / `scripts/prototype_check.py`):** em Python puro (Linux/Windows/macOS, 0 CDN, 100% offline), audita autocontenção, densidade `compact`/`comfortable` em `operate`, mitigação real de teclado (`preventDefault`/`beforeunload`/ARIA), presença dos `SH-*` declarados, cálculo matemático de contraste WCAG 2.1 AA nos tokens `:root` e higiene anti-slop.
4. **Integração Opcional com [`pbakaus/impeccable`](https://github.com/pbakaus/impeccable):** quando o time já possui o Impeccable instalado (detectado de forma não-bloqueante em `codesteer-reforge doctor`), pode executar `codesteer-reforge prototype-check . --with-impeccable` para somar suas 63 regras determinísticas anti-slop em modo *read-only* sobre `.reforge/prototype/index.html`, ou usar seu vocabulário de refinamento (`critique`, `audit`, `harden`, `clarify`, `polish`) no Gate 2 e na construção do novo app — sempre subordinado ao `klm_calc.py` e ao `ux-ergonomics-judge` em workspaces `operate`.
