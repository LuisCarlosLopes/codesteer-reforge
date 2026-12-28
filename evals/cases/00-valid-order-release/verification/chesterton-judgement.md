# Julgamento Adversarial — Chesterton Sentinel

- **Projeto:** `legacy-b2b-erp`
- **Workspace(s) Auditado(s):** `WS-001`
- **Fatias Auditadas:** `000-foundation`, `001-order-release`
- **Data da Auditoria:** `2026-12-20`
- **Status do Verificador Determinístico (`ledger_check.py` — 8 Invariantes):** `PASS`
- **Veredito Final:** `PASS`

---

## 1. Resumo Executivo

A consolidação de 6 telas legadas (`SCR-001` a `SCR-006`), 5 tabelas legadas (`usr_acesso`, `cli_cad`, `ped_cab`, `ped_item`, `fin_duplicatas`), 1 stored procedure (`sp_check_overdue`) e 1 planilha de *Shadow IT* (`SH-001`) no workspace multi-view `WS-001` preserva integralmente todas as regras críticas de negócio, fórmulas matemáticas (`CALC-001`, `CALC-002`, `CALC-003`), estados da máquina de estados `Order` (`PENDING_RELEASE -> APPROVED | REJECTED`), integridade referencial de banco de dados e cobertura de 100% nas fatias verticais (`000-foundation` e `001-order-release`). Nenhuma lacuna `GAP`, perda silenciosa de precisão ou quebra de contrato *downstream* foi encontrada.

---

## 2. Resultado por Vetor Adversarial

| Vetor | Escopo Auditado | Status | Achados Críticos |
| --- | --- | --- | --- |
| V1 — Regras `PRESERVE`, `EVOLVE`, `ABSORB_SHADOW` e `RETIRE` | `BR-001` (`PRESERVE`), `BR-002` (`EVOLVE` / `DIV-001`), `SH-001` (`ABSORB_SHADOW` / `DIV-002`), `BR-003` (`RETIRE`) | `PASS` | `0` |
| V2 — Transições de Estado, `state_guard` e Fórmulas | Máquina `Order` (0 estados órfãos), `CALC-001..003` (`HALF_UP`), guardas de domínio + UI | `PASS` | `0` |
| V3 — Fidelidade de Dados e Integridade Referencial (Inv. 6 e 7) | 45/45 colunas legadas mapeadas em `column_lineage`, 0 perdas de precisão/tamanho, todas as FKs e views válidas | `PASS` | `0` |
| V4 — Fechamento de Fatias e Contratos *Downstream* (Inv. 8) | DAG `000-foundation -> 001-order-release`, `001-order-release.openapi.yaml` (`BearerAuth`), `events.schema.json` (`OrderApproved`) | `PASS` | `0` |

---

## 3. Rastreabilidade de Guardas de Estado (Domínio × UI)

| Regra | Superfície Alvo | Guarda na UI/Protótipo | Guarda Autoritativa no Domínio/API | Status |
| --- | --- | --- | --- | --- |
| `BR-001` | `WS-001.RiskDrawer + ApproveAction` | Botão `Aprovar Pedido` desabilitado para `ANALYST` quando `net_total > available_credit`, com aviso claro de alçada gerencial. | `POST /api/v1/orders/{orderId}/approve` retorna `403 ERR_MANAGER_APPROVAL_REQUIRED` se `actor.role != 'MANAGER'`. | `OK` |
| `BR-002` | `WS-001.OverdueAlert + RiskDrawer` | Bloqueia aprovação enquanto `max_overdue_days > 15` sem justificativa financeira `>= 10` caracteres. | `POST /api/v1/orders/{orderId}/approve` retorna `422 ERR_FINANCIAL_OVERRIDE_REQUIRED`. | `OK` |
| `SH-001` | `WS-001.MarginBreakdownPanel` | Painel somente leitura recalculado em tempo real conforme `CALC-001..003`. | `PATCH /api/v1/orders/{orderId}/discount` e `approve` congelam `net_total`, `commission` e `net_margin_pct` (`HALF_UP`, 2 casas). | `OK` |

---

## 4. Achados Bloqueantes

Nenhum achado bloqueante identificado.

---

## 5. Decisão de Gate 2

- **Autorização para Handoff Completo (`codesteer-reforge export`):** `AUTORIZADO`
