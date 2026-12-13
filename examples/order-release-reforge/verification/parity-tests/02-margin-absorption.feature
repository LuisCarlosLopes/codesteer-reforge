Feature: Absorcao Nativa da Planilha de Margem Liquida (SH-001 / DIV-002)
  Garante que o calculo de margem liquida nativo no WS-001 reproduz exatamente
  a formula historica da planilha Excel comercial, inclusive em edicao inline (F2).

  @outcome-parity @intended-divergence @DIV-002 @SH-001
  Scenario: Calcular margem liquida identica a planilha de referencia
    Given um pedido com gross_total igual a 20000.00 e discount_pct igual a 5.00
    And o net_total calculado e 19000.00
    And o cost_total e 12200.00, freight e 850.00 e commission e 950.00
    When o Read Model do workspace "WS-001" calcula a margem liquida
    Then net_margin_pct deve ser exatamente 26.32

  @keyboard-ergonomics @intended-divergence @DIV-002 @SH-001
  Scenario: Recalcular margem liquida em tempo real ao editar desconto via F2
    Given o pedido "PED-2026-1041" esta selecionado na grade do workspace "WS-001" com Roving Tabindex ativo
    When o operador pressiona "F2" para editar o desconto inline para 10.00%
    And confirma com "Enter"
    Then o browser nao executa acao nativa de F2 por conta de preventDefault
    And a coluna read-only MarginBreakdownColumn atualiza imediatamente o percentual de margem liquida
