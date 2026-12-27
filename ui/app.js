// SNMPeye UI: reads the server's JSON API and draws three tables.
// Independent of the server code. It uses only GET /api/v1/targets,
// /api/v1/agents and /api/v1/alerts. Times come from the API in UTC epoch
// seconds and are shown in the visitor's own time zone.
(function () {
  "use strict";

  const cfg = Object.assign({ apiBase: "", refreshSeconds: 30 }, window.SNMPEYE_UI || {});
  const i18n = window.SNMPEYE_I18N;
  const $ = (id) => document.getElementById(id);
  const t = (key, params) => i18n.t(key, params);
  const zone = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  let lastData = null;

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
    return new Intl.DateTimeFormat(i18n.current, {
      dateStyle: "medium", timeStyle: "medium", timeZone: zone,
    }).format(new Date(epochSeconds * 1000));
  }

  function human(bytes) {
    if (bytes == null) return "-";
    const units = ["B", "KB", "MB", "GB", "TB"];
    let v = bytes, i = 0;
    while (v >= 1024 && i < units.length - 1) { v /= 1024; i++; }
    return new Intl.NumberFormat(i18n.current, { maximumFractionDigits: v >= 10 || i === 0 ? 0 : 1 })
      .format(v) + " " + units[i];
  }

  function percent(part, whole) {
    if (part == null || !whole) return "-";
    return new Intl.NumberFormat(i18n.current, { style: "percent", maximumFractionDigits: 0 })
      .format(part / whole);
  }

  function badge(ok, okKey, badKey) {
    return ok
      ? '<span class="badge ok">' + esc(t(okKey)) + "</span>"
      : '<span class="badge bad">' + esc(t(badKey)) + "</span>";
  }

  async function getJson(path) {
    const res = await fetch(cfg.apiBase + path, { headers: { Accept: "application/json" } });
    if (!res.ok) throw new Error(path + " returned " + res.status);
    return res.json();
  }

  function fillBody(tableId, rows, colspan, emptyKey) {
    const body = $(tableId).querySelector("tbody");
    body.innerHTML = rows.length
      ? rows.join("")
      : '<tr><td colspan="' + colspan + '" class="muted">' + esc(t(emptyKey)) + "</td></tr>";
  }

  function renderTargets(targets) {
    fillBody("targets", targets.map((x) => {
      const details = x.up ? t("detail.samples", { count: x.samples.length }) : (x.error || t("detail.noAnswer"));
      return "<tr><td>" + esc(x.name) + "</td><td>" + badge(x.up, "state.up", "state.down") +
        "</td><td title=\"" + esc(localTime(x.checked_at)) + "\">" + esc(ago(x.checked_at)) +
        "</td><td>" + esc(details) + "</td></tr>";
    }), 4, "empty.targets");
  }

  function renderAgents(agents) {
    fillBody("agents", agents.map((a) => {
      const m = a.metrics || {};
      return "<tr><td>" + esc(a.host) + "</td><td>" + badge(!a.stale, "state.online", "state.stale") +
        "</td><td title=\"" + esc(localTime(a.last_seen)) + "\">" + esc(ago(a.last_seen)) +
        "</td><td>" + (m.load1 != null ? esc(new Intl.NumberFormat(i18n.current, { maximumFractionDigits: 2 }).format(m.load1)) : "-") +
        "</td><td>" + percent(m.memory_available_bytes, m.memory_total_bytes) + " (" + human(m.memory_available_bytes) + ")" +
        "</td><td>" + percent(m.disk_used_bytes, m.disk_total_bytes) + "</td></tr>";
    }), 6, "empty.agents");
  }

  function renderAlerts(data) {
    const rows = [];
    for (const a of data.active || []) {
      rows.push("<tr><td>-</td><td>" + esc(a.rule) + "</td><td>" + badge(false, "state.firing", "state.firing") +
        "</td><td>" + esc(Object.entries(a.labels).map(([k, v]) => k + "=" + v).join(", ")) + "</td></tr>");
    }
    for (const e of (data.history || []).slice(0, 50)) {
      rows.push("<tr><td>" + esc(localTime(e.timestamp)) + "</td><td>" + esc(e.rule) + "</td><td>" +
        (e.state === "firing" ? badge(false, "state.firing", "state.firing") : badge(true, "state.resolved", "state.resolved")) +
        "</td><td>" + esc(e.title) + "</td></tr>");
    }
    fillBody("alerts", rows, 4, "empty.alerts");
  }

  async function refresh() {
    try {
      const [targets, agents, alerts] = await Promise.all([
        getJson("/api/v1/targets"),
        getJson("/api/v1/agents"),
        getJson("/api/v1/alerts").catch(() => ({ active: [], history: [] })),
      ]);
      lastData = { targets, agents, alerts };
      renderAll();
      $("status").textContent = t("status.updated", { time: new Date().toLocaleTimeString(i18n.current, { timeZone: zone }) });
      $("status").className = "ok-text";
    } catch (err) {
      $("status").textContent = t("status.unreachable", { error: err.message });
      $("status").className = "bad-text";
    }
  }

  function renderAll() {
    if (!lastData) return;
    renderTargets(lastData.targets);
    renderAgents(lastData.agents);
    renderAlerts(lastData.alerts);
  }

  function renderFooter() {
    $("api-base").textContent = cfg.apiBase || t("footer.sameOrigin");
    $("refresh-text").textContent = t("footer.refresh", { seconds: cfg.refreshSeconds });
    $("tz-text").textContent = t("footer.timezone", { zone });
    $("lang-select").value = i18n.current;
  }

  $("lang-select").addEventListener("change", async (e) => {
    await i18n.setLanguage(e.target.value);
  });
  window.addEventListener("snmpeye:lang", () => {
    renderFooter();
    renderAll();
  });

  (async () => {
    await i18n.ready;
    renderFooter();
    refresh();
    setInterval(refresh, cfg.refreshSeconds * 1000);
  })();
})();
