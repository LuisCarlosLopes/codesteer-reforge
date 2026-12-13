# Patch de Constituição — Handoff Agnóstico CodeSteer Reforge

Incorporar estas cláusulas permanentes em `constitution.md` do pacote de handoff do projeto alvo antes de iniciar a implementação em qualquer harness, IDE ou fluxo de engenharia.

---

## 1. Invariantes de Domínio Invioláveis (Outcome & Invariant Parity)

1. **`INV-001` (`BR-001` — Alçada Gerencial):**
   - `order.status == 'APPROVED' => (order.total <= customer.available_credit OR order.approved_by_role == 'MANAGER')`.
   - A guarda DEVE existir na camada de domínio/API (`403 ERR_MANAGER_APPROVAL_REQUIRED`) **e** na UI (`WS-001`). Nunca confiar apenas em botão desabilitado no frontend.
2. **`INV-002` (`BR-002` — Inadimplência > 15 dias):**
   - `customer.max_overdue_days > 15 => (order.status != 'APPROVED' OR (order.requires_financial_override == true AND len(order.financial_override_reason.trim()) >= 10))`.
   - Rejeitar aprovação sem justificativa válida com `422 ERR_FINANCIAL_OVERRIDE_REQUIRED`.
3. **`INV-003` (`SH-001` — Margem Líquida Absorvida):**
   - Fórmula inviolável: `net_margin_pct = round(((net_total - cost_total - freight - commission) / net_total) * 100, 2)`.
   - O valor final deve ser congelado no snapshot da aprovação e publicado de forma aditiva no evento `OrderApproved`.

---

## 2. Postura Soberana e Ergonomia *Keyboard-First*

1. Toda tela operacional exportada pelo Reforge (`WS-001`) deve implementar os modos de densidade **`compact`** (padrão) e **`comfortable`**.
2. Grades operacionais devem usar **WAI-ARIA Roving Tabindex** (`j`/`k` e setas) e manter 100% do fluxo principal operável sem mouse.
3. Conflitos de atalho com o navegador (`F2`, `F5`/`Ctrl+R`, `Ctrl+F`, `Ctrl+K`/`Alt+K`, `?`) devem ser mitigados explicitamente com `event.preventDefault()` e proteção `beforeunload` em estado sujo.
4. É **proibido** reverter a consolidação `6 → 1` (`WS-001`) de volta a fluxos modais fragmentados ou popups triplos (`BR-003` aposentado).

---

## 3. Governança de Divergências Intencionais

- Os ADRs `ADR-reforge-DIV-001.md` e `ADR-reforge-DIV-002.md` representam melhorias deliberadamente aprovadas pelos stakeholders no Gate 1/2. Nenhum agente, harness ou desenvolvedor responsável pela arquitetura, implementação ou code review deve revertê-las em nome de "parecer com o legado".
