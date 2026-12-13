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
    And nenhum evento "OrderApproved" deve ser publicado

  @outcome-parity @invariant @BR-001
  Scenario: Permitir aprovacao por MANAGER acima do limite
    Given um pedido "PED-2026-1042" em estado "PENDING_RELEASE" com net_total igual a 28500.00
    And o cliente possui available_credit igual a 20000.00 e max_overdue_days igual a 0
    And o operador autenticado possui papel "MANAGER"
    When o operador dispara o comando ApproveOrder para "PED-2026-1042"
    Then o pedido "PED-2026-1042" deve transitar para o estado "APPROVED"
    And o campo approved_by_role deve ser registrado como "MANAGER"
    And o evento "OrderApproved" deve ser publicado com o snapshot de margem liquida

  @intended-divergence @invariant @DIV-001 @BR-002
  Scenario: Exibir inadimplencia > 15 dias no workspace e exigir justificativa
    Given um pedido "PED-2026-1043" em estado "PENDING_RELEASE" com net_total igual a 12000.00
    And o cliente possui available_credit igual a 50000.00 e max_overdue_days igual a 22
    And o operador autenticado possui papel "ANALYST" no workspace "WS-001"
    When o operador tenta aprovar "PED-2026-1043" sem preencher justificativa financeira
    Then o workspace exibe o alerta de inadimplencia no OverdueBadge e RiskPanel sem trocar de tela
    And o comando ApproveOrder deve ser bloqueado com erro "ERR_FINANCIAL_OVERRIDE_REQUIRED"
    When o operador abre o Slide-Over Drawer de titulos vencidos e registra a justificativa "Cliente enviou comprovante TED em compensacao"
    And dispara novamente o comando ApproveOrder
    Then o pedido "PED-2026-1043" deve transitar para "APPROVED" com requires_financial_override igual a true

  @keyboard-ergonomics @invariant @BR-001
  Scenario: Atalho Ctrl+Enter respeita state_guard de alcada no workspace
    Given o foco esta na linha do pedido "PED-2026-1042" acima do limite no workspace "WS-001"
    And o operador possui papel "ANALYST"
    When o operador pressiona "Ctrl+Enter"
    Then a guarda da UI impede a submissao e exibe feedback de alcada MANAGER obrigatoria
    And o pedido permanece em "PENDING_RELEASE"
