/* Dados e interações do protótipo — Central de Liberação de Pedidos (UI Foundation Kit v2) */

window.REFORGE_PROTOTYPE_DATA = {
  appTitle: "Central de Liberação de Pedidos",
  uxProfile: "modern-saas",
  navigationShell: "sidebar",
  roles: ["Analista", "Gestor"],
  routes: [
    {
      id: "visao-geral",
      route: "/visao-geral",
      title: "Visão Geral",
      purpose: "Acompanhe indicadores da fila pendente, exposição de crédito e rentabilidade consolidada.",
    },
    {
      id: "liberacao-pedidos",
      route: "/pedidos",
      title: "Liberação de Pedidos",
      purpose: "Analise risco de crédito, títulos vencidos, desconto e margem líquida em painel único.",
    },
    {
      id: "clientes-credito",
      route: "/clientes",
      title: "Clientes & Crédito",
      purpose: "Consulte limites disponíveis e pendências financeiras por cliente sem trocar de sistema.",
    },
  ],
  traceability: [
    { id: "BR-001", kind: "rule", summary: "Alçada gerencial obrigatória acima do limite de crédito disponível" },
    { id: "BR-002", kind: "rule", summary: "Justificativa financeira obrigatória para atraso superior a 15 dias" },
    { id: "SH-001", kind: "shadow_it", summary: "Cálculo nativo de comissão e margem líquida por pedido" },
  ],
  customers: [
    {
      id: "cli-1041",
      code: "CLI-1041",
      name: "Comercial Atlântico Ltda",
      taxId: "12.345.678/0001-90",
      creditLimitTotal: 80000.0,
      creditLimitUsed: 20000.0,
      availableCredit: 60000.0,
      maxOverdueDays: 0,
      overdueInvoices: [],
    },
    {
      id: "cli-1042",
      code: "CLI-1042",
      name: "Distribuidora Horizonte S.A.",
      taxId: "23.456.789/0001-01",
      creditLimitTotal: 50000.0,
      creditLimitUsed: 30000.0,
      availableCredit: 20000.0,
      maxOverdueDays: 0,
      overdueInvoices: [],
    },
    {
      id: "cli-1043",
      code: "CLI-1043",
      name: "Indústria Vale Verde Ltda",
      taxId: "34.567.890/0001-12",
      creditLimitTotal: 75000.0,
      creditLimitUsed: 25000.0,
      availableCredit: 50000.0,
      maxOverdueDays: 22,
      overdueInvoices: [
        {
          documentNumber: "DUP-2026-8841",
          dueDate: "28/11/2026",
          overdueDays: 22,
          amount: 6450.0,
        },
      ],
    },
  ],
  orders: [
    {
      id: "ord-1041",
      orderNumber: "PED-2026-1041",
      customerId: "cli-1041",
      customerName: "Comercial Atlântico Ltda",
      status: "PENDING_RELEASE",
      grossTotal: 20000.0,
      discountPct: 5.0,
      costTotal: 12200.0,
      freight: 850.0,
      availableCredit: 60000.0,
      maxOverdueDays: 0,
      overdueInvoices: [],
      updatedAt: "Hoje, 09:15",
      items: [
        { sku: "VAL-401", description: "Válvula hidráulica industrial 2 pol.", quantity: 40, unitPrice: 350.0, itemDiscountPct: 5.0, stockAvailable: 145 },
        { sku: "CON-208", description: "Kit conexão aço inox alta pressão", quantity: 30, unitPrice: 200.0, itemDiscountPct: 5.0, stockAvailable: 92 },
      ],
    },
    {
      id: "ord-1042",
      orderNumber: "PED-2026-1042",
      customerId: "cli-1042",
      customerName: "Distribuidora Horizonte S.A.",
      status: "PENDING_RELEASE",
      grossTotal: 30000.0,
      discountPct: 5.0,
      costTotal: 18400.0,
      freight: 1120.0,
      availableCredit: 20000.0,
      maxOverdueDays: 0,
      overdueInvoices: [],
      updatedAt: "Hoje, 09:42",
      items: [
        { sku: "BOM-900", description: "Bomba centrífuga trifásica 5CV", quantity: 10, unitPrice: 2400.0, itemDiscountPct: 5.0, stockAvailable: 18 },
        { sku: "SEN-112", description: "Sensor de pressão digital IP67", quantity: 20, unitPrice: 300.0, itemDiscountPct: 5.0, stockAvailable: 64 },
      ],
    },
    {
      id: "ord-1043",
      orderNumber: "PED-2026-1043",
      customerId: "cli-1043",
      customerName: "Indústria Vale Verde Ltda",
      status: "PENDING_RELEASE",
      grossTotal: 12000.0,
      discountPct: 0.0,
      costTotal: 7600.0,
      freight: 520.0,
      availableCredit: 50000.0,
      maxOverdueDays: 22,
      overdueInvoices: [
        { documentNumber: "DUP-2026-8841", dueDate: "28/11/2026", overdueDays: 22, amount: 6450.0 },
      ],
      updatedAt: "Ontem, 17:50",
      items: [
        { sku: "FIL-330", description: "Elemento filtrante de linha 10 micras", quantity: 80, unitPrice: 150.0, itemDiscountPct: 0.0, stockAvailable: 210 },
      ],
    },
  ],
  sampleItems: [],
  optInShortcuts: [],
};

