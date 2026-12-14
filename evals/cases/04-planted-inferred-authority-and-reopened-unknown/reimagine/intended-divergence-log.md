# Registro de Divergências Intencionais (`00-valid-order-release`)

## DIV-001 — Exibição Inline de Inadimplência (> 15 dias) com Slide-Over Drawer
- **Regra de Origem:** `BR-002` (`SCR-003`, `SCR-005`)
- **Antes vs. Depois:** Sai de tela separada para `OverdueBadge` + `RiskPanel` + Slide-Over Drawer, mantendo o bloqueio acima de 15 dias sem justificativa.
- **Aprovação:** `human_gate_1`

## DIV-002 — Absorção Nativa da Planilha de Margem Líquida (`SH-001`)
- **Regra de Origem:** `SH-001` (`SCR-001`, `SCR-004`)
- **Antes vs. Depois:** Substitui planilha Excel externa pelo cálculo nativo em tempo real no `WS-001`.
- **Aprovação:** `human_gate_1`
