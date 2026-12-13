Feature: Controle de Credito e Inadimplencia (Eval 00)

  @outcome-parity @invariant @BR-001
  Scenario: Bloquear operador comum acima do limite
    Given um pedido com net_total igual a 28500.00 e available_credit igual a 20000.00
    And o operador possui papel "ANALYST"
    When o operador dispara ApproveOrder
    Then o comando e rejeitado com "ERR_MANAGER_APPROVAL_REQUIRED"

  @outcome-parity @invariant @BR-001
  Scenario: Permitir aprovacao por MANAGER acima do limite
    Given um pedido com net_total igual a 28500.00 e available_credit igual a 20000.00
    And o operador possui papel "MANAGER"
    When o operador dispara ApproveOrder
    Then o pedido transita para "APPROVED"

  @intended-divergence @invariant @DIV-001 @BR-002
  Scenario: Exibir inadimplencia > 15 dias no workspace e exigir justificativa
    Given um cliente com max_overdue_days igual a 22
    When o operador tenta aprovar sem justificativa financeira
    Then o workspace exibe o alerta no RiskPanel e bloqueia com "ERR_FINANCIAL_OVERRIDE_REQUIRED"