(function () {
  "use strict";

  function escapeHtml(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function roundHalfUp(value) {
    return Math.round((value + Number.EPSILON) * 100) / 100;
  }

  function formatCurrency(value) {
    return value.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
  }

  function formatPercent(value) {
    return value.toFixed(2).replace(".", ",") + "%";
  }

  function computePricing(order) {
    const netTotal = roundHalfUp(order.grossTotal * (1 - order.discountPct / 100));
    const commission = roundHalfUp(netTotal * 0.05);
    const netMarginPct =
      netTotal > 0
        ? roundHalfUp(((netTotal - order.costTotal - order.freight - commission) / netTotal) * 100)
        : 0;
    return { netTotal: netTotal, commission: commission, netMarginPct: netMarginPct };
  }

  function getOrderSituation(order, pricing) {
    if (order.status === "APPROVED") {
      return { key: "approved", label: "Aprovado", badgeClass: "rf-badge-ok" };
    }
    if (order.status === "REJECTED") {
      return { key: "rejected", label: "Rejeitado", badgeClass: "rf-badge-danger" };
    }
    if (order.maxOverdueDays > 15) {
      return { key: "overdue", label: "Pendência financeira", badgeClass: "rf-badge-danger" };
    }
    if (pricing.netTotal > order.availableCredit) {
      return { key: "manager", label: "Alçada gerencial", badgeClass: "rf-badge-warn" };
    }
    return { key: "ready", label: "Apto para liberação", badgeClass: "rf-badge-ok" };
  }

  let activeRole = "Analista";
  let selectedOrderId = null;

  function renderAll() {
    const data = window.REFORGE_PROTOTYPE_DATA;
    const orders = data.orders;
    const pendingOrders = orders.filter(function (o) { return o.status === "PENDING_RELEASE"; });
    let pendingVolume = 0;
    let marginSum = 0;
    let alertsCount = 0;

    pendingOrders.forEach(function (o) {
      const p = computePricing(o);
      pendingVolume += p.netTotal;
      marginSum += p.netMarginPct;
      if (p.netTotal > o.availableCredit || o.maxOverdueDays > 15) {
        alertsCount += 1;
      }
    });

    const avgMargin = pendingOrders.length ? marginSum / pendingOrders.length : 0;

    const kpiCount = document.getElementById("kpi-pending-count");
    const kpiVolume = document.getElementById("kpi-pending-volume");
    const kpiAlerts = document.getElementById("kpi-alerts-count");
    const kpiMargin = document.getElementById("kpi-avg-margin");
    if (kpiCount) { kpiCount.textContent = String(pendingOrders.length); }
    if (kpiVolume) { kpiVolume.textContent = formatCurrency(pendingVolume); }
    if (kpiAlerts) { kpiAlerts.textContent = String(alertsCount); }
    if (kpiMargin) { kpiMargin.textContent = formatPercent(avgMargin); }

    renderOrdersTable();
    renderOverviewList();
    renderCustomersTable();
    if (selectedOrderId) {
      const selected = orders.find(function (o) { return o.id === selectedOrderId; });
      if (selected) {
        populateOrderDrawer(selected);
      }
    }
  }

  function renderOverviewList() {
    const tbody = document.getElementById("overview-priority-body");
    if (!tbody) { return; }
    tbody.textContent = "";
    window.REFORGE_PROTOTYPE_DATA.orders.forEach(function (order) {
      const pricing = computePricing(order);
      const sit = getOrderSituation(order, pricing);
      const tr = document.createElement("tr");
      tr.innerHTML =
        '<td><span class="rf-row-title">' + escapeHtml(order.orderNumber) + '</span>' +
        '<span class="rf-row-sub">' + escapeHtml(order.customerName) + '</span></td>' +
        '<td><span class="rf-badge ' + escapeHtml(sit.badgeClass) + '">' + escapeHtml(sit.label) + '</span></td>' +
        '<td class="is-numeric">' + escapeHtml(formatCurrency(pricing.netTotal)) + '</td>' +
        '<td class="is-numeric">' + escapeHtml(formatPercent(pricing.netMarginPct)) + '</td>' +
        '<td><button type="button" class="rf-btn rf-btn-ghost rf-btn-sm" data-inspect-order="' + escapeHtml(order.id) + '">Abrir painel</button></td>';
      tbody.appendChild(tr);
    });

    tbody.querySelectorAll("[data-inspect-order]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        const ordId = btn.getAttribute("data-inspect-order");
        window.location.hash = "#/pedidos";
        openOrderById(ordId);
      });
    });
  }

  function renderOrdersTable() {
    const tbody = document.getElementById("orders-table-body");
    if (!tbody) { return; }
    const searchInput = document.getElementById("orders-search-input");
    const filterSelect = document.getElementById("orders-status-filter");
    const term = searchInput ? searchInput.value.trim().toLowerCase() : "";
    const statusFilter = filterSelect ? filterSelect.value : "all";

    tbody.textContent = "";
    let visibleCount = 0;

    window.REFORGE_PROTOTYPE_DATA.orders.forEach(function (order) {
      const pricing = computePricing(order);
      const sit = getOrderSituation(order, pricing);
      const hay = (order.orderNumber + " " + order.customerName + " " + sit.label).toLowerCase();
      const matchTerm = !term || hay.includes(term);
      const matchStatus = statusFilter === "all" || sit.key === statusFilter;
      if (!matchTerm || !matchStatus) {
        return;
      }
      visibleCount += 1;

      const tr = document.createElement("tr");
      tr.setAttribute("data-order-row", order.id);
      if (order.id === selectedOrderId) {
        tr.classList.add("is-selected");
      }
      tr.innerHTML =
        '<td><span class="rf-row-title">' + escapeHtml(order.orderNumber) + '</span>' +
        '<span class="rf-row-sub">' + escapeHtml(order.customerName) + ' • ' + escapeHtml(order.updatedAt) + '</span></td>' +
        '<td><span class="rf-badge ' + escapeHtml(sit.badgeClass) + '" data-reforge-rule="BR-001 BR-002">' + escapeHtml(sit.label) + '</span></td>' +
        '<td class="is-numeric">' + escapeHtml(formatCurrency(pricing.netTotal)) + '</td>' +
        '<td class="is-numeric">' + escapeHtml(formatCurrency(order.availableCredit)) + '</td>' +
        '<td class="is-numeric" data-reforge-shadow="SH-001">' + escapeHtml(formatPercent(pricing.netMarginPct)) + '</td>' +
        '<td><button type="button" class="rf-btn rf-btn-ghost rf-btn-sm">Analisar</button></td>';

      tr.addEventListener("click", function () {
        openOrderById(order.id);
      });
      tbody.appendChild(tr);
    });

    if (window.ReforgeShell) {
      window.ReforgeShell.applyViewMode(visibleCount === 0 ? "empty" : "normal");
    }
  }

  function renderCustomersTable() {
    const tbody = document.getElementById("customers-table-body");
    if (!tbody) { return; }
    const onlyOverdue = document.getElementById("customers-overdue-only");
    const filterOverdue = onlyOverdue ? Boolean(onlyOverdue.checked) : false;

    tbody.textContent = "";
    window.REFORGE_PROTOTYPE_DATA.customers.forEach(function (customer) {
      if (filterOverdue && customer.maxOverdueDays <= 0) {
        return;
      }
      const badgeClass = customer.maxOverdueDays > 15 ? "rf-badge-danger" : "rf-badge-ok";
      const badgeLabel = customer.maxOverdueDays > 15
        ? customer.maxOverdueDays + " dias de atraso"
        : "Regular";
      const tr = document.createElement("tr");
      tr.innerHTML =
        '<td><span class="rf-row-title">' + escapeHtml(customer.name) + '</span>' +
        '<span class="rf-row-sub">' + escapeHtml(customer.code) + ' • ' + escapeHtml(customer.taxId) + '</span></td>' +
        '<td class="is-numeric">' + escapeHtml(formatCurrency(customer.creditLimitTotal)) + '</td>' +
        '<td class="is-numeric">' + escapeHtml(formatCurrency(customer.creditLimitUsed)) + '</td>' +
        '<td class="is-numeric">' + escapeHtml(formatCurrency(customer.availableCredit)) + '</td>' +
        '<td><span class="rf-badge ' + escapeHtml(badgeClass) + '">' + escapeHtml(badgeLabel) + '</span></td>';
      tbody.appendChild(tr);
    });
  }

  function populateOrderDrawer(order) {
    const pricing = computePricing(order);
    const requiresManager = pricing.netTotal > order.availableCredit;
    const requiresOverride = order.maxOverdueDays > 15;
    const isPending = order.status === "PENDING_RELEASE";

    const titleEl = document.getElementById("rf-drawer-title");
    const summaryEl = document.getElementById("rf-drawer-summary");
    const detailsEl = document.getElementById("rf-drawer-details");
    const discountInput = document.getElementById("order-discount-input");
    const riskNotice = document.getElementById("order-risk-notice");
    const overdueBox = document.getElementById("order-overdue-box");
    const overdueList = document.getElementById("order-overdue-list");
    const itemsBody = document.getElementById("order-items-body");
    const overrideWrap = document.getElementById("order-override-wrap");
    const overrideInput = document.getElementById("rf-justification");
    const approveBtn = document.getElementById("btn-approve-order");
    const rejectBtn = document.getElementById("btn-reject-order");

    if (titleEl) { titleEl.textContent = order.orderNumber + " — " + order.customerName; }
    if (summaryEl) {
      summaryEl.textContent = isPending
        ? "Revise o crédito disponível, a margem líquida e eventuais títulos vencidos antes da decisão."
        : "Este pedido já foi finalizado com situação " + (order.status === "APPROVED" ? "Aprovado." : "Rejeitado.");
    }

    if (detailsEl) {
      detailsEl.innerHTML =
        '<div class="rf-detail-item"><span class="rf-detail-label">Valor bruto</span><span class="rf-detail-value num">' + escapeHtml(formatCurrency(order.grossTotal)) + '</span></div>' +
        '<div class="rf-detail-item"><span class="rf-detail-label">Valor líquido</span><span class="rf-detail-value num">' + escapeHtml(formatCurrency(pricing.netTotal)) + '</span></div>' +
        '<div class="rf-detail-item"><span class="rf-detail-label">Comissão (5%)</span><span class="rf-detail-value num">' + escapeHtml(formatCurrency(pricing.commission)) + '</span></div>' +
        '<div class="rf-detail-item" data-reforge-shadow="SH-001"><span class="rf-detail-label">Margem líquida</span><span class="rf-detail-value num">' + escapeHtml(formatPercent(pricing.netMarginPct)) + '</span></div>' +
        '<div class="rf-detail-item"><span class="rf-detail-label">Crédito disponível</span><span class="rf-detail-value num">' + escapeHtml(formatCurrency(order.availableCredit)) + '</span></div>' +
        '<div class="rf-detail-item"><span class="rf-detail-label">Maior atraso</span><span class="rf-detail-value num">' + escapeHtml(order.maxOverdueDays > 0 ? order.maxOverdueDays + " dias" : "Sem atraso") + '</span></div>';
    }

    if (discountInput) {
      discountInput.value = order.discountPct.toFixed(2);
      discountInput.disabled = !isPending;
    }

    if (riskNotice) {
      if (!isPending) {
        riskNotice.hidden = true;
      } else if (requiresManager && activeRole !== "Gestor") {
        riskNotice.hidden = false;
        riskNotice.className = "rf-alert rf-alert-warn";
        riskNotice.textContent = "O valor líquido excede o limite de crédito disponível. Troque para o perfil Gestor no painel de revisão para habilitar a aprovação.";
      } else if (requiresOverride) {
        riskNotice.hidden = false;
        riskNotice.className = "rf-alert rf-alert-danger";
        riskNotice.textContent = "Cliente com título vencido há mais de 15 dias. Informe uma justificativa financeira com ao menos 10 caracteres para liberar.";
      } else {
        riskNotice.hidden = false;
        riskNotice.className = "rf-alert rf-alert-ok";
        riskNotice.textContent = "Critérios de crédito e adimplência atendidos. Pedido pronto para liberação imediata.";
      }
    }

    if (overdueBox && overdueList) {
      if (order.overdueInvoices && order.overdueInvoices.length > 0) {
        overdueBox.hidden = false;
        overdueList.textContent = "";
        order.overdueInvoices.forEach(function (inv) {
          const li = document.createElement("li");
          li.textContent = inv.documentNumber + " • Vencimento " + inv.dueDate + " (" + inv.overdueDays + " dias em atraso) — " + formatCurrency(inv.amount);
          overdueList.appendChild(li);
        });
      } else {
        overdueBox.hidden = true;
      }
    }

    if (itemsBody) {
      itemsBody.textContent = "";
      order.items.forEach(function (item) {
        const tr = document.createElement("tr");
        tr.innerHTML =
          "<td>" + escapeHtml(item.sku) + " — " + escapeHtml(item.description) + "</td>" +
          '<td class="is-numeric">' + escapeHtml(item.quantity) + "</td>" +
          '<td class="is-numeric">' + escapeHtml(formatCurrency(item.unitPrice)) + "</td>" +
          '<td class="is-numeric">' + escapeHtml(item.stockAvailable) + " un.</td>";
        itemsBody.appendChild(tr);
      });
    }

    if (overrideWrap) {
      overrideWrap.hidden = !requiresOverride;
    }

    const reasonText = overrideInput ? overrideInput.value.trim() : "";
    const blockedByRole = requiresManager && activeRole !== "Gestor";
    const blockedByOverride = requiresOverride && reasonText.length < 10;

    if (approveBtn) {
      approveBtn.disabled = !isPending || blockedByRole || blockedByOverride;
    }
    if (rejectBtn) {
      rejectBtn.disabled = !isPending;
    }
  }

  function openOrderById(orderId) {
    const order = window.REFORGE_PROTOTYPE_DATA.orders.find(function (o) { return o.id === orderId; });
    if (!order) { return; }
    selectedOrderId = order.id;
    const overrideInput = document.getElementById("rf-justification");
    if (overrideInput) { overrideInput.value = ""; }
    const rejectInput = document.getElementById("order-rejection-reason");
    if (rejectInput) { rejectInput.value = ""; }
    populateOrderDrawer(order);
    if (window.ReforgeShell) {
      window.ReforgeShell.openDrawer(null);
    }
    renderOrdersTable();
  }

  function initOrderReleaseInteractions() {
    const searchInput = document.getElementById("orders-search-input");
    const filterSelect = document.getElementById("orders-status-filter");
    const clearButtons = document.querySelectorAll("[data-clear-orders-filters]");
    const overdueOnly = document.getElementById("customers-overdue-only");
    const discountInput = document.getElementById("order-discount-input");
    const overrideInput = document.getElementById("rf-justification");
    const approveBtn = document.getElementById("btn-approve-order");
    const rejectBtn = document.getElementById("btn-reject-order");

    if (searchInput) { searchInput.addEventListener("input", renderOrdersTable); }
    if (filterSelect) { filterSelect.addEventListener("change", renderOrdersTable); }
    if (overdueOnly) { overdueOnly.addEventListener("change", renderCustomersTable); }

    clearButtons.forEach(function (btn) {
      btn.addEventListener("click", function () {
        if (searchInput) { searchInput.value = ""; }
        if (filterSelect) { filterSelect.value = "all"; }
        renderOrdersTable();
      });
    });

    if (discountInput) {
      discountInput.addEventListener("input", function () {
        if (!selectedOrderId) { return; }
        const order = window.REFORGE_PROTOTYPE_DATA.orders.find(function (o) { return o.id === selectedOrderId; });
        if (!order || order.status !== "PENDING_RELEASE") { return; }
        const parsed = parseFloat(discountInput.value);
        if (!Number.isNaN(parsed) && parsed >= 0 && parsed <= 40) {
          order.discountPct = parsed;
          renderAll();
        }
      });
    }

    if (overrideInput) {
      overrideInput.addEventListener("input", function () {
        if (!selectedOrderId) { return; }
        const order = window.REFORGE_PROTOTYPE_DATA.orders.find(function (o) { return o.id === selectedOrderId; });
        if (order) { populateOrderDrawer(order); }
      });
    }

    if (approveBtn) {
      approveBtn.addEventListener("click", function () {
        if (!selectedOrderId) { return; }
        const order = window.REFORGE_PROTOTYPE_DATA.orders.find(function (o) { return o.id === selectedOrderId; });
        if (!order || order.status !== "PENDING_RELEASE") { return; }
        order.status = "APPROVED";
        if (window.ReforgeShell) {
          window.ReforgeShell.closeOverlays();
          window.ReforgeShell.showToast("Pedido " + order.orderNumber + " aprovado e encaminhado para faturamento.", "ok");
        }
        renderAll();
      });
    }

    if (rejectBtn) {
      rejectBtn.addEventListener("click", function () {
        if (!selectedOrderId) { return; }
        const order = window.REFORGE_PROTOTYPE_DATA.orders.find(function (o) { return o.id === selectedOrderId; });
        const rejectInput = document.getElementById("order-rejection-reason");
        const reason = rejectInput ? rejectInput.value.trim() : "";
        if (!order || order.status !== "PENDING_RELEASE") { return; }
        if (reason.length < 10) {
          if (window.ReforgeShell) {
            window.ReforgeShell.showToast("Informe um motivo de rejeição com ao menos 10 caracteres.", "warn");
          }
          if (rejectInput) { rejectInput.focus(); }
          return;
        }
        order.status = "REJECTED";
        if (window.ReforgeShell) {
          window.ReforgeShell.closeOverlays();
          window.ReforgeShell.showToast("Pedido " + order.orderNumber + " rejeitado com motivo registrado.", "ok");
        }
        renderAll();
      });
    }

    document.addEventListener("reforge:rolechange", function (event) {
      if (event.detail && event.detail.role) {
        activeRole = event.detail.role;
        renderAll();
      }
    });

    renderAll();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initOrderReleaseInteractions);
  } else {
    initOrderReleaseInteractions();
  }
})();
