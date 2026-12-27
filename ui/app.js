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

  const state = { targets: [], agents: [], alerts: { active: [], history: [] }, status: null, setup: null, signedIn: false, recoveryCode: null, recoverOpen: false, newAgentToken: null, templateNames: [], range: "1h", search: "", onlyDown: false };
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
    // highlight the current section in the top bar
    const r = currentRoute();
    const active = r.kind === "devices" ? "devices" : r.kind === "overview" ? "overview" : "";
    document.querySelectorAll("[data-nav]").forEach((a) => a.classList.toggle("active", a.dataset.nav === active));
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

  const CHECK_KEYS = { database: "check.database", admin_token: "check.admin_token", polling: "check.polling", agents: "check.agents" };

  function healthCard() {
    const st = state.status;
    if (!st || !st.checks) return "";
    const items = st.checks.map((c) => {
      const kind = c.ok === true ? "ok" : c.ok === false ? "bad" : "idle";
      return '<li class="check-item ' + kind + '"><span class="check-dot"></span><div><strong>' +
        esc(t(CHECK_KEYS[c.id] || c.id)) + "</strong><span>" + esc(c.detail) + "</span></div></li>";
    }).join("");
    const last = st.last_poll ? t("health.lastPoll", { time: ago(st.last_poll) }) : t("health.noPoll");
    return '<section class="card card-wide"><div class="page-title"><h3>' + esc(t("section.health")) + '</h3><span class="muted">' +
      esc(last) + '</span></div><ul class="checks">' + items + "</ul></section>";
  }

  function renderOverview() {
    const q = state.search.trim().toLowerCase();
    const targets = state.targets.filter((x) => (!q || x.name.toLowerCase().includes(q)) && (!state.onlyDown || !x.up));
    const agents = state.agents.filter((a) => !q || a.host.toLowerCase().includes(q));
    setView(
      healthCard() +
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

  // ------------------------------------------------------------ devices (add, edit, test, delete)

  const PROFILE_NAMES = ["standard-router", "linux-snmpd"];
  
  function isSignedIn() { return !!state.signedIn; }

  async function callApi(method, path, body) {
    const headers = { Accept: "application/json" };
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (method !== "GET") headers["X-Requested-With"] = "snmpeye"; // with the session cookie this proves a same-site request
    const res = await fetch(cfg.apiBase + path, {
      method, headers, cache: "no-store", body: body !== undefined ? JSON.stringify(body) : undefined,
    });
    let data = null;
    if (res.status !== 204) { try { data = await res.json(); } catch (_) { data = null; } }
    if (!res.ok) {
      const err = new Error(data && data.error ? data.error : "HTTP " + res.status);
      err.status = res.status;
      throw err;
    }
    return data;
  }

  function flash(kind, text) {
    const box = $("flash");
    if (!box) return;
    box.className = "flash " + kind;
    box.textContent = text;
    box.hidden = false;
  }

  function errorText(err) {
    if (err.status === 401 || err.status === 403) return t("admin.refused") + " (" + err.message + ")";
    return t("msg.error", { error: err.message });
  }

  function fieldValue(form, name) {
    const el = form.elements[name];
    if (!el) return undefined;
    return el.type === "checkbox" ? el.checked : el.value;
  }

  function deviceForm(dev) {
    const d = dev || { name: "", host: "", port: 161, profile: "standard-router", timeout: 2, retries: 1, enabled: true };
    const editing = !!dev;
    const options = ["", ...PROFILE_NAMES, ...(state.templateNames || [])].map((v) =>
      '<option value="' + esc(v) + '"' + (v === d.profile ? " selected" : "") + ">" + esc(v || "-") + "</option>").join("");
    return '<form id="device-form" class="form-grid" autocomplete="off">' +
      '<label><span>' + esc(t("form.name")) + '</span><input name="name" required pattern="[A-Za-z0-9][A-Za-z0-9._-]{0,62}" value="' + esc(d.name) + '"' + (editing ? " readonly" : "") + "></label>" +
      '<label><span>' + esc(t("form.host")) + '</span><input name="host" required value="' + esc(d.host) + '" placeholder="192.0.2.1"></label>' +
      '<label><span>' + esc(t("form.port")) + '</span><input name="port" type="number" min="1" max="65535" value="' + esc(d.port) + '"></label>' +
      '<label><span>' + esc(t("form.community")) + '</span><input name="community" type="password" ' + (editing ? "" : "required ") +
      'placeholder="' + esc(editing ? t("form.communityKeep") : "") + '"></label>' +
      '<label><span>' + esc(t("form.profile")) + '</span><select name="profile">' + options + "</select></label>" +
      '<label><span>' + esc(t("form.timeout")) + '</span><input name="timeout" type="number" step="0.5" min="0.5" max="30" value="' + esc(d.timeout) + '"></label>' +
      '<label><span>' + esc(t("form.retries")) + '</span><input name="retries" type="number" min="0" max="5" value="' + esc(d.retries) + '"></label>' +
      '<label class="check"><input name="enabled" type="checkbox"' + (d.enabled ? " checked" : "") + "> " + esc(t("form.enabled")) + "</label>" +
      '<div class="form-actions"><button type="submit" class="primary">' + esc(t("form.save")) + "</button>" +
      (editing ? '<button type="button" id="btn-test" class="ghost">' + esc(t("form.test")) + "</button>" +
                 '<button type="button" id="btn-delete" class="danger">' + esc(t("form.delete")) + "</button>" : "") +
      '<a class="ghost-link" href="#/devices">' + esc(t("form.cancel")) + "</a></div></form>";
  }

  // Shown once after setup or a reset. The code is kept only in this page's memory.
  function recoveryBox() {
    if (!state.recoveryCode) return "";
    return '<section class="card recovery"><h3>' + esc(t("recovery.title")) + '</h3><p class="muted">' + esc(t("recovery.text")) + "</p>" +
      '<div class="wiz-generated"><code id="recovery-code">' + esc(state.recoveryCode) + "</code>" +
      '<button type="button" class="ghost" id="recovery-copy">' + esc(t("wizard.gen.copy")) + "</button>" +
      '<p class="wiz-note">' + esc(t("recovery.note")) + "</p></div>" +
      '<button type="button" class="primary" id="recovery-saved">' + esc(t("recovery.saved")) + "</button></section>";
  }

  function bindRecoveryBox() {
    const copy = $("recovery-copy");
    if (copy) copy.addEventListener("click", async () => {
      try { await navigator.clipboard.writeText(state.recoveryCode); copy.textContent = t("wizard.gen.copied"); } catch (_) { /* manual copy */ }
    });
    const saved = $("recovery-saved");
    if (saved) saved.addEventListener("click", () => { state.recoveryCode = null; route(true); });
  }

  function adminBar() {
    if (isSignedIn()) {
      return '<div class="admin-bar"><span class="badge ok">' + esc(t("login.signedIn")) + '</span>' +
        '<button type="button" id="btn-logout" class="ghost">' + esc(t("login.signOut")) + "</button></div>";
    }
    if (state.recoverOpen) {
      return '<form id="recover-form" class="card recover-form" autocomplete="off"><h3>' + esc(t("recover.title")) + '</h3>' +
        '<p class="muted">' + esc(t("recover.text")) + "</p>" +
        '<div class="form-grid">' +
        '<label><span>' + esc(t("recover.code")) + '</span><input name="code" required autocomplete="off" placeholder="XXXXX-XXXXX-XXXXX-XXXXX"></label>' +
        '<label><span>' + esc(t("wizard.password.label")) + '</span><input name="password" type="password" minlength="12" required autocomplete="new-password"></label>' +
        '<label><span>' + esc(t("wizard.password.confirm")) + '</span><input name="confirm" type="password" minlength="12" required autocomplete="new-password"></label>' +
        "</div>" +
        '<div class="form-actions"><button type="submit" class="primary">' + esc(t("recover.submit")) + '</button>' +
        '<button type="button" class="ghost" id="btn-recover-back">' + esc(t("form.cancel")) + '</button>' +
        '<span id="recover-msg" class="card-error" hidden></span></div></form>';
    }
    return '<form id="login-form" class="admin-bar login-bar" autocomplete="current-password">' +
      '<span>' + esc(t("login.needed")) + '</span>' +
      '<input name="password" type="password" required autocomplete="current-password" aria-label="' + esc(t("login.password")) + '" placeholder="' + esc(t("login.password")) + '">' +
      '<button type="submit" class="primary">' + esc(t("login.submit")) + "</button>" +
      '<button type="button" class="ghost" id="btn-forgot">' + esc(t("login.forgot")) + "</button>" +
      '<span id="login-msg" class="card-error" hidden></span></form>';
  }

  // ------------------------------------------------------------ host agents (registered in the UI)

  function agentSection(agents, token) {
    const rows = agents.map((a) => '<tr><td>' + esc(a.name) + "</td><td>" + esc(localTime(a.created_at)) +
      '</td><td>' + (isSignedIn() ? '<button type="button" class="danger" data-del-agent="' + esc(a.name) + '">' + esc(t("form.delete")) + "</button>" : "") +
      "</td></tr>");
    const tokenBox = token
      ? '<div class="wiz-generated"><strong>' + esc(t("agents.tokenTitle")) + '</strong><code>' + esc(token) + "</code>" +
        '<p class="wiz-note">' + esc(t("agents.tokenNote")) + "</p>" +
        '<button type="button" class="primary" id="agent-token-saved">' + esc(t("recovery.saved")) + "</button></div>"
      : "";
    const form = isSignedIn()
      ? '<form id="agent-form" class="form-grid agent-form"><label><span>' + esc(t("agents.name")) + '</span>' +
        '<input name="name" required pattern="[A-Za-z0-9][A-Za-z0-9._-]{0,62}" placeholder="web-1"></label>' +
        '<div class="form-actions"><button type="submit" class="primary">' + esc(t("agents.create")) + "</button></div></form>"
      : '<p class="muted">' + esc(t("agents.signInFirst")) + "</p>";
    return '<section class="card card-wide"><h3>' + esc(t("agents.title")) + '</h3><p class="muted">' + esc(t("agents.intro")) + "</p>" +
      tokenBox + form +
      '<div class="table-wrap">' + table(["table.host", "agents.created", ""], rows, "agents.none", 3) + "</div>" +
      '<p id="agent-msg" class="card-error" hidden></p></section>';
  }

  function bindAgentSection(token) {
    const form = $("agent-form");
    const msg = $("agent-msg");
    if (form) form.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const r = await callApi("POST", "/api/v1/registered-agents", { name: form.elements.name.value });
        state.newAgentToken = { name: r.name, token: r.token };
        route(true);
      } catch (err) {
        msg.hidden = false; msg.textContent = errorText(err);
      }
    });
    const saved = $("agent-token-saved");
    if (saved) saved.addEventListener("click", () => { state.newAgentToken = null; route(true); });
    document.querySelectorAll("[data-del-agent]").forEach((btn) => btn.addEventListener("click", async () => {
      const name = btn.dataset.delAgent;
      if (!window.confirm(t("agents.confirmDelete", { name }))) return;
      try {
        await callApi("DELETE", "/api/v1/registered-agents/" + encodeURIComponent(name));
        route(true);
      } catch (err) {
        msg.hidden = false; msg.textContent = errorText(err);
      }
    }));
  }

  // ------------------------------------------------------------ metric templates (saved metric sets)

  function templateSection(templates) {
    const rows = templates.map((x) => '<tr><td>' + esc(x.name) + "</td><td>" + esc(x.description || "-") + "</td><td>" +
      esc(String(x.metrics.length)) + "</td><td>" + (isSignedIn() ? '<button type="button" class="danger" data-del-tpl="' + esc(x.name) + '">' + esc(t("form.delete")) + "</button>" : "") + "</td></tr>");
    const form = isSignedIn()
      ? '<form id="tpl-form" class="form-grid"><label><span>' + esc(t("tpl.name")) + '</span><input name="name" required pattern="[A-Za-z0-9][A-Za-z0-9._-]{0,62}"></label>' +
        '<label><span>' + esc(t("tpl.description")) + '</span><input name="description" maxlength="200"></label>' +
        '<label class="wide"><span>' + esc(t("tpl.metrics")) + '</span><textarea name="metrics" rows="6" required spellcheck="false" placeholder=\'[{"name":"sys_uptime_seconds","oid":"1.3.6.1.2.1.1.3.0","scale":0.01}]\'></textarea></label>' +
        '<div class="form-actions"><button type="submit" class="primary">' + esc(t("tpl.create")) + "</button></div></form>"
      : '<p class="muted">' + esc(t("agents.signInFirst")) + "</p>";
    return '<section class="card card-wide"><h3>' + esc(t("tpl.title")) + '</h3><p class="muted">' + esc(t("tpl.intro")) + "</p>" + form +
      '<div class="table-wrap">' + table(["tpl.name", "tpl.description", "tpl.count", ""], rows, "tpl.none", 4) + "</div>" +
      '<p id="tpl-msg" class="card-error" hidden></p></section>';
  }

  function bindTemplateSection() {
    const msg = $("tpl-msg");
    const form = $("tpl-form");
    if (form) form.addEventListener("submit", async (e) => {
      e.preventDefault();
      let metrics;
      try { metrics = JSON.parse(form.elements.metrics.value); } catch (_) {
        msg.hidden = false; msg.textContent = t("tpl.badJson"); return;
      }
      try {
        await callApi("POST", "/api/v1/templates", { name: form.elements.name.value, description: form.elements.description.value, metrics });
        route(true);
      } catch (err) {
        msg.hidden = false; msg.textContent = errorText(err);
      }
    });
    document.querySelectorAll("[data-del-tpl]").forEach((btn) => btn.addEventListener("click", async () => {
      if (!window.confirm(t("tpl.confirmDelete", { name: btn.dataset.delTpl }))) return;
      try {
        await callApi("DELETE", "/api/v1/templates/" + encodeURIComponent(btn.dataset.delTpl));
        route(true);
      } catch (err) {
        msg.hidden = false; msg.textContent = errorText(err);
      }
    }));
  }

  async function renderDevices(name, creating) {
    let list;
    try {
      list = await callApi("GET", "/api/v1/devices");
    } catch (err) {
      return setView('<div class="page-title"><h2>' + esc(t("devices.title")) + '</h2></div><p class="card-error">' + esc(err.message) + "</p>");
    }
    const current = name ? list.find((d) => d.name === name) || null : null;
    let agents = [];
    try { agents = await callApi("GET", "/api/v1/registered-agents"); } catch (_) { agents = []; }
    let templates = [];
    try { templates = await callApi("GET", "/api/v1/templates"); } catch (_) { templates = []; }
    state.templateNames = templates.map((x) => x.name);
    const token = state.newAgentToken ? state.newAgentToken.token : "";
    const rows = list.map((d) => '<tr><td><a href="#/devices/' + encodeURIComponent(d.name) + '">' + esc(d.name) + "</a></td><td>" +
      esc(d.host) + "</td><td>" + esc(d.profile || "-") + "</td><td>" + badge(d.enabled, "state.enabled", "state.disabled") + "</td></tr>");
    const formHtml = creating || current
      ? '<section class="card"><h3>' + esc(t(current ? "devices.edit" : "devices.add")) + "</h3>" + deviceForm(current) + "</section>"
      : "";
    setView(
      '<div class="page-title"><h2>' + esc(t("devices.title")) + '</h2><a class="btn-primary" href="#/devices/new">' + esc(t("devices.add")) + "</a></div>" +
      '<p class="muted">' + esc(t("devices.intro")) + "</p>" + recoveryBox() + adminBar() +
      '<div id="flash" class="flash" hidden></div>' +
      '<div class="grid">' + formHtml + '<section class="card-wide"><div class="table-wrap">' +
      table(["table.target", "table.host", "table.profile", "table.state"], rows, "devices.none", 4) + "</div></section>" +
      agentSection(agents, token) + templateSection(templates) + "</div>"
    );
    bindDevicePage(current);
    bindAgentSection(token);
    bindTemplateSection();
  }

  function bindDevicePage(current) {
    bindRecoveryBox();
    const forgot = $("btn-forgot");
    if (forgot) forgot.addEventListener("click", () => { state.recoverOpen = true; route(true); });
    const back = $("btn-recover-back");
    if (back) back.addEventListener("click", () => { state.recoverOpen = false; route(true); });
    const recover = $("recover-form");
    if (recover) recover.addEventListener("submit", async (e) => {
      e.preventDefault();
      const msg = $("recover-msg");
      try {
        const r = await callApi("POST", "/api/v1/recover", {
          code: recover.elements.code.value, password: recover.elements.password.value, confirm: recover.elements.confirm.value,
        });
        state.signedIn = true;
        state.recoverOpen = false;
        state.recoveryCode = r.recovery_code;
        route(true);
      } catch (err) {
        msg.hidden = false;
        msg.textContent = err.status === 429 ? t("login.blocked") : err.status === 401 ? t("recover.wrong") : err.message;
      }
    });
    const loginForm = $("login-form");
    if (loginForm) loginForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const msg = $("login-msg");
      try {
        await callApi("POST", "/api/v1/login", { password: loginForm.elements.password.value });
        state.signedIn = true;
        route(true);
      } catch (err) {
        msg.hidden = false;
        msg.textContent = err.status === 429 ? t("login.blocked") : t("login.wrong");
        loginForm.elements.password.value = "";
      }
    });
    const logout = $("btn-logout");
    if (logout) logout.addEventListener("click", async () => {
      await callApi("POST", "/api/v1/logout").catch(() => null);
      state.signedIn = false;
      route(true);
    });

    const form = $("device-form");
    if (form) form.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!isSignedIn()) return flash("bad", t("admin.needToken"));
      const body = {
        name: fieldValue(form, "name"), host: fieldValue(form, "host"),
        port: Number(fieldValue(form, "port")), profile: fieldValue(form, "profile"),
        timeout: Number(fieldValue(form, "timeout")), retries: Number(fieldValue(form, "retries")),
        enabled: fieldValue(form, "enabled"),
      };
      const community = fieldValue(form, "community");
      if (community) body.community = community;
      try {
        if (current) await callApi("PUT", "/api/v1/devices/" + encodeURIComponent(current.name), body);
        else await callApi("POST", "/api/v1/devices", body);
        flash("ok", t("msg.saved"));
        location.hash = "#/devices/" + encodeURIComponent(body.name);
      } catch (err) {
        flash("bad", errorText(err));
      }
    });

    const btnTest = $("btn-test");
    if (btnTest && current) btnTest.addEventListener("click", async () => {
      if (!isSignedIn()) return flash("bad", t("admin.needToken"));
      btnTest.disabled = true;
      try {
        const r = await callApi("POST", "/api/v1/devices/" + encodeURIComponent(current.name) + "/test");
        flash(r.up ? "ok" : "bad", r.up ? t("msg.testOk", { n: r.samples }) : t("msg.testFail", { error: r.error }));
      } catch (err) {
        flash("bad", errorText(err));
      } finally {
        btnTest.disabled = false;
      }
    });

    const btnDelete = $("btn-delete");
    if (btnDelete && current) btnDelete.addEventListener("click", async () => {
      if (!isSignedIn()) return flash("bad", t("admin.needToken"));
      if (!window.confirm(t("confirm.delete", { name: current.name }))) return;
      try {
        await callApi("DELETE", "/api/v1/devices/" + encodeURIComponent(current.name));
        flash("ok", t("msg.deleted"));
        location.hash = "#/devices";
      } catch (err) {
        flash("bad", errorText(err));
      }
    });
  }

  // ------------------------------------------------------------ first-run setup wizard

  // Random password from the browser's secure random source, without modulo bias.
  function genPassword(length) {
    const chars = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789!@#$%^&*-_=+";
    const n = chars.length;
    const limit = Math.floor(0x100000000 / n) * n;
    const out = [];
    const buf = new Uint32Array(1);
    while (out.length < length) {
      crypto.getRandomValues(buf);
      if (buf[0] < limit) out.push(chars[buf[0] % n]);
    }
    return out.join("");
  }

  function renderWizard(step) {
    const st = state.status || {};
    const dbCheck = (st.checks || []).find((c) => c.id === "database");
    const dbOk = dbCheck && dbCheck.ok === true;
    const steps = ["wizard.step.welcome", "wizard.step.password", "wizard.step.done"];
    const current = step !== undefined ? step : 0;
    const bar = steps.map((k, i) => '<li class="' + (i < current ? "done" : i === current ? "current" : "") + '">' +
      '<span class="step-num">' + (i < current ? "&#10003;" : i + 1) + "</span><span>" + esc(t(k)) + "</span></li>").join("");
    let body;
    if (!dbOk) {
      body = '<h3>' + esc(t("wizard.dbMissing.title")) + '</h3><p class="muted">' + esc(t("wizard.dbMissing.text")) + "</p>" +
        '<pre class="code">[server]\ndatabase = "/var/lib/snmpeye/snmpeye.db"</pre>' +
        '<button type="button" class="primary" id="wiz-retry">' + esc(t("wizard.retry")) + "</button>";
    } else if (current === 0) {
      body = '<h3>' + esc(t("wizard.welcome.title")) + '</h3><p class="muted">' + esc(t("wizard.welcome.text")) + "</p>" +
        '<button type="button" class="primary" id="wiz-next">' + esc(t("wizard.start")) + "</button>";
    } else if (current === 1) {
      body = '<h3>' + esc(t("wizard.password.title")) + '</h3><p class="muted">' + esc(t("wizard.password.text")) + "</p>" +
        '<form id="wiz-form" class="form-grid" autocomplete="new-password">' +
        '<label><span>' + esc(t("wizard.password.label")) + '</span><input name="password" type="password" minlength="12" required autocomplete="new-password"></label>' +
        '<label><span>' + esc(t("wizard.password.confirm")) + '</span><input name="confirm" type="password" minlength="12" required autocomplete="new-password"></label>' +
        '<p class="wiz-hint">' + esc(t("wizard.password.rule")) + "</p>" +
        '<div class="wiz-gen"><button type="button" class="ghost" id="wiz-gen">' + esc(t("wizard.gen.button")) + "</button>" +
        '<label class="check"><input type="checkbox" id="wiz-show"> ' + esc(t("wizard.show")) + "</label></div>" +
        '<div id="wiz-generated" class="wiz-generated" hidden><code id="wiz-generated-value"></code>' +
        '<button type="button" class="ghost" id="wiz-copy">' + esc(t("wizard.gen.copy")) + "</button>" +
        '<p class="wiz-note">' + esc(t("wizard.gen.note")) + "</p></div>" +
        '<div class="form-actions"><button type="submit" class="primary">' + esc(t("wizard.password.create")) + '</button>' +
        '<span id="wiz-msg" class="card-error" hidden></span></div></form>';
    } else {
      body = (state.recoveryCode ? recoveryBox().replace('id="recovery-saved"', 'id="recovery-saved" data-wizard="1"') : "") +
        '<h3>' + esc(t("wizard.done.title")) + '</h3><p class="muted">' + esc(t("wizard.done.text")) + "</p>" +
        '<div class="form-actions"><a class="btn-primary" href="#/devices/new">' + esc(t("wizard.done.addDevice")) + '</a>' +
        '<a class="ghost-link" href="#/">' + esc(t("wizard.done.overview")) + "</a></div>";
    }
    setView(
      '<div class="wiz-shell">' +
      '<div class="wiz-brand"><svg viewBox="0 0 32 32" aria-hidden="true"><rect width="32" height="32" rx="8" fill="currentColor" opacity=".12"/>' +
      '<circle cx="16" cy="16" r="6.5" fill="none" stroke="currentColor" stroke-width="2.6"/><circle cx="16" cy="16" r="2" fill="currentColor"/></svg>' +
      "<div><strong>" + esc(t("app.title")) + "</strong><span>" + esc(t("wizard.subtitle")) + "</span></div></div>" +
      '<section class="card wizard"><p class="wiz-progress">' + esc(t("wizard.progress", { n: Math.min(current + 1, 3), total: 3 })) +
      '</p><ol class="steps" aria-label="' + esc(t("wizard.subtitle")) + '">' + bar + "</ol>" + body + "</section></div>");

    bindRecoveryBox();
    const next = $("wiz-next");
    if (next) next.addEventListener("click", () => renderWizard(1));
    const retry = $("wiz-retry");
    if (retry) retry.addEventListener("click", () => refresh());
    const genBtn = $("wiz-gen");
    if (genBtn) genBtn.addEventListener("click", () => {
      const pw = genPassword(20);
      const f = $("wiz-form");
      f.elements.password.value = pw;
      f.elements.confirm.value = pw;
      $("wiz-generated-value").textContent = pw;
      $("wiz-generated").hidden = false;
      $("wiz-show").checked = true;
      $("wiz-show").dispatchEvent(new Event("change"));
    });
    const showBox = $("wiz-show");
    if (showBox) showBox.addEventListener("change", () => {
      const type = showBox.checked ? "text" : "password";
      const f = $("wiz-form");
      f.elements.password.type = type;
      f.elements.confirm.type = type;
    });
    const copyBtn = $("wiz-copy");
    if (copyBtn) copyBtn.addEventListener("click", async () => {
      const text = $("wiz-generated-value").textContent;
      try {
        await navigator.clipboard.writeText(text);
        copyBtn.textContent = t("wizard.gen.copied");
      } catch (_) {
        const range = document.createRange();
        range.selectNodeContents($("wiz-generated-value"));
        const sel = window.getSelection();
        sel.removeAllRanges();
        sel.addRange(range);
      }
    });
    const form = $("wiz-form");
    if (form) form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const password = form.elements.password.value;
      const confirm = form.elements.confirm.value;
      const msg = $("wiz-msg");
      if (password.length < 12) { msg.hidden = false; msg.textContent = t("wizard.password.short"); return; }
      if (password !== confirm) { msg.hidden = false; msg.textContent = t("wizard.password.mismatch"); return; }
      try {
        const r = await callApi("POST", "/api/v1/setup", { password, confirm });
        state.signedIn = true;
        state.setup = { needs_setup: false, signed_in: true };
        state.recoveryCode = r.recovery_code;
        renderWizard(2);
      } catch (err) {
        msg.hidden = false;
        msg.textContent = err.message;
      }
    });
  }

  // ------------------------------------------------------------ routing and refresh

  function currentRoute() {
    const h = (location.hash || "#/").replace(/^#/, "");
    if (h.startsWith("/device/")) return { kind: "device", name: decodeURIComponent(h.slice(8)) };
    if (h.startsWith("/host/")) return { kind: "host", name: decodeURIComponent(h.slice(6)) };
    if (h === "/devices") return { kind: "devices" };
    if (h === "/devices/new") return { kind: "devices", creating: true };
    if (h.startsWith("/devices/")) return { kind: "devices", name: decodeURIComponent(h.slice(9)) };
    return { kind: "overview" };
  }

  async function route(force) {
    if (state.setup && state.setup.needs_setup) return renderWizard();
    const r = currentRoute();
    const key = r.kind + ":" + (r.name || "") + ":" + state.range;
    if (!force && key === lastRoute && r.kind === "overview") return renderOverview();
    lastRoute = key;
    if (r.kind === "device") await renderDevice(r.name);
    else if (r.kind === "host") await renderHost(r.name);
    else if (r.kind === "devices") await renderDevices(r.name, !!r.creating);
    else renderOverview();
  }

  async function refresh() {
    // The setup state comes first: the wizard needs nothing else, so it must show even if other data fails.
    try {
      state.setup = await getJson("/api/v1/setup");
      state.signedIn = !!state.setup.signed_in;
      if (state.setup.needs_setup) {
        state.status = await getJson("/api/v1/status").catch(() => state.status);
        return route(true);
      }
    } catch (_) {
      /* older servers without /api/v1/setup: carry on with the normal page */
    }
    try {
      const [targets, agents, alerts, status, setup] = await Promise.all([
        getJson("/api/v1/targets"),
        getJson("/api/v1/agents"),
        getJson("/api/v1/alerts").catch(() => ({ active: [], history: [] })),
        getJson("/api/v1/status").catch(() => null),
        getJson("/api/v1/setup").catch(() => ({ needs_setup: false, signed_in: false })),
      ]);
      state.setup = setup;
      state.signedIn = !!setup.signed_in;
      state.targets = targets;
      state.agents = agents;
      state.alerts = alerts;
      state.status = status;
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
