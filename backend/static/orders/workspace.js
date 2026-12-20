(() => {
  const selections = new Map();
  const emissionIntents = new Map();
  let pending = null;
  let returnFocus = "";
  let catalogScroll = 0;
  let lastInteraction = performance.now();
  let toastTimer;

  const root = () => document.getElementById("workspace");
  const panelScroller = (area) => area.querySelector(".workspace-order-scroll, .workspace-panel:not(:has(.workspace-order-scroll))");
  const drafts = (area) => [...area.querySelectorAll("[data-draft-version]")];
  const focusedId = () => document.activeElement?.id;
  const focus = (id) => document.getElementById(id)?.focus({ preventScroll: true });
  const selectionKey = (area) => `posrest-workspace:${area.dataset.operator}`;

  function saveSelection(area) {
    try {
      const entries = [...selections].slice(-30).map(([id, values]) => [id, [...values]]);
      sessionStorage.setItem(selectionKey(area), JSON.stringify(entries));
    } catch {
      // In-memory choices remain available when browser storage is disabled.
    }
  }
  const live = (text) => {
    const region = document.getElementById("workspace-announcements");
    if (region) region.textContent = text;
  };
  function showStatus() {
    clearTimeout(toastTimer);
    const status = document.getElementById("workspace-status");
    const text = status?.textContent.trim();
    if (!text) return;
    live(text);
    toastTimer = setTimeout(() => {
      status.replaceChildren();
      live("");
    }, 5000);
  }
  function showAlert(text) {
    const alertBox = document.getElementById("workspace-alert");
    if (!alertBox) return;
    const message = document.createElement("span");
    message.textContent = text;
    const dismiss = document.createElement("button");
    dismiss.type = "button";
    dismiss.className = "btn btn-secondary";
    dismiss.textContent = "Cerrar aviso";
    dismiss.addEventListener("click", () => {
      alertBox.replaceChildren();
      alertBox.hidden = true;
    });
    alertBox.replaceChildren(message, dismiss);
    alertBox.hidden = false;
  }
  const announce = (text) => {
    showAlert(text);
  };

  function updateEmission(area) {
    const form = area.querySelector("#workspace-emit");
    if (!form) return;
    const selected = drafts(area).filter((input) => input.checked);
    const signature = selected.map((input) => [input.value, input.dataset.draftVersion]).sort().join("|");
    const previous = emissionIntents.get(area.dataset.order);
    const key = previous?.signature === signature ? previous.key : (crypto.randomUUID?.() || generateUuid());
    emissionIntents.set(area.dataset.order, { signature, key });
    form.elements.idempotency_key.value = key;
    area.querySelector("#workspace-emit-button").disabled = !selected.length;
    area.querySelector("[data-emit-count]").textContent = `(${selected.length})`;
  }

  function generateUuid() {
    // getRandomValues works when a station connects over HTTP on the LAN.
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    bytes[6] = (bytes[6] & 15) | 64;
    bytes[8] = (bytes[8] & 63) | 128;
    const hex = [...bytes].map((byte) => byte.toString(16).padStart(2, "0")).join("");
    return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
  }

  function reconcile(area) {
    if (!area) return;
    area.querySelector("[data-workspace-print]")?.removeAttribute("hidden");
    const order = area.dataset.order;
    if (!order) return;
    // A task/comanda temporarily hides the drafts; keep their choices until the order is visible.
    if (area.hasAttribute("data-task") || area.querySelector(".workspace-print-paper")) return;
    const previous = selections.get(order) || new Map();
    const current = new Map();
    const { picked, changed } = area.dataset;
    let removed = false;
    for (const input of drafts(area)) {
      const old = previous.get(input.value);
      const sameVersion = old?.version === input.dataset.draftVersion;
      input.checked = old ? (sameVersion || changed === input.value) && old.checked : input.value === picked || input.checked;
      if (old?.checked && !input.checked) removed = true;
      current.set(input.value, { version: input.dataset.draftVersion, checked: input.checked });
    }
    if ([...previous].some(([id, state]) => state.checked && !current.has(id) && id !== changed)) removed = true;
    selections.delete(order);
    selections.set(order, current);
    saveSelection(area);
    updateEmission(area);
    if (removed && !area.querySelector("#workspace-error")) {
      announce("La orden cambió. Revisa las entradas seleccionadas antes de emitir.");
    }
  }

  function restoreFocus(area, id, source) {
    if (area.querySelector("#workspace-error")) {
      focus("workspace-error");
    } else if (area.hasAttribute("data-task")) {
      focus("workspace-action-title");
    } else if (source?.dataset.panelToggle === "close") {
      focus(document.getElementById(returnFocus) ? returnFocus : document.querySelector("[data-panel-toggle=open]")?.id);
      window.scrollTo({ top: catalogScroll, behavior: "instant" });
    } else if (source?.dataset.panelToggle === "open" || id.startsWith("workspace-table-") || id.startsWith("workspace-ticket-")) {
      focus("workspace-panel");
    } else if (document.getElementById(id) && !document.getElementById(id).disabled) {
      focus(id);
    } else if (id.startsWith("deliver-")) {
      focus(area.querySelector("[id^='deliver-']")?.id || `workspace-entry-${id.slice(8)}`);
    } else if (source?.closest("#workspace-panel")) {
      focus("workspace-panel");
    }
  }

  document.addEventListener("alpine:init", () => {
    Alpine.data("workspaceCatalog", () => ({
      query: "",
      category: "",
      init() {
        this.query = this.$root.dataset.query;
        this.category = this.$root.dataset.category;
        this.$nextTick(() => this.showEmpty());
      },
      matches(element) {
        return (!this.category || element.dataset.productCategory === this.category) &&
          element.dataset.productName.toLocaleLowerCase("es-MX").includes(this.query.trim().toLocaleLowerCase("es-MX"));
      },
      choose(event) {
        this.category = event.currentTarget.value;
        this.filter();
      },
      search(event) {
        this.query = event.currentTarget.value;
        this.filter();
      },
      showEmpty() {
        const catalog = this.$root;
        catalog.querySelector("[data-empty-catalog]").hidden = [...catalog.querySelectorAll(".workspace-product")].some((element) => this.matches(element));
      },
      filter() {
        this.showEmpty();
        const url = new URL(location.href);
        url.searchParams.set("tab", "products");
        for (const [name, value] of [["category", this.category], ["q", this.query.trim()]]) {
          if (value) url.searchParams.set(name, value);
          else url.searchParams.delete(name);
        }
        history.replaceState(history.state, "", url);
      },
    }));
  });

  document.addEventListener("DOMContentLoaded", () => {
    const area = root();
    if (!area) return;
    try {
      for (const [id, entries] of JSON.parse(sessionStorage.getItem(selectionKey(area)) || "[]")) {
        selections.set(id, new Map(entries));
      }
    } catch {
      selections.clear();
    }
    reconcile(area);
    showStatus();
  });
  document.addEventListener("change", (event) => {
    const input = event.target;
    const area = root();
    if (!area || !input.matches("[data-draft-version]")) return;
    selections.get(area.dataset.order)?.set(input.value, { version: input.dataset.draftVersion, checked: input.checked });
    saveSelection(area);
    updateEmission(area);
  });
  document.addEventListener("click", (event) => {
    if (event.target.closest("[data-workspace-print]")) window.print();
  });
  for (const type of ["scroll", "wheel", "touchmove"]) {
    window.addEventListener(type, () => { lastInteraction = performance.now(); }, { passive: true, capture: true });
  }

  document.addEventListener("htmx:configRequest", ({ detail }) => {
    if (!detail.elt.closest("#workspace") || !detail.path.includes("workspace=products")) return;
    const url = new URL(location.href);
    const target = new URL(detail.path, location.origin);
    for (const key of ["category", "q"]) {
      if (url.searchParams.has(key)) target.searchParams.set(key, url.searchParams.get(key));
      else target.searchParams.delete(key);
    }
    detail.path = target.pathname + target.search;
  });

  document.addEventListener("htmx:beforeRequest", (event) => {
    const area = root();
    const { detail } = event;
    if (!area?.contains(detail.elt)) return;
    if (pending) {
      if (detail.elt.matches("a[id]") && detail.requestConfig.verb === "get") {
        pending.nextLink = detail.elt.id;
      }
      event.preventDefault();
      return;
    }
    const source = detail.elt.matches("form") ? document.activeElement : detail.elt;
    const id = source?.id || focusedId() || "";
    if (source?.dataset.panelToggle === "open" || id.startsWith("workspace-table-") || id.startsWith("workspace-ticket-")) returnFocus = id;
    if (source?.dataset.panelToggle === "open") catalogScroll = window.scrollY;
    pending = {
      xhr: detail.xhr, source, id, method: detail.requestConfig.verb,
      opened: [...area.querySelectorAll("details[open][id]")].map((element) => element.id),
      oldOrder: area.dataset.order,
      previousUrl: location.href,
      panelScroll: panelScroller(area).scrollTop,
    };
    area.setAttribute("aria-busy", "true");
  });

  document.addEventListener("htmx:beforeSwap", ({ detail }) => {
    if (detail.target?.id !== "workspace" || detail.xhr !== pending?.xhr) return;
    if (detail.xhr.status === 409) {
      detail.shouldSwap = true;
      detail.isError = false;
    }
  });

  document.addEventListener("htmx:afterSwap", ({ detail }) => {
    const area = root();
    if (!area || detail.elt?.id !== "workspace") return;
    const operation = pending;
    const alertBox = area.querySelector("#workspace-alert");
    if (alertBox) {
      alertBox.replaceChildren();
      alertBox.hidden = true;
    }
    reconcile(area);
    showStatus();
    if (!operation) return;
    if (operation.oldOrder === area.dataset.order) {
      for (const id of operation.opened) {
        const element = document.getElementById(id);
        if (element) element.open = true;
      }
      if (!area.hasAttribute("data-task") && !area.querySelector(".workspace-print-paper")) {
        panelScroller(area).scrollTop = operation.panelScroll;
      }
    }
    if (operation.method === "post") {
      const url = new URL(detail.xhr.responseURL);
      const canonical = url.pathname === area.dataset.board ? url.href : operation.previousUrl;
      if (canonical !== location.href) history.replaceState(history.state, "", canonical);
    }
    restoreFocus(area, operation.id, operation.source);
  });

  document.addEventListener("htmx:afterRequest", ({ detail }) => {
    if (detail.xhr !== pending?.xhr) return;
    const failed = detail.failed || detail.xhr.status === 0;
    if (failed) {
      announce("No se pudo confirmar la operación. Revisa la conexión y el estado de la orden antes de reintentar.");
    }
    root()?.removeAttribute("aria-busy");
    const area = root();
    if (area) updateEmission(area);
    const nextLink = pending.nextLink;
    pending = null;
    if (nextLink && !failed && detail.xhr.status < 400) {
      queueMicrotask(() => document.getElementById(nextLink)?.click());
    }
  });
  document.addEventListener("htmx:historyRestore", () => {
    reconcile(root());
    showStatus();
  });

  function refreshProductStock(area, statuses) {
    if (!statuses) return;
    const byProduct = new Map([...statuses.content.children].map((entry) => [entry.dataset.productId, entry]));
    for (const tile of area.querySelectorAll(".workspace-product")) {
      const incoming = byProduct.get(tile.dataset.productId);
      const unavailable = !incoming || incoming.dataset.unavailable === "true";
      const badge = tile.querySelector("[data-stock-badge]");
      const label = incoming ? incoming.textContent : "No disponible";
      if (badge.textContent.trim() !== label) badge.textContent = label;
      badge.hidden = !label;
      badge.dataset.state = unavailable ? "cancelled" : "busy";
      tile.dataset.unavailable = String(unavailable);
      const button = tile.querySelector("button");
      if (!button) continue;
      if (unavailable) button.setAttribute("aria-disabled", "true");
      else button.removeAttribute("aria-disabled");
      // Defer native disabling until blur if the operator is focused on this card.
      button.disabled = unavailable && document.activeElement !== button;
    }
  }

  document.addEventListener("focusout", (event) => {
    if (event.target.matches("button.workspace-tile") && event.target.closest('.workspace-product[data-unavailable="true"]')) {
      event.target.disabled = true;
    }
  });

  document.addEventListener("submit", (event) => {
    if (event.target.closest('.workspace-product[data-unavailable="true"]')) {
      event.preventDefault();
      event.stopImmediatePropagation();
    }
  }, true);

  async function refresh() {
    const area = root();
    if (!area || pending || document.hidden || area.hasAttribute("data-task")) return;
    const url = new URL(location.href);
    if (url.pathname !== area.dataset.board) return;
    const quiet = () => performance.now() - lastInteraction > 650;
    if (!quiet()) return;
    const versions = area.querySelector("#workspace-panel").dataset.version;
    url.searchParams.delete("picked");
    url.searchParams.set("refresh", "1");
    try {
      const response = await fetch(url, { cache: "no-store" });
      if (!response.ok || response.redirected || pending || area !== root() || !quiet()) return;
      const parsed = new DOMParser().parseFromString(await response.text(), "text/html");
      if (area !== root() || pending || !quiet() || new URL(location.href).pathname !== url.pathname) return;
      const incoming = parsed.getElementById("workspace-panel");
      const panel = area.querySelector("#workspace-panel");
      if (incoming && incoming.dataset.version !== versions && !panel.contains(document.activeElement) &&
          !panel.querySelector("details[open] textarea") && !panel.querySelector(".workspace-print-paper")) {
        const incomingArea = parsed.getElementById("workspace");
        if (incomingArea.dataset.order === area.dataset.order) {
          area.dataset.picked = "";
          area.dataset.changed = "";
          const scroll = window.scrollY;
          const panelScroll = panelScroller(area).scrollTop;
          htmx.swap(panel, incoming.outerHTML, { swapStyle: "outerHTML", settleDelay: 0 });
          panelScroller(area).scrollTop = panelScroll;
          reconcile(area);
          window.scrollTo({ top: scroll, behavior: "instant" });
        }
      }
      const tableGrid = area.querySelector("#workspace-tables");
      const incomingGrid = parsed.getElementById("workspace-tables");
      if (tableGrid && incomingGrid && !tableGrid.contains(document.activeElement) && tableGrid.innerHTML !== incomingGrid.innerHTML) {
        const scroll = window.scrollY;
        htmx.swap(tableGrid, incomingGrid.outerHTML, { swapStyle: "outerHTML", settleDelay: 0 });
        window.scrollTo({ top: scroll, behavior: "instant" });
      }
      refreshProductStock(area, parsed.getElementById("workspace-product-statuses"));
    } catch {
      // The next poll can recover; mutation failures are announced separately.
    }
  }
  setInterval(refresh, 8000);
})();
