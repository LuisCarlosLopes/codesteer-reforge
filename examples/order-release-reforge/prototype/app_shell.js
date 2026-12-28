/* CodeSteer Reforge v2 — Modern Task-First UI Foundation Kit
 * Motor vanilla JS 100% offline: roteamento multi-view por hash, drawer/modal acessíveis,
 * toasts (aria-live="polite") e controles do widget recolhido [data-reforge-inspector].
 * Não sequestra atalhos nativos do navegador (Ctrl+F, F5, Ctrl+R, etc.).
 */

(function () {
  "use strict";

  const state = {
    activeRoute: "",
    activeRole: "",
    viewMode: "normal",
    selectedItemId: null,
    lastFocusedBeforeOverlay: null,
  };

  function normalizeRoute(rawHash) {
    const cleaned = String(rawHash || "").replace(/^#/, "").trim();
    if (!cleaned) {
      return "";
    }
    return cleaned.startsWith("/") ? cleaned : "/" + cleaned;
  }

  function showToast(message, tone) {
    const region = document.getElementById("rf-toast-region");
    if (!region) {
      return;
    }
    const toast = document.createElement("div");
    toast.className = "rf-toast";
    toast.setAttribute("role", "status");
    toast.setAttribute("aria-live", "polite");
    if (tone) {
      toast.setAttribute("data-tone", tone);
    }
    toast.textContent = message;
    region.appendChild(toast);
    window.setTimeout(function () {
      toast.remove();
    }, 3200);
  }

  function activateRoute(route) {
    const views = Array.from(document.querySelectorAll("[data-view-route]"));
    if (!views.length) {
      return;
    }
    const availableRoutes = views.map(function (el) {
      return normalizeRoute(el.getAttribute("data-view-route"));
    });
    const normalized = normalizeRoute(route);
    const targetRoute = availableRoutes.includes(normalized)
      ? normalized
      : availableRoutes[0];

    state.activeRoute = targetRoute;

    views.forEach(function (viewEl) {
      const viewRoute = normalizeRoute(viewEl.getAttribute("data-view-route"));
      viewEl.hidden = viewRoute !== targetRoute;
    });

    const navLinks = Array.from(document.querySelectorAll("[data-nav-link]"));
    navLinks.forEach(function (linkEl) {
      const linkRoute = normalizeRoute(linkEl.getAttribute("data-nav-link"));
      const isCurrent = linkRoute === targetRoute;
      linkEl.classList.toggle("is-active", isCurrent);
      if (isCurrent) {
        linkEl.setAttribute("aria-current", "page");
      } else {
        linkEl.removeAttribute("aria-current");
      }
    });
  }

  function openDrawer(item) {
    const backdrop = document.getElementById("rf-backdrop");
    const drawer = document.getElementById("rf-drawer");
    if (!backdrop || !drawer) {
      return;
    }
    state.lastFocusedBeforeOverlay = document.activeElement;
    if (item) {
      state.selectedItemId = item.id || null;
      const titleEl = document.getElementById("rf-drawer-title");
      const summaryEl = document.getElementById("rf-drawer-summary");
      const detailsEl = document.getElementById("rf-drawer-details");
      if (titleEl) {
        titleEl.textContent = item.title || "Detalhes do registro";
      }
      if (summaryEl) {
        summaryEl.textContent = item.summary || "";
      }
      if (detailsEl) {
        detailsEl.textContent = "";
        const metrics = Array.isArray(item.metrics) ? item.metrics : [];
        metrics.forEach(function (pair) {
          const box = document.createElement("div");
          box.className = "rf-detail-item";
          const label = document.createElement("span");
          label.className = "rf-detail-label";
          label.textContent = pair.label || "";
          const value = document.createElement("span");
          value.className = "rf-detail-value";
          value.textContent = pair.value || "";
          box.appendChild(label);
          box.appendChild(value);
          detailsEl.appendChild(box);
        });
      }
    }
    backdrop.hidden = false;
    drawer.hidden = false;
    const closeBtn = drawer.querySelector("[data-close-drawer]");
    if (closeBtn && typeof closeBtn.focus === "function") {
      closeBtn.focus();
    }
  }

  function closeOverlays() {
    const backdrop = document.getElementById("rf-backdrop");
    const drawer = document.getElementById("rf-drawer");
    const modal = document.getElementById("rf-modal");
    if (backdrop) {
      backdrop.hidden = true;
    }
    if (drawer) {
      drawer.hidden = true;
    }
    if (modal) {
      modal.hidden = true;
    }
    if (
      state.lastFocusedBeforeOverlay &&
      typeof state.lastFocusedBeforeOverlay.focus === "function"
    ) {
      state.lastFocusedBeforeOverlay.focus();
    }
    state.lastFocusedBeforeOverlay = null;
  }

  function openModal() {
    const backdrop = document.getElementById("rf-backdrop");
    const modal = document.getElementById("rf-modal");
    if (!backdrop || !modal) {
      return;
    }
    state.lastFocusedBeforeOverlay = document.activeElement;
    backdrop.hidden = false;
    modal.hidden = false;
    const primaryBtn = modal.querySelector("[data-confirm-modal]");
    if (primaryBtn && typeof primaryBtn.focus === "function") {
      primaryBtn.focus();
    }
  }

  function applyViewMode(mode) {
    state.viewMode = mode || "normal";
    const containers = Array.from(document.querySelectorAll("[data-state-region]"));
    containers.forEach(function (region) {
      const targetMode = region.getAttribute("data-state-region");
      region.hidden = targetMode !== state.viewMode;
    });
  }

  function applyRole(roleName) {
    state.activeRole = roleName || "";
    const roleLabel = document.getElementById("rf-active-role-label");
    if (roleLabel && state.activeRole) {
      roleLabel.textContent = state.activeRole;
    }
    document.dispatchEvent(
      new CustomEvent("reforge:rolechange", { detail: { role: state.activeRole } })
    );
  }

  function bindTableInteractions() {
    const data = window.REFORGE_PROTOTYPE_DATA || {};
    const items = Array.isArray(data.sampleItems) ? data.sampleItems : [];
    const itemsById = Object.create(null);
    items.forEach(function (it) {
      if (it && it.id) {
        itemsById[String(it.id)] = it;
      }
    });

    const searchInput = document.querySelector("[data-table-search]");
    const statusSelect = document.querySelector("[data-table-filter]");
    const rows = Array.from(document.querySelectorAll("[data-item-row]"));

    function filterRows() {
      const term = searchInput ? searchInput.value.trim().toLowerCase() : "";
      const status = statusSelect ? statusSelect.value.trim().toLowerCase() : "all";
      let visibleCount = 0;
      rows.forEach(function (row) {
        const text = (row.textContent || "").toLowerCase();
        const rowStatus = (row.getAttribute("data-item-status") || "").toLowerCase();
        const matchesTerm = !term || text.includes(term);
        const matchesStatus = status === "all" || !status || rowStatus === status;
        const show = matchesTerm && matchesStatus;
        row.hidden = !show;
        if (show) {
          visibleCount += 1;
        }
      });
      if (state.viewMode === "normal" || state.viewMode === "empty") {
        applyViewMode(visibleCount === 0 ? "empty" : "normal");
      }
    }

    if (searchInput) {
      searchInput.addEventListener("input", filterRows);
    }
    if (statusSelect) {
      statusSelect.addEventListener("change", filterRows);
    }

    rows.forEach(function (row) {
      row.addEventListener("click", function () {
        rows.forEach(function (other) {
          other.classList.remove("is-selected");
        });
        row.classList.add("is-selected");
        const itemId = row.getAttribute("data-item-row");
        openDrawer(itemsById[itemId] || { title: "Detalhes", summary: row.textContent.trim() });
      });
    });

    document.querySelectorAll("[data-clear-filters]").forEach(function (clearFiltersBtn) {
      clearFiltersBtn.addEventListener("click", function () {
        if (searchInput) {
          searchInput.value = "";
        }
        if (statusSelect) {
          statusSelect.value = "all";
        }
        state.viewMode = "normal";
        filterRows();
      });
    });
  }

  function bindInspector() {
    const inspector = document.querySelector("[data-reforge-inspector]");
    if (!inspector) {
      return;
    }
    const toggleBtn = inspector.querySelector("[data-inspector-toggle]");
    if (toggleBtn) {
      toggleBtn.addEventListener("click", function () {
        const isOpen = inspector.getAttribute("data-open") === "true";
        const nextOpen = !isOpen;
        inspector.setAttribute("data-open", nextOpen ? "true" : "false");
        toggleBtn.setAttribute("aria-expanded", nextOpen ? "true" : "false");
      });
    }

    const highlightToggle = inspector.querySelector("[data-inspector-highlight]");
    if (highlightToggle) {
      highlightToggle.addEventListener("change", function () {
        document.body.classList.toggle("rf-highlight-rules", Boolean(highlightToggle.checked));
      });
    }

    const roleSelect = inspector.querySelector("[data-inspector-role]");
    if (roleSelect) {
      roleSelect.addEventListener("change", function () {
        applyRole(roleSelect.value);
        showToast("Perfil simulado alterado para " + roleSelect.value + ".");
      });
    }

    const stateSelect = inspector.querySelector("[data-inspector-state]");
    if (stateSelect) {
      stateSelect.addEventListener("change", function () {
        applyViewMode(stateSelect.value);
      });
    }

    const densitySelect = inspector.querySelector("[data-inspector-density]");
    if (densitySelect) {
      densitySelect.addEventListener("change", function () {
        document.body.setAttribute("data-density", densitySelect.value);
      });
    }
  }

  function bindOverlaysAndActions() {
    document.querySelectorAll("[data-close-drawer], [data-close-modal]").forEach(function (btn) {
      btn.addEventListener("click", closeOverlays);
    });

    const backdrop = document.getElementById("rf-backdrop");
    if (backdrop) {
      backdrop.addEventListener("click", closeOverlays);
    }

    document.querySelectorAll("[data-open-modal]").forEach(function (btn) {
      btn.addEventListener("click", openModal);
    });

    const confirmBtn = document.querySelector("[data-confirm-modal]");
    if (confirmBtn) {
      confirmBtn.addEventListener("click", function () {
        closeOverlays();
        showToast("Ação confirmada com sucesso.", "ok");
      });
    }

    const drawerPrimaryBtn = document.querySelector("[data-drawer-primary]");
    if (drawerPrimaryBtn) {
      drawerPrimaryBtn.addEventListener("click", function () {
        closeOverlays();
        showToast("Alterações aplicadas com sucesso.", "ok");
      });
    }

    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape") {
        closeOverlays();
      }
    });
  }

  function init() {
    const data = window.REFORGE_PROTOTYPE_DATA || {};
    if (Array.isArray(data.roles) && data.roles.length > 0) {
      applyRole(data.roles[0]);
    }
    activateRoute(window.location.hash || (data.routes && data.routes[0] ? data.routes[0].route : ""));
    window.addEventListener("hashchange", function () {
      activateRoute(window.location.hash);
    });
    bindTableInteractions();
    bindInspector();
    bindOverlaysAndActions();
    applyViewMode("normal");
  }

  window.ReforgeShell = {
    activateRoute: activateRoute,
    openDrawer: openDrawer,
    closeOverlays: closeOverlays,
    openModal: openModal,
    showToast: showToast,
    applyViewMode: applyViewMode,
    applyRole: applyRole,
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
