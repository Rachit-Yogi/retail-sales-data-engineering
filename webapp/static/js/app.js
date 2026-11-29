/* ==========================================================================
   app.js - dashboard logic.
   Flow: page loads -> fetch JSON from the Flask API -> build tables/charts.
   All text is inserted with textContent (never innerHTML with data), so values
   coming from the database cannot inject HTML/JS (XSS-safe).
   ========================================================================== */
(function () {
  "use strict";

  // ------------------------------------------------------------- formatting
  const inr = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
  const inr2 = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const num = new Intl.NumberFormat("en-IN");
  const compact = new Intl.NumberFormat("en-IN", { notation: "compact", maximumFractionDigits: 1 });
  const fmt = {
    inr: (v) => (v == null ? "—" : inr.format(v)),
    inr2: (v) => (v == null ? "—" : inr2.format(v)),
    num: (v) => (v == null ? "—" : num.format(v)),
    pct: (v) => (v == null ? "—" : `${v.toFixed(2)}%`),
    compactInr: (v) => `₹${compact.format(v)}`,
    month: (label) => new Date(`${label}-01T00:00:00`).toLocaleString("en-IN", { month: "short", year: "numeric" }),
    monthShort: (label) => new Date(`${label}-01T00:00:00`).toLocaleString("en-IN", { month: "short" }),
    date: (d) => (d ? new Date(`${d}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }) : "—"),
  };

  // ------------------------------------------------------------- helpers
  const $ = (id) => document.getElementById(id);

  /** Create an element: h("td", {class: "num"}, "123") */
  function h(tag, attrs, ...children) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
      else if (k === "class") node.className = v;
      else node.setAttribute(k, v === true ? "" : v);
    }
    for (const c of children.flat()) {
      if (c === null || c === undefined) continue;
      node.append(c instanceof Node ? c : document.createTextNode(String(c)));
    }
    return node;
  }

  async function api(path) {
    const res = await fetch(path, { headers: { Accept: "application/json" } });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(body.error || `Request failed (${res.status})`);
    return body;
  }

  function showError(err) {
    const box = $("global-error");
    box.textContent = `Could not load data: ${err.message}`;
    box.hidden = false;
  }

  /**
   * Build a table.
   * columns: [{ key, label, num?, hideSm?, wrap?, render?(row) }]
   */
  function table(columns, rows, { onRowClick, empty = "No rows" } = {}) {
    if (!rows.length) return h("div", { class: "empty" }, empty);
    const cls = (c) => [c.num && "num", c.hideSm && "hide-sm", c.wrap && "wrap"].filter(Boolean).join(" ") || null;
    const thead = h("thead", null, h("tr", null, columns.map((c) => h("th", { class: cls(c), scope: "col" }, c.label))));
    const tbody = h("tbody", null, rows.map((row) => {
      const tr = h("tr", null, columns.map((c) => {
        const v = c.render ? c.render(row) : row[c.key];
        return h("td", { class: cls(c) }, v);
      }));
      if (onRowClick) {
        tr.className = "clickable";
        tr.tabIndex = 0;
        tr.addEventListener("click", () => onRowClick(row));
        tr.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onRowClick(row); } });
      }
      return tr;
    }));
    return h("table", null, thead, tbody);
  }

  const ICONS = {
    PASS: "M5 12l4 4 10-10",
    WARN: "M12 8v5M12 17h.01",
    FAIL: "M7 7l10 10M17 7L7 17",
  };
  function statusBadge(status) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    const p = document.createElementNS("http://www.w3.org/2000/svg", "path");
    p.setAttribute("d", ICONS[status] || ICONS.WARN);
    svg.appendChild(p);
    return h("span", { class: `badge ${status.toLowerCase()}` }, svg, status);
  }

  function debounce(fn, ms) {
    let t;
    return (...args) => { clearTimeout(t); t = setTimeout(() => fn(...args), ms); };
  }

  // ------------------------------------------------------------- theme
  $("theme-toggle").addEventListener("click", () => {
    const root = document.documentElement;
    const isDark = root.dataset.theme
      ? root.dataset.theme === "dark"
      : window.matchMedia("(prefers-color-scheme: dark)").matches;
    root.dataset.theme = isDark ? "light" : "dark";
    try { localStorage.setItem("theme", root.dataset.theme); } catch (e) { /* storage blocked */ }
  });

  // ------------------------------------------------------------- tabs
  const tabs = Array.from(document.querySelectorAll('[role="tab"]'));
  const loaded = new Set();
  const loaders = { overview: loadOverview, customers: loadCustomers, products: loadProducts, quality: loadQuality };

  function activate(tab, focus) {
    tabs.forEach((t) => {
      const on = t === tab;
      t.setAttribute("aria-selected", on);
      t.tabIndex = on ? 0 : -1;
      $(t.getAttribute("aria-controls")).hidden = !on;
    });
    if (focus) tab.focus();
    Charts.hideTooltip();
    const name = tab.id.replace("tab-", "");
    if (location.hash !== `#${name}`) history.replaceState(null, "", `#${name}`);
    if (!loaded.has(name)) {
      loaded.add(name);
      loaders[name]().catch((err) => { loaded.delete(name); showError(err); });
    }
  }
  tabs.forEach((t, i) => {
    t.addEventListener("click", () => activate(t));
    t.addEventListener("keydown", (e) => {
      if (e.key === "ArrowRight") activate(tabs[(i + 1) % tabs.length], true);
      if (e.key === "ArrowLeft") activate(tabs[(i - 1 + tabs.length) % tabs.length], true);
    });
  });

  // ------------------------------------------------------------- header
  async function loadHealth() {
    const hlth = await api("/api/health");
    const badge = $("mode-badge");
    const live = hlth.mode === "snowflake";
    badge.textContent = live ? "Live · Snowflake" : "Demo · local CSV";
    badge.classList.add(live ? "live" : "demo");
    badge.title = `${hlth.source}\n${hlth.reason}`;
    $("data-as-of").textContent = hlth.data_as_of ? `Data as of ${hlth.data_as_of} · ${hlth.source}` : hlth.source;
  }

  // ------------------------------------------------------------- overview
  async function loadOverview() {
    const [k, monthly, cats, pays, top, cities] = await Promise.all([
      api("/api/kpis"), api("/api/monthly-sales"), api("/api/categories"),
      api("/api/payment-methods"), api("/api/products?limit=5"), api("/api/cities?limit=8"),
    ]);

    const tile = (label, value, foot, title) =>
      h("div", { class: "kpi", title }, h("div", { class: "kpi-label" }, label),
        h("div", { class: "kpi-value" }, value), h("div", { class: "kpi-foot" }, foot));
    $("kpis").replaceChildren(
      tile("Total revenue", fmt.compactInr(k.total_revenue), `${fmt.inr2(k.total_revenue)}`, "Delivered + Shipped + Processing"),
      tile("Completed orders", fmt.num(k.completed_orders), `of ${fmt.num(k.total_orders)} valid orders`),
      tile("Average order value", fmt.inr(k.average_order_value), `${fmt.num(k.buying_customers)} buying customers`),
      tile("Cancellation rate", fmt.pct(k.cancellation_rate_pct), `${fmt.num(k.cancelled_orders)} cancelled · ${fmt.num(k.returned_orders)} returned`),
    );

    Charts.barChart($("chart-monthly"), monthly.map((m) => ({
      label: fmt.month(m.month_label), short: fmt.monthShort(m.month_label), value: m.total_revenue,
      tooltip: [["Revenue", fmt.inr(m.total_revenue)], ["Orders", fmt.num(m.total_orders)],
                ["Avg order", fmt.inr(m.average_order_value)],
                ["vs prev. month", m.revenue_growth_pct == null ? "—" : `${m.revenue_growth_pct > 0 ? "+" : ""}${m.revenue_growth_pct.toFixed(1)}%`]],
    })), { valueFormat: fmt.compactInr, axisFormat: fmt.compactInr, labelMax: true });

    $("table-monthly").replaceChildren(table([
      { key: "month_label", label: "Month", render: (r) => fmt.month(r.month_label) },
      { key: "total_orders", label: "Orders", num: true, render: (r) => fmt.num(r.total_orders) },
      { key: "total_revenue", label: "Revenue", num: true, render: (r) => fmt.inr(r.total_revenue) },
      { key: "average_order_value", label: "Avg order", num: true, render: (r) => fmt.inr2(r.average_order_value) },
      { key: "unique_customers", label: "Customers", num: true, render: (r) => fmt.num(r.unique_customers) },
      { key: "revenue_growth_pct", label: "MoM growth", num: true, render: (r) => (r.revenue_growth_pct == null ? "—" : fmt.pct(r.revenue_growth_pct)) },
    ], monthly));

    Charts.barChart($("chart-categories"), cats.map((c) => ({
      label: c.category, value: c.revenue,
      tooltip: [["Revenue", fmt.inr(c.revenue)], ["Completed orders", fmt.num(c.completed_orders)],
                ["Units sold", fmt.num(c.units_sold)], ["Cancelled/returned", fmt.pct(c.lost_order_pct)]],
    })), { orientation: "horizontal", valueFormat: fmt.compactInr });

    Charts.barChart($("chart-payments"), pays.map((p) => ({
      label: p.payment_method, value: p.pct_of_orders,
      tooltip: [["Orders", fmt.num(p.orders)], ["Share", fmt.pct(p.pct_of_orders)], ["Revenue", fmt.inr(p.revenue)]],
    })), { orientation: "horizontal", valueFormat: (v) => `${v.toFixed(1)}%` });

    $("table-top-products").replaceChildren(table([
      { key: "product_rank", label: "#", num: true },
      { key: "product_name", label: "Product" },
      { key: "category", label: "Category", hideSm: true, render: (r) => h("span", { class: "muted" }, r.category) },
      { key: "total_units_sold", label: "Units", num: true, render: (r) => fmt.num(r.total_units_sold) },
      { key: "total_revenue", label: "Revenue", num: true, render: (r) => fmt.inr(r.total_revenue) },
    ], top));

    $("table-cities").replaceChildren(table([
      { key: "city", label: "City" },
      { key: "state", label: "State", hideSm: true, render: (r) => h("span", { class: "muted" }, r.state) },
      { key: "buying_customers", label: "Customers", num: true, render: (r) => fmt.num(r.buying_customers) },
      { key: "revenue", label: "Revenue", num: true, render: (r) => fmt.inr(r.revenue) },
    ], cities));
  }

  document.querySelectorAll("[data-toggle-table]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const wrap = $(`table-${btn.dataset.toggleTable}`);
      wrap.hidden = !wrap.hidden;
      btn.textContent = wrap.hidden ? "Show table" : "Hide table";
    });
  });

  // ------------------------------------------------------------- customers
  const custState = { page: 1, pageSize: 20, search: "", segment: "" };
  let filtersPromise = null;
  const getFilters = () => (filtersPromise ||= api("/api/filters"));

  async function loadCustomers() {
    const [segments, filters] = await Promise.all([api("/api/segments"), getFilters()]);
    Charts.barChart($("chart-segments"), segments.map((s) => ({
      label: s.customer_segment, value: s.segment_revenue,
      tooltip: [["Customers", fmt.num(s.customers)], ["Revenue", fmt.inr(s.segment_revenue)], ["Share of revenue", fmt.pct(s.pct_of_revenue)]],
    })), { orientation: "horizontal", valueFormat: fmt.compactInr });

    const sel = $("customer-segment");
    filters.segments.forEach((s) => sel.append(h("option", { value: s }, s)));
    sel.addEventListener("change", () => { custState.segment = sel.value; custState.page = 1; refreshCustomers(); });
    $("customer-search").addEventListener("input", debounce((e) => {
      custState.search = e.target.value.trim(); custState.page = 1; refreshCustomers();
    }, 250));
    await refreshCustomers();
  }

  async function refreshCustomers() {
    const q = new URLSearchParams({ page: custState.page, page_size: custState.pageSize });
    if (custState.search) q.set("search", custState.search);
    if (custState.segment) q.set("segment", custState.segment);
    const data = await api(`/api/customers?${q}`).catch((err) => { showError(err); return null; });
    if (!data) return;
    $("table-customers").replaceChildren(table([
      { key: "spending_rank", label: "Rank", num: true },
      { key: "customer_id", label: "ID", hideSm: true, render: (r) => h("span", { class: "mono" }, r.customer_id) },
      { key: "customer_name", label: "Name" },
      { key: "city", label: "City", hideSm: true },
      { key: "customer_segment", label: "Segment", hideSm: true },
      { key: "total_orders", label: "Orders", num: true },
      { key: "total_spending", label: "Spending", num: true, render: (r) => fmt.inr(r.total_spending) },
      { key: "average_order_value", label: "Avg order", num: true, hideSm: true, render: (r) => fmt.inr(r.average_order_value) },
      { key: "last_purchase_date", label: "Last purchase", hideSm: true, render: (r) => fmt.date(r.last_purchase_date) },
    ], data.items, { onRowClick: (r) => openCustomer(r.customer_id), empty: "No customers match your filters" }));

    const pages = Math.max(1, Math.ceil(data.total / data.page_size));
    const first = data.total ? (data.page - 1) * data.page_size + 1 : 0;
    const last = Math.min(data.total, data.page * data.page_size);
    $("customer-pager").replaceChildren(
      h("span", null, `${fmt.num(first)}–${fmt.num(last)} of ${fmt.num(data.total)} customers`),
      h("div", { class: "pager-btns" },
        h("button", { class: "btn", type: "button", disabled: data.page <= 1,
                      onclick: () => { custState.page -= 1; refreshCustomers(); } }, "Previous"),
        h("button", { class: "btn", type: "button", disabled: data.page >= pages,
                      onclick: () => { custState.page += 1; refreshCustomers(); } }, "Next")),
    );
  }

  const dialog = $("customer-dialog");
  $("drawer-close").addEventListener("click", () => dialog.close());
  dialog.addEventListener("click", (e) => { if (e.target === dialog) dialog.close(); });

  async function openCustomer(id) {
    $("drawer-title").textContent = id;
    $("drawer-body").replaceChildren(h("div", { class: "empty" }, "Loading…"));
    if (!dialog.open) dialog.showModal();
    try {
      const { customer: c, recent_orders: orders } = await api(`/api/customers/${encodeURIComponent(id)}`);
      $("drawer-title").textContent = `${c.customer_name} · ${c.customer_id}`;
      const fact = (label, value) => h("div", { class: "fact" }, h("small", null, label), h("span", null, value));
      $("drawer-body").replaceChildren(
        h("div", { class: "facts" },
          fact("Segment", c.customer_segment), fact("Spending rank", `#${c.spending_rank}`),
          fact("Total spending", fmt.inr2(c.total_spending)), fact("Completed orders", fmt.num(c.total_orders)),
          fact("Average order", fmt.inr2(c.average_order_value)), fact("Last purchase", fmt.date(c.last_purchase_date)),
          fact("Cancelled / returned", `${c.cancelled_orders} / ${c.returned_orders}`),
          fact("Location", `${c.city}, ${c.state}`),
          fact("Email", c.email || "Missing (flagged)"), fact("Registered", fmt.date(c.registration_date))),
        h("h3", null, `Recent orders (${orders.length})`),
        h("div", { class: "table-wrap" }, table([
          { key: "order_date", label: "Date", render: (r) => fmt.date(r.order_date) },
          { key: "product_name", label: "Product", wrap: true },
          { key: "quantity", label: "Qty", num: true },
          { key: "order_status", label: "Status" },
          { key: "net_revenue", label: "Revenue", num: true, render: (r) => fmt.inr(r.net_revenue) },
        ], orders, { empty: "This customer has not placed any orders" })),
      );
    } catch (err) {
      $("drawer-body").replaceChildren(h("div", { class: "alert" }, err.message));
    }
  }

  // ------------------------------------------------------------- products
  async function loadProducts() {
    const filters = await getFilters();
    const cat = $("product-category");
    filters.categories.forEach((c) => cat.append(h("option", { value: c }, c)));
    cat.addEventListener("change", refreshProducts);
    $("product-sort").addEventListener("change", refreshProducts);
    await refreshProducts();
  }

  async function refreshProducts() {
    const q = new URLSearchParams({ sort: $("product-sort").value, limit: 200 });
    if ($("product-category").value) q.set("category", $("product-category").value);
    const rows = await api(`/api/products?${q}`).catch((err) => { showError(err); return null; });
    if (!rows) return;
    const maxShare = Math.max(...rows.map((r) => r.revenue_share_pct), 0.01);
    $("table-products").replaceChildren(table([
      { key: "product_rank", label: "Rank", num: true },
      { key: "category_rank", label: "In category", num: true, hideSm: true },
      { key: "product_id", label: "ID", hideSm: true, render: (r) => h("span", { class: "mono" }, r.product_id) },
      { key: "product_name", label: "Product" },
      { key: "category", label: "Category", render: (r) => h("span", { class: "muted" }, r.category) },
      { key: "price", label: "Price", num: true, hideSm: true, render: (r) => fmt.inr(r.price) },
      { key: "stock_status", label: "Stock", hideSm: true },
      { key: "total_units_sold", label: "Units", num: true, render: (r) => fmt.num(r.total_units_sold) },
      { key: "total_revenue", label: "Revenue", num: true, render: (r) => fmt.inr(r.total_revenue) },
      { key: "revenue_share_pct", label: "Share", hideSm: true, render: (r) => h("span", null,
          h("span", { class: "share", style: `width:${Math.round(60 * r.revenue_share_pct / maxShare)}px`, "aria-hidden": "true" }),
          fmt.pct(r.revenue_share_pct)) },
    ], rows));
  }

  // ------------------------------------------------------------- data quality
  async function loadQuality() {
    const [pipe, dq, rej] = await Promise.all([api("/api/pipeline"), api("/api/data-quality"), api("/api/rejected-records")]);

    const box = (label, value) => h("div", { class: "flow-box" }, h("small", null, label), fmt.num(value));
    $("pipeline-flow").replaceChildren(...pipe.map((p) => h("div", { class: "flow-row" },
      h("div", { class: "flow-entity" }, p.entity),
      h("div", { class: "flow-steps" },
        box("RAW", p.raw_rows), h("span", { class: "flow-arrow", "aria-hidden": "true" }, "→"),
        box("Transformed", p.transformed_rows), h("span", { class: "flow-arrow" }, "+"),
        box("Rejected", p.rejected_rows)),
      statusBadge(p.balanced ? "PASS" : "FAIL"))));

    $("dq-run").textContent = dq.run_timestamp ? `Latest run: ${dq.run_timestamp} · ${dq.checks.length} checks` : "No run found - execute sql/06_data_quality.sql";
    $("dq-summary").replaceChildren(
      h("span", { class: "badge pass" }, `${dq.summary.pass} pass`),
      h("span", { class: "badge warn" }, `${dq.summary.warn} warn`),
      h("span", { class: "badge fail" }, `${dq.summary.fail} fail`));
    $("table-dq").replaceChildren(table([
      { key: "status", label: "Status", render: (r) => statusBadge(r.status) },
      { key: "layer", label: "Layer", hideSm: true },
      { key: "table_name", label: "Table", hideSm: true, render: (r) => h("span", { class: "mono" }, r.table_name) },
      { key: "check_name", label: "Check", render: (r) => h("span", { class: "mono" }, r.check_name) },
      { key: "severity", label: "Severity", hideSm: true, render: (r) => h("span", { class: "muted" }, r.severity) },
      { key: "records_checked", label: "Checked", num: true, hideSm: true, render: (r) => fmt.num(r.records_checked) },
      { key: "failed_records", label: "Failed", num: true, render: (r) => fmt.num(r.failed_records) },
      { key: "action_taken", label: "Action", wrap: true, hideSm: true, render: (r) => h("span", { class: "muted" }, r.action_taken) },
    ], dq.checks));

    const sel = $("reject-reason");
    rej.reasons.forEach((r) => sel.append(h("option", { value: r.rejection_reason }, `${r.rejection_reason} (${r.count})`)));
    sel.addEventListener("change", async () => {
      const q = sel.value ? `?reason=${encodeURIComponent(sel.value)}` : "";
      const data = await api(`/api/rejected-records${q}`).catch((err) => { showError(err); return null; });
      if (data) renderRejected(data);
    });
    renderRejected(rej);
  }

  function renderRejected(data) {
    $("table-rejected").replaceChildren(table([
      { key: "source_table", label: "Source", render: (r) => h("span", { class: "mono" }, r.source_table) },
      { key: "record_key", label: "Key", render: (r) => h("span", { class: "mono" }, r.record_key ?? "NULL") },
      { key: "rejection_reason", label: "Reason", render: (r) => h("span", { class: "mono" }, r.rejection_reason) },
      { key: "record_content", label: "Record", render: (r) => h("details", { class: "json" },
          h("summary", null, "View JSON"), h("pre", null, JSON.stringify(r.record_content, null, 2))) },
    ], data.items, { empty: "No rejected records" }));
  }

  // ------------------------------------------------------------- start
  loadHealth().catch(showError);
  const tabFromHash = () => tabs.find((t) => t.id === `tab-${location.hash.slice(1)}`);
  window.addEventListener("hashchange", () => {
    const t = tabFromHash();
    if (t && t.getAttribute("aria-selected") !== "true") activate(t);
  });
  activate(tabFromHash() || tabs[0]);
})();
