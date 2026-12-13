# Julgamento Adversarial — Chesterton Sentinel

- **Projeto:** `legacy-b2b-erp`
- **Workspace(s) Auditado(s):** `WS-001`
- **Data da Auditoria:** `2026-12-13`
- **Status do Verificador Determinístico (`ledger_check.py`):** `PASS`
- **Veredito Final:** `PASS`

---

## 1. Resumo Executivo

A consolidação de 6 telas legadas (`SCR-001` a `SCR-006`) e 1 planilha de *Shadow IT* (`SH-001`) no workspace único `WS-001` preserva integralmente as regras críticas de negócio, impõe guardas de estado concretas em dupla camada (domínio + UI) para prevenir transições ilegais após a eliminação dos modais antigos e apresenta fechamento determinístico de 100% no `ledger_check.py`. Nenhuma lacuna `GAP` aberta ou quebra silenciosa de contrato *downstream* foi encontrada.

---

## 2. Resultado por Vetor Adversarial

| Vetor | Escopo Auditado | Status | Achados Críticos |
| --- | --- | --- | --- |
| V1 — Regras `PRESERVE` na fusão `N → M` | `1` regra `PRESERVE` (`BR-001`) + `2` regras `EVOLVE`/`ABSORB_SHADOW` (`BR-002`, `SH-001`) | `PASS` | `0` |
| V2 — Transições de Estado e `state_guard` | `3` alocações em `WS-001` + comando `ApproveOrder` / `Ctrl+Enter` | `PASS` | `0` |
| V3 — Lacunas `GAP` e Governança `DIV-*` | `4` regras em `rule-ledger.yaml` (`0 GAP`), `2` divergências (`DIV-001`, `DIV-002`), `1` aposentadoria (`BR-003`) | `PASS` | `0` |
| V4 — Contratos *Downstream* (Lei de Hyrum) | Evento `OrderApproved` + schema `orders` + fórmula `SH-001` | `PASS` | `0` |

---

## 3. Rastreabilidade de Guardas de Estado (Domínio × UI)

| Regra | Comando / Superfície | `state_guard` na UI/Protótipo | `state_guard` no Domínio/Invariante | Status |
| --- | --- | --- | --- | --- |
| `BR-001` | `WS-001.RiskPanel + ApproveCommand` | Botão e atalho `Ctrl+Enter` bloqueados para `ANALYST` quando `net_total > available_credit`; liberado para `MANAGER`. | `INV-001` rejeita com `403 ERR_MANAGER_APPROVAL_REQUIRED` se `actor.role != 'MANAGER'`. | `OK` |
| `BR-002` | `WS-001.OverdueBadge + RiskPanel` | Bloqueia aprovação enquanto `max_overdue_days > 15` sem justificativa ≥ 10 caracteres. | `INV-002` rejeita com `422 ERR_FINANCIAL_OVERRIDE_REQUIRED`. | `OK` |
| `SH-001` | `WS-001.MarginBreakdownColumn` | Exibição `read-only` recalculada em tempo real na edição `F2`. | `INV-003` congela snapshot de `net_margin_pct` pela fórmula exata da planilha. | `OK` |

---

## 4. Achados Bloqueantes (Obrigatório quando `BLOCK`)

Nenhum achado bloqueante identificado.

---

## 5. Observações Não-Bloqueantes (Opcional)

- Recomenda-se que a suíte de testes da implementação alvo inclua casos de fronteira exatos (`net_total == available_credit` e `max_overdue_days == 15` vs `16`), já previstos em `characterization-cases.yaml`.

---

## 6. Decisão de Gate 2

- **Autorização para Fase 4 (`slice-packager`):** `AUTORIZADO`
