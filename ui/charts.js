// Small SVG line chart with no dependencies. Used by the device and host pages.
(function () {
  "use strict";
  const NS = "http://www.w3.org/2000/svg";
  const PALETTE = ["#2f6fdb", "#e0643a", "#1b8a4b", "#8e44ad", "#c29100", "#0e9aa7", "#b83280", "#5b6770"];

  function el(name, attrs, parent) {
    const node = document.createElementNS(NS, name);
    for (const [k, v] of Object.entries(attrs || {})) node.setAttribute(k, String(v));
    if (parent) parent.appendChild(node);
    return node;
  }

  function fmt(v) {
    if (v == null || !isFinite(v)) return "-";
    const a = Math.abs(v);
    if (a >= 1e9) return (v / 1e9).toFixed(2) + " G";
    if (a >= 1e6) return (v / 1e6).toFixed(2) + " M";
    if (a >= 1e3) return (v / 1e3).toFixed(1) + " k";
    return a >= 10 ? v.toFixed(0) : v.toFixed(2);
  }

  // series: [{name, points: [[ts, value], ...]}]. Options: width, height, unit, noData.
  function draw(container, series, opts) {
    const o = Object.assign({ width: 720, height: 220, unit: "", noData: "No data" }, opts || {});
    container.innerHTML = "";
    const all = series.flatMap((s) => s.points);
    if (!all.length) {
      const p = document.createElement("p");
      p.className = "muted";
      p.textContent = o.noData;
      container.appendChild(p);
      return;
    }
    const pad = { l: 56, r: 12, t: 10, b: 24 };
    const W = o.width, H = o.height;
    const xs = all.map((p) => p[0]), ys = all.map((p) => p[1]);
    const x0 = Math.min(...xs), x1 = Math.max(...xs);
    let y0 = Math.min(...ys), y1 = Math.max(...ys);
    if (y0 === y1) { y0 -= 1; y1 += 1; }
    const sx = (x) => pad.l + ((x - x0) / Math.max(1, x1 - x0)) * (W - pad.l - pad.r);
    const sy = (y) => H - pad.b - ((y - y0) / (y1 - y0)) * (H - pad.t - pad.b);

    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart", role: "img" });
    el("line", { x1: pad.l, y1: pad.t, x2: pad.l, y2: H - pad.b, class: "axis" }, svg);
    el("line", { x1: pad.l, y1: H - pad.b, x2: W - pad.r, y2: H - pad.b, class: "axis" }, svg);
    for (const v of [y0, (y0 + y1) / 2, y1]) {
      const t = el("text", { x: pad.l - 6, y: sy(v) + 4, "text-anchor": "end", class: "tick" }, svg);
      t.textContent = fmt(v) + (o.unit ? " " + o.unit : "");
    }
    const span = x1 - x0;
    const timeFmt = (ts) => {
      const d = new Date(ts * 1000);
      return span > 86400 ? d.toLocaleDateString() : d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    };
    for (const x of [x0, (x0 + x1) / 2, x1]) {
      const t = el("text", { x: sx(x), y: H - 6, "text-anchor": "middle", class: "tick" }, svg);
      t.textContent = timeFmt(x);
    }
    series.forEach((s, i) => {
      if (!s.points.length) return;
      const color = PALETTE[i % PALETTE.length];
      const d = s.points.map((p, j) => (j ? "L" : "M") + sx(p[0]).toFixed(1) + " " + sy(p[1]).toFixed(1)).join(" ");
      el("path", { d, fill: "none", stroke: color, "stroke-width": 1.6 }, svg);
      // With few points (a new agent or a new device) show each value, so the data is visible at once.
      if (s.points.length <= 60) {
        s.points.forEach((p) => el("circle", { cx: sx(p[0]).toFixed(1), cy: sy(p[1]).toFixed(1), r: 2.6, fill: color }, svg));
      }
      const last = s.points[s.points.length - 1];
      const lab = el("text", { x: Math.min(sx(last[0]) + 6, W - pad.r - 4), y: Math.max(sy(last[1]) - 8, pad.t + 10),
        class: "last-value", fill: color, "text-anchor": "end" }, svg);
      lab.textContent = fmt(last[1]) + (o.unit ? " " + o.unit : "");
    });
    container.appendChild(svg);

    if (series.length > 1) {
      const legend = document.createElement("ul");
      legend.className = "legend";
      series.forEach((s, i) => {
        const li = document.createElement("li");
        const sw = document.createElement("span");
        sw.className = "swatch";
        sw.style.background = PALETTE[i % PALETTE.length];
        li.appendChild(sw);
        li.appendChild(document.createTextNode(s.name));
        legend.appendChild(li);
      });
      container.appendChild(legend);
    }
  }

  // Turn counter points into a per-second rate (drops samples where the counter went backwards).
  function rate(points) {
    const out = [];
    for (let i = 1; i < points.length; i++) {
      const dt = points[i][0] - points[i - 1][0];
      const dv = points[i][1] - points[i - 1][1];
      if (dt > 0 && dv >= 0) out.push([points[i][0], dv / dt]);
    }
    return out;
  }

  window.SNMPEYE_CHARTS = { draw, rate, fmt };
})();
