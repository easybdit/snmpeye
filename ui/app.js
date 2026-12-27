// SNMPeye UI: overview, device pages and host pages with graphs.
// Uses only the server's JSON API. No build step, no external libraries.
(function () {
  "use strict";

  const cfg = Object.assign({ apiBase: "", refreshSeconds: 30 }, window.SNMPEYE_UI || {});
  const i18n = window.SNMPEYE_I18N;
  const charts = window.SNMPEYE_CHARTS;
  const $ = (id) => document.getElementById(id);
  const t = (key, params) => i18n.t(key, params);
  const zone = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  const RANGES = { "1h": 3600, "6h": 21600, "24h": 86400 };
  const RANGE_KEYS = { "1h": "range.1h", "6h": "range.6h", "24h": "range.24h" };
  const COUNTER_HINT = /octets|errors|packets|discards/;

  const state = { targets: [], agents: [], alerts: { active: [], history: [] }, range: "1h", search: "", onlyDown: false };
  let lastRoute = "";

  function esc(text) {
    return String(text).replace(/[&<>"']/g, (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  function ago(epochSeconds) {
    if (!epochSeconds) return t("time.never");
    const s = Math.max(0, Math.round(Date.now() / 1000 - epochSeconds));
    if (s < 60) return t("time.secondsAgo", { n: s });
    if (s < 3600) return t("time.minutesAgo", { n: Math.round(s / 60) });
    return t("time.hoursAgo", { n: Math.round(s / 3600) });
  }

  function localTime(epochSeconds) {
    if (!epochSeconds) return "-";
    return new Intl.DateTimeFormat(i18n.current, { dateStyle: "medium", timeStyle: "medium", timeZone: zone })
      .format(new Date(epochSeconds * 1000));
  }

  function human(bytes) {
    if (bytes == null) return "-";
    const units = ["B", "KB", "MB", "GB", "TB"];
    let v = bytes, i = 0;
    while (v >= 1024 && i < units.length - 1) { v /= 1024; i++; }
    return new Intl.NumberFormat(i18n.current, { maximumFractionDigits: v >= 10 || i === 0 ? 0 : 1 }).format(v) + " " + units[i];
  }

  function percent(part, whole) {
    if (part == null || !whole) return "-";
    return new Intl.NumberFormat(i18n.current, { style: "percent", maximumFractionDigits: 0 }).format(part / whole);
  }

  function badge(ok, okKey, badKey) {
    return ok ? '<span class="badge ok">' + esc(t(okKey)) + "</span>" : '<span class="badge bad">' + esc(t(badKey)) + "</span>";
  }

  async function getJson(path) {
    const res = await fetch(cfg.apiBase + path, { headers: { Accept: "application/json" }, cache: "no-store" });
    if (!res.ok) throw new Error(path + " returned " + res.status);
    return res.json();
  }

  function setView(html) {
    $("view").innerHTML = html;
  }

  // ------------------------------------------------------------ overview

  function targetRows(list) {
    return list.map((x) => {
      const details = x.up ? t("detail.samples", { count: x.samples.length }) : (x.error || t("detail.noAnswer"));
      return '<tr><td><a href="#/device/' + encodeURIComponent(x.name) + '">' + esc(x.name) + "</a></td><td>" +
        badge(x.up, "state.up", "state.down") + '</td><td title="' + esc(localTime(x.checked_at)) + '">' +
        esc(ago(x.checked_at)) + "</td><td>" + esc(details) + "</td></tr>";
    });
  }

  function agentRows(list) {
    return list.map((a) => {
      const m = a.metrics || {};
      return '<tr><td><a href="#/host/' + encodeURIComponent(a.host) + '">' + esc(a.host) + "</a></td><td>" +
        badge(!a.stale, "state.online", "state.stale") + '</td><td title="' + esc(localTime(a.last_seen)) + '">' +
        esc(ago(a.last_seen)) + "</td><td>" + (m.load1 != null ? m.load1.toFixed(2) : "-") + "</td><td>" +
        percent(m.memory_available_bytes, m.memory_total_bytes) + " (" + human(m.memory_available_bytes) + ")</td><td>" +
        percent(m.disk_used_bytes, m.disk_total_bytes) + "</td></tr>";
    });
  }

  function alertRows() {
    const rows = [];
    for (const a of state.alerts.active || []) {
      rows.push("<tr><td>-</td><td>" + esc(a.rule) + "</td><td>" + badge(false, "state.firing", "state.firing") +
        "</td><td>" + esc(Object.entries(a.labels).map(([k, v]) => k + "=" + v).join(", ")) + "</td></tr>");
    }
    for (const e of (state.alerts.history || []).slice(0, 50)) {
      rows.push("<tr><td>" + esc(localTime(e.timestamp)) + "</td><td>" + esc(e.rule) + "</td><td>" +
        (e.state === "firing" ? badge(false, "state.firing", "state.firing") : badge(true, "state.resolved", "state.resolved")) +
        "</td><td>" + esc(e.title) + "</td></tr>");
    }
    return rows;
  }

  function table(headKeys, rows, emptyKey, colspan) {
    const head = headKeys.map((k) => "<th>" + esc(t(k)) + "</th>").join("");
    const body = rows.length ? rows.join("") : '<tr><td colspan="' + colspan + '" class="empty">' + esc(t(emptyKey)) + "</td></tr>";
    return '<div class="table-wrap"><table><thead><tr>' + head + "</tr></thead><tbody>" + body + "</tbody></table></div>";
  }

  function renderOverview() {
    const q = state.search.trim().toLowerCase();
    const targets = state.targets.filter((x) => (!q || x.name.toLowerCase().includes(q)) && (!state.onlyDown || !x.up));
    const agents = state.agents.filter((a) => !q || a.host.toLowerCase().includes(q));
    setView(
      '<div class="toolbar"><input id="search" type="search" value="' + esc(state.search) + '" placeholder="' + esc(t("search.placeholder")) + '" aria-label="' + esc(t("search.placeholder")) + '">' +
      '<label><input id="only-down" type="checkbox" ' + (state.onlyDown ? "checked" : "") + "> " + esc(t("filter.onlyDown")) + '</label><span class="spacer"></span></div>' +
      "<section><h2>" + esc(t("section.targets")) + "</h2>" +
      table(["table.target", "table.state", "table.lastPoll", "table.details"], targetRows(targets), "empty.targets", 4) + "</section>" +
      "<section><h2>" + esc(t("section.agents")) + "</h2>" +
      table(["table.host", "table.state", "table.lastSeen", "table.load1", "table.memoryFree", "table.diskUsed"], agentRows(agents), "empty.agents", 6) + "</section>" +
      "<section><h2>" + esc(t("section.alerts")) + "</h2>" +
      table(["table.when", "table.rule", "table.state", "table.event"], alertRows(), "empty.alerts", 4) + "</section>"
    );
    $("search").addEventListener("input", (e) => { state.search = e.target.value; renderOverview(); });
    $("only-down").addEventListener("change", (e) => { state.onlyDown = e.target.checked; renderOverview(); });
  }

  // ------------------------------------------------------------ device and host pages

  function rangeBar() {
    return '<div class="toolbar"><span class="muted">' + esc(t("range.label")) + '</span><div class="segmented">' +
      Object.keys(RANGES).map((r) => '<button data-range="' + r + '"' + (r === state.range ? ' class="active"' : "") + ">" +
        esc(t(RANGE_KEYS[r])) + "</button>").join("") + "</div></div>";
  }

  function bindRange() {
    document.querySelectorAll("[data-range]").forEach((b) => b.addEventListener("click", () => {
      state.range = b.dataset.range;
      route(true);
    }));
  }

  async function historyFor(metric, filters) {
    const q = new URLSearchParams({ metric, since: String(RANGES[state.range]) });
    for (const [k, v] of Object.entries(filters || {})) q.set(k, v);
    const data = await getJson("/api/v1/history?" + q.toString());
    return data.series || [];
  }

  function seriesName(labels) {
    const parts = Object.entries(labels).filter(([k]) => k !== "target" && k !== "host").map(([k, v]) => k + " " + v);
    return parts.length ? parts.join(" ") : t("chart.value");
  }

  // Returns the card HTML at once and fills the chart after the data arrives,
  // so a slow or failed request only affects its own card.
  function chartBlock(title, metric, filters, asRate, unit) {
    const id = "c-" + Math.random().toString(36).slice(2);
    historyFor(metric, filters).then((raw) => {
      const box = document.getElementById(id);
      if (!box) return;
      const series = raw.map((s) => ({ name: seriesName(s.labels), points: asRate ? charts.rate(s.points) : s.points }));
      charts.draw(box, series, { unit, noData: t("chart.noData") });
    }).catch((err) => {
      const box = document.getElementById(id);
      if (box) box.innerHTML = '<p class="card-error">' + esc(t("chart.error", { error: err.message })) + "</p>";
    });
    return '<article class="card"><h3>' + esc(title) + '</h3><div id="' + id + '" class="chart-box"><p class="muted">' +
      esc(t("chart.loading")) + "</p></div></article>";
  }

  async function renderDevice(name) {
    const target = state.targets.find((x) => x.name === name);
    if (!target) return setView('<p class="muted">' + esc(t("not.found")) + "</p>");
    const latest = target.samples.map((s) => "<tr><td>" + esc(s.metric) + "</td><td>" + esc(seriesName(s.labels)) +
      "</td><td>" + esc(charts.fmt(s.value)) + "</td></tr>");
    const metrics = [...new Set(target.samples.map((s) => s.metric))].filter((m) => m !== "up");
    const blocks = [chartBlock(t("chart.reachable"), "up", { target: name }, false, "")];
    for (const m of metrics) {
      const counter = COUNTER_HINT.test(m);
      blocks.push(chartBlock(counter ? m + " (" + t("chart.perSecond") + ")" : m, m, { target: name }, counter, counter ? "/s" : ""));
    }
    setView(
      '<a class="crumb" href="#/">' + esc(t("nav.back")) + "</a>" +
      '<div class="page-title"><h2>' + esc(name) + "</h2>" + badge(target.up, "state.up", "state.down") + "</div>" +
      '<p class="muted">' + esc(target.up ? "" : target.error) + "</p>" +
      rangeBar() + '<div class="grid">' + blocks.join("") + "</div>" +
      '<section class="card-wide"><h3>' + esc(t("section.latest")) + "</h3>" +
      table(["table.metric", "table.labels", "table.value"], latest, "empty.targets", 3) + "</section>"
    );
    bindRange();
  }

  async function renderHost(name) {
    const host = state.agents.find((a) => a.host === name);
    if (!host) return setView('<p class="muted">' + esc(t("not.found")) + "</p>");
    const m = host.metrics || {};
    const facts = [
      ["table.load1", m.load1 != null ? m.load1.toFixed(2) : "-"],
      ["table.memoryFree", percent(m.memory_available_bytes, m.memory_total_bytes) + " (" + human(m.memory_available_bytes) + ")"],
      ["table.diskUsed", percent(m.disk_used_bytes, m.disk_total_bytes)],
    ].map(([k, v]) => "<tr><td>" + esc(t(k)) + "</td><td>" + esc(v) + "</td></tr>").join("");
    const blocks = [
      chartBlock(t("table.load1"), "host_load1", { host: name }, false, ""),
      chartBlock(t("chart.memoryAvailable"), "host_memory_available_bytes", { host: name }, false, "B"),
      chartBlock(t("chart.diskUsed"), "host_disk_used_bytes", { host: name }, false, "B"),
    ];
    setView(
      '<a class="crumb" href="#/">' + esc(t("nav.back")) + "</a>" +
      '<div class="page-title"><h2>' + esc(name) + "</h2>" + badge(!host.stale, "state.online", "state.stale") + "</div>" +
      '<p class="muted">' + esc(t("table.lastSeen")) + ": " + esc(ago(host.last_seen)) + "</p>" +
      rangeBar() + '<div class="grid">' + blocks.join("") + "</div>" +
      '<section class="card-wide"><h3>' + esc(t("section.latest")) + "</h3><table><tbody>" + facts + "</tbody></table></section>"
    );
    bindRange();
  }

  // ------------------------------------------------------------ routing and refresh

  function currentRoute() {
    const h = (location.hash || "#/").replace(/^#/, "");
    if (h.startsWith("/device/")) return { kind: "device", name: decodeURIComponent(h.slice(8)) };
    if (h.startsWith("/host/")) return { kind: "host", name: decodeURIComponent(h.slice(6)) };
    return { kind: "overview" };
  }

  async function route(force) {
    const r = currentRoute();
    const key = r.kind + ":" + (r.name || "") + ":" + state.range;
    if (!force && key === lastRoute && r.kind === "overview") return renderOverview();
    lastRoute = key;
    if (r.kind === "device") await renderDevice(r.name);
    else if (r.kind === "host") await renderHost(r.name);
    else renderOverview();
  }

  async function refresh() {
    try {
      const [targets, agents, alerts] = await Promise.all([
        getJson("/api/v1/targets"),
        getJson("/api/v1/agents"),
        getJson("/api/v1/alerts").catch(() => ({ active: [], history: [] })),
      ]);
      state.targets = targets;
      state.agents = agents;
      state.alerts = alerts;
      $("status").textContent = t("status.updated", { time: new Date().toLocaleTimeString(i18n.current, { timeZone: zone }) });
      $("status").className = "ok-text";
      await route(true);
    } catch (err) {
      $("status").textContent = t("status.unreachable", { error: err.message });
      $("status").className = "bad-text";
    }
  }

  function renderFooter() {
    $("api-base").textContent = cfg.apiBase || t("footer.sameOrigin");
    $("refresh-text").textContent = t("footer.refresh", { seconds: cfg.refreshSeconds });
    $("tz-text").textContent = t("footer.timezone", { zone });
    $("lang-select").value = i18n.current;
  }

  $("lang-select").addEventListener("change", async (e) => { await i18n.setLanguage(e.target.value); });
  window.addEventListener("snmpeye:lang", () => { renderFooter(); lastRoute = ""; refresh(); });
  window.addEventListener("hashchange", () => { lastRoute = ""; route(true); });

  (async () => {
    await i18n.ready;
    renderFooter();
    await refresh();
    setInterval(refresh, cfg.refreshSeconds * 1000);
  })();
})();
