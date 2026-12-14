Feature: Absorcao de Margem Liquida SH-001 (Eval 00)

  @outcome-parity @intended-divergence @DIV-002 @SH-001
  Scenario: Calcular margem liquida identica a planilha de referencia
    Given net_total igual a 19000.00, cost_total igual a 12200.00, freight igual a 850.00 e commission igual a 950.00
    When o workspace calcula a margem liquida
    Then net_margin_pct deve ser exatamente 26.32
