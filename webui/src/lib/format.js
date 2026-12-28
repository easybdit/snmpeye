import { lang, t } from "./i18n.js";

const zone = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";

export function ago(epochSeconds) {
  if (!epochSeconds) return t("time.never");
  const s = Math.max(0, Math.round(Date.now() / 1000 - epochSeconds));
  if (s < 60) return t("time.secondsAgo", { n: s });
  if (s < 3600) return t("time.minutesAgo", { n: Math.round(s / 60) });
  return t("time.hoursAgo", { n: Math.round(s / 3600) });
}

export function localTime(epochSeconds) {
  if (!epochSeconds) return "-";
  return new Intl.DateTimeFormat(lang.value, { dateStyle: "medium", timeStyle: "medium", timeZone: zone })
    .format(new Date(epochSeconds * 1000));
}

export function clock(epochSeconds) {
  return new Intl.DateTimeFormat(lang.value, { hour: "2-digit", minute: "2-digit", timeZone: zone })
    .format(new Date(epochSeconds * 1000));
}

export function human(bytes) {
  if (bytes == null) return "-";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let v = bytes, i = 0;
  while (v >= 1024 && i < units.length - 1) { v /= 1024; i++; }
  return new Intl.NumberFormat(lang.value, { maximumFractionDigits: v >= 10 || i === 0 ? 0 : 1 }).format(v) + " " + units[i];
}

export function percent(part, whole) {
  if (part == null || !whole) return "-";
  return new Intl.NumberFormat(lang.value, { style: "percent", maximumFractionDigits: 0 }).format(part / whole);
}

export function fmt(v) {
  if (v == null || !isFinite(v)) return "-";
  const a = Math.abs(v);
  if (a >= 1e9) return (v / 1e9).toFixed(2) + " G";
  if (a >= 1e6) return (v / 1e6).toFixed(2) + " M";
  if (a >= 1e3) return (v / 1e3).toFixed(1) + " k";
  return a >= 10 ? v.toFixed(0) : v.toFixed(2);
}

// A value with its unit: "1.22 Mbit/s", "28 °C".
export function withUnit(v, unit) {
  if (!unit) return fmt(v);
  return /^b/.test(unit) && Math.abs(v) >= 1e3 ? fmt(v) + unit : `${fmt(v)} ${unit}`;
}

export function duration(seconds) {
  if (seconds == null) return "-";
  const m = Math.floor(seconds / 60), h = Math.floor(m / 60), d = Math.floor(h / 24);
  if (d) return t("dur.dh", { d, h: h % 24 });
  return h ? t("dur.hm", { h, m: m % 60 }) : t("dur.m", { m });
}

// Counter points -> per-second rate; drops samples where the counter went backwards.
export function rate(points) {
  const out = [];
  for (let i = 1; i < points.length; i++) {
    const dt = points[i][0] - points[i - 1][0];
    const dv = points[i][1] - points[i - 1][1];
    if (dt > 0 && dv >= 0) out.push([points[i][0], dv / dt]);
  }
  return out;
}
