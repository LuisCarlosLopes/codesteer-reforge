Feature: Controle de Credito, Alcada Gerencial e Inadimplencia (WS-001)
  Garante paridade de resultado e invariantes de estado para BR-001 (PRESERVE)
  e BR-002 (EVOLVE / DIV-001) apos consolidacao de SCR-001..SCR-006 em WS-001.

  @outcome-parity @invariant @BR-001
  Scenario: Bloquear operador comum acima do limite
    Given um pedido "PED-2026-1042" em estado "PENDING_RELEASE" com net_total igual a 28500.00
    And o cliente possui available_credit igual a 20000.00 e max_overdue_days igual a 0
    And o operador autenticado possui papel "ANALYST"
    When o operador dispara o comando ApproveOrder para "PED-2026-1042"
    Then o comando deve ser rejeitado com erro "ERR_MANAGER_APPROVAL_REQUIRED"
    And o estado do pedido "PED-2026-1042" deve permanecer "PENDING_RELEASE"
    And nenhum evento "OrderApproved" deve ser publicado em "domain_outbox"

  @outcome-parity @invariant @BR-001
  Scenario: Permitir aprovacao por MANAGER acima do limite
    Given um pedido "PED-2026-1042" em estado "PENDING_RELEASE" com net_total igual a 28500.00
    And o cliente possui available_credit igual a 20000.00 e max_overdue_days igual a 0
    And o operador autenticado possui papel "MANAGER"
    When o operador dispara o comando ApproveOrder para "PED-2026-1042"
    Then o pedido "PED-2026-1042" deve transitar para o estado "APPROVED"
    And o campo approved_by_role deve ser registrado como "MANAGER"
    And o evento "OrderApproved" deve ser gravado em "domain_outbox" com o snapshot de margem liquida

  @outcome-parity @invariant @BR-001
  Scenario: Rejeitar pedido pendente com motivo obrigatorio
    Given um pedido "PED-2026-1042" em estado "PENDING_RELEASE"
    And o operador autenticado possui papel "ANALYST"
    When o operador dispara o comando RejectOrder com rejection_reason "Cliente solicitou revisao comercial dos itens"
    Then o pedido "PED-2026-1042" deve transitar para o estado "REJECTED"
    And os campos rejected_by_user_id e rejection_reason devem ser persistidos

  @intended-divergence @invariant @DIV-001 @BR-002
  Scenario: Exibir inadimplencia > 15 dias no workspace e exigir justificativa
    Given um pedido "PED-2026-1043" em estado "PENDING_RELEASE" com net_total igual a 12000.00
    And o cliente possui available_credit igual a 50000.00 e max_overdue_days igual a 22
    And o operador autenticado possui papel "ANALYST" no workspace "WS-001"
    When o operador tenta aprovar "PED-2026-1043" sem preencher justificativa financeira
    Then o workspace exibe o alerta de inadimplencia no painel lateral sem trocar de tela
    And o comando ApproveOrder deve ser bloqueado com erro "ERR_FINANCIAL_OVERRIDE_REQUIRED"
    When o operador consulta os titulos vencidos no Slide-Over Drawer e registra a justificativa "Cliente enviou comprovante TED em compensacao"
    And dispara novamente o comando ApproveOrder
    Then o pedido "PED-2026-1043" deve transitar para "APPROVED" com requires_financial_override igual a true
