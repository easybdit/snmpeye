// SNMPeye UI: reads the server's JSON API and draws two tables.
// Independent of the server code: it only uses GET /api/v1/targets and /api/v1/agents.
(function () {
  "use strict";

  const cfg = Object.assign({ apiBase: "", refreshSeconds: 30 }, window.SNMPEYE_UI || {});
  const $ = (id) => document.getElementById(id);

  function esc(text) {
    return String(text).replace(/[&<>"']/g, (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  function ago(epochSeconds) {
    if (!epochSeconds) return "never";
    const s = Math.max(0, Math.round(Date.now() / 1000 - epochSeconds));
    if (s < 60) return s + "s ago";
    if (s < 3600) return Math.round(s / 60) + "m ago";
    return Math.round(s / 3600) + "h ago";
  }

  function human(bytes) {
    if (bytes == null) return "-";
    const units = ["B", "KB", "MB", "GB", "TB"];
    let v = bytes, i = 0;
    while (v >= 1024 && i < units.length - 1) { v /= 1024; i++; }
    return v.toFixed(v >= 10 || i === 0 ? 0 : 1) + " " + units[i];
  }

  function badge(ok, okText, badText) {
    return ok
      ? '<span class="badge ok">' + esc(okText) + "</span>"
      : '<span class="badge bad">' + esc(badText) + "</span>";
  }

  async function getJson(path) {
    const res = await fetch(cfg.apiBase + path, { headers: { Accept: "application/json" } });
    if (!res.ok) throw new Error(path + " returned " + res.status);
    return res.json();
  }

  function renderTargets(targets) {
    const body = $("targets").querySelector("tbody");
    if (!targets.length) {
      body.innerHTML = '<tr><td colspan="4" class="muted">No targets configured</td></tr>';
      return;
    }
    body.innerHTML = targets.map((t) => {
      const details = t.up
        ? t.samples.length + " samples"
        : esc(t.error || "no answer");
      return "<tr>" +
        "<td>" + esc(t.name) + "</td>" +
        "<td>" + badge(t.up, "up", "down") + "</td>" +
        "<td>" + esc(ago(t.checked_at)) + "</td>" +
        "<td>" + details + "</td>" +
        "</tr>";
    }).join("");
  }

  function renderAgents(agents) {
    const body = $("agents").querySelector("tbody");
    if (!agents.length) {
      body.innerHTML = '<tr><td colspan="6" class="muted">No agents have reported yet</td></tr>';
      return;
    }
    body.innerHTML = agents.map((a) => {
      const m = a.metrics || {};
      const memFree = m.memory_available_bytes != null && m.memory_total_bytes
        ? Math.round((100 * m.memory_available_bytes) / m.memory_total_bytes) + "%"
        : "-";
      const diskUsed = m.disk_used_bytes != null && m.disk_total_bytes
        ? Math.round((100 * m.disk_used_bytes) / m.disk_total_bytes) + "%"
        : "-";
      return "<tr>" +
        "<td>" + esc(a.host) + "</td>" +
        "<td>" + badge(!a.stale, "online", "stale") + "</td>" +
        "<td>" + esc(ago(a.last_seen)) + "</td>" +
        "<td>" + (m.load1 != null ? m.load1.toFixed(2) : "-") + "</td>" +
        "<td>" + memFree + " (" + human(m.memory_available_bytes) + ")</td>" +
        "<td>" + diskUsed + "</td>" +
        "</tr>";
    }).join("");
  }

  async function refresh() {
    try {
      const [targets, agents] = await Promise.all([
        getJson("/api/v1/targets"),
        getJson("/api/v1/agents"),
      ]);
      renderTargets(targets);
      renderAgents(agents);
      $("status").textContent = "updated " + new Date().toLocaleTimeString();
      $("status").className = "ok-text";
    } catch (err) {
      $("status").textContent = "API unreachable: " + err.message;
      $("status").className = "bad-text";
    }
  }

  $("api-base").textContent = cfg.apiBase || "(same origin)";
  $("refresh-sec").textContent = String(cfg.refreshSeconds);
  refresh();
  setInterval(refresh, cfg.refreshSeconds * 1000);
})();
