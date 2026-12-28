Feature: Absorcao Nativa da Planilha de Margem Liquida (SH-001 / DIV-002)
  Garante que o calculo de total liquido (CALC-001), comissao (CALC-002) e margem liquida (CALC-003)
  reproduz exatamente a formula historica da planilha Excel comercial no WS-001.

  @outcome-parity @intended-divergence @DIV-002 @SH-001
  Scenario: Calcular margem liquida identica a planilha de referencia
    Given um pedido com gross_total igual a 20000.00 e discount_pct igual a 5.00
    And o net_total calculado por CALC-001 e 19000.00
    And o cost_total e 12200.00, freight e 850.00 e commission calculada por CALC-002 e 950.00
    When o Read Model do workspace "WS-001" calcula a margem liquida (CALC-003)
    Then net_margin_pct deve ser exatamente 26.32

  @outcome-parity @intended-divergence @DIV-002 @SH-001
  Scenario: Recalcular margem liquida ao ajustar desconto no painel do pedido
    Given o pedido "PED-2026-1041" com gross_total igual a 20000.00 esta aberto no Slide-Over Drawer de "WS-001"
    When o operador ajusta o desconto comercial para 10.00% e confirma o recalculo
    Then net_total deve atualizar para 18000.00 e commission para 900.00
    And o painel de composicao financeira deve exibir net_margin_pct igual a 22.50 em modo somente leitura
