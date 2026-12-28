<script setup>
// Plain SVG chart. series: [{ name, color?, points: [[ts, value], ...] }]
import { computed } from "vue";
import { clock, withUnit } from "../lib/format.js";

const props = defineProps({
  series: { type: Array, required: true },
  unit: { type: String, default: "" },
  area: { type: Boolean, default: false },
  max: { type: Number, default: 0 }, // fixed axis from 0 to this value; 0: fit the data
  height: { type: Number, default: 200 },
  noData: { type: String, default: "No data" },
});

const COLORS = ["#3b6fe0", "#e0643a", "#15803d", "#8e44ad", "#b45309", "#0e9aa7", "#b83280", "#64748b"];
const W = 520;
const colorAt = (i) => COLORS[i] || `hsl(${Math.round(i * 137.5) % 360} 60% 45%)`; // many interfaces: no colour twice
const PAD = { l: 88, r: 14, t: 14, b: 26 };

const geometry = computed(() => {
  const all = props.series.flatMap((s) => s.points);
  if (!all.length) return null;
  const xs = all.map((p) => p[0]);
  const ys = all.map((p) => p[1]);
  const x0 = Math.min(...xs), x1 = Math.max(...xs);
  let y0 = Math.min(...ys), y1 = Math.max(...ys);
  if (y0 === y1) {
    // a single value (or a flat line): give it room above and below
    const pad = Math.max(Math.abs(y0) * 0.15, 1);
    y0 -= pad;
    y1 += pad;
  }
  // measurements never go below zero, so the axis should not either
  // (and a filled area is only honest when it starts at zero)
  if ((y0 < 0 || props.area) && Math.min(...ys) >= 0) y0 = 0;
  if (props.max) {
    y0 = 0;
    y1 = Math.max(props.max, ...ys);
  }
  const sx = (x) => PAD.l + ((x - x0) / Math.max(1, x1 - x0)) * (W - PAD.l - PAD.r);
  const sy = (y) => props.height - PAD.b - ((y - y0) / (y1 - y0)) * (props.height - PAD.t - PAD.b);
  const lines = props.series.map((s, i) => {
    const color = s.color || colorAt(i);
    const pts = s.points.map((p) => ({ x: sx(p[0]), y: sy(p[1]), v: p[1], ts: p[0] }));
    const d = pts.map((p, j) => (j ? "L" : "M") + p.x.toFixed(1) + " " + p.y.toFixed(1)).join(" ");
    const last = pts[pts.length - 1];
    if (!last) return null; // this series has no value in the range
    const floor = (props.height - PAD.b).toFixed(1);
    const fill = props.area ? `${d} L${last.x.toFixed(1)} ${floor} L${pts[0].x.toFixed(1)} ${floor} Z` : "";
    return { name: s.name, color, d, fill, dots: pts.length <= 60 ? pts : [], last };
  }).filter(Boolean);
  return {
    lines,
    ticks: [y0, (y0 + y1) / 2, y1].map((v) => ({ v, y: sy(v) })),
    times: [x0, (x0 + x1) / 2, x1].map((v) => ({ v, x: sx(v) })),
  };
});
</script>

<template>
  <div>
    <p v-if="!geometry" class="py-10 text-center text-sm text-slate-500 dark:text-slate-400">{{ noData }}</p>
    <template v-else>
      <svg :viewBox="`0 0 ${W} ${height}`" class="block h-auto w-full" role="img">
        <line v-for="(t, i) in geometry.ticks" :key="'g' + i" :x1="PAD.l" :x2="W - PAD.r" :y1="t.y" :y2="t.y" class="stroke-slate-200 dark:stroke-slate-800" stroke-dasharray="3 4" />
        <text v-for="(t, i) in geometry.ticks" :key="'y' + i" :x="PAD.l - 6" :y="t.y + 4" text-anchor="end" class="fill-slate-500 text-[13px] dark:fill-slate-400">{{ withUnit(t.v, unit) }}</text>
        <text v-for="(t, i) in geometry.times" :key="'x' + i" :x="t.x" :y="height - 6" :text-anchor="i === 2 ? 'end' : 'middle'" class="fill-slate-500 text-[13px] dark:fill-slate-400">{{ clock(t.v) }}</text>
        <g v-for="l in geometry.lines" :key="l.name + l.color">
          <path v-if="l.fill" :d="l.fill" :fill="l.color" opacity="0.15" />
          <path :d="l.d" fill="none" :stroke="l.color" stroke-width="1.8" stroke-linejoin="round" />
          <circle v-for="(p, j) in l.dots" :key="j" :cx="p.x" :cy="p.y" r="2.8" :fill="l.color" />
          <text v-if="geometry.lines.length <= 3" :x="Math.min(l.last.x + 6, W - PAD.r)" :y="Math.max(l.last.y - 9, 14)" :fill="l.color" text-anchor="end" class="text-[13px] font-semibold">{{ withUnit(l.last.v, unit) }}</text>
        </g>
      </svg>
      <ul v-if="geometry.lines.length > 1" class="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-500 dark:text-slate-400">
        <li v-for="l in geometry.lines" :key="'lg' + l.name" class="inline-flex items-center gap-1.5">
          <span class="h-2.5 w-2.5 rounded-sm" :style="{ background: l.color }"></span>{{ l.name }}
        </li>
      </ul>
    </template>
  </div>
</template>
