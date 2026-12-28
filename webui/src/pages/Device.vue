<script setup>
import { computed, ref, onMounted, watch } from "vue";
import { get } from "../lib/api.js";
import { store, ifName } from "../lib/store.js";
import { route } from "../lib/router.js";
import { t } from "../lib/i18n.js";
import { ago, duration, fmt, human, localTime, rate, withUnit } from "../lib/format.js";
import ChartCard from "../components/ChartCard.vue";
import StatusPill from "../components/StatusPill.vue";
import KpiCard from "../components/KpiCard.vue";

const RANGES = { "1h": 3600, "6h": 21600, "24h": 86400 };
const RANGE_KEYS = { "1h": "range.1h", "6h": "range.6h", "24h": "range.24h" };
const COUNTER = /octets|errors|packets|discards/;
const range = ref("1h");
// "main" is the summary. "all" shows every metric. The others are graph presets: a named set of metrics drawn together.
const presets = ref([]);
const preset = ref("main");
onMounted(async () => {
  try { presets.value = await get("/api/v1/presets"); } catch (_) { presets.value = []; }
});

// A device appears in the poll results only after its first poll; until then show its saved settings.
const saved = ref(null);
onMounted(async () => {
  try {
    const list = await get("/api/v1/devices");
    saved.value = list.find((d) => d.name === route.value.name) || null;
  } catch (_) { saved.value = null; }
});
const target = computed(() => store.targets.find((x) => x.name === route.value.name) || null);
// Availability over the selected range, from the same history as the graphs.
const avail = ref({ percent: null, samples: 0 });
async function loadAvailability() {
  if (!route.value.name) return;
  try {
    avail.value = await get(`/api/v1/availability?target=${encodeURIComponent(route.value.name)}&since=${RANGES[range.value]}`);
  } catch (_) { avail.value = { percent: null, samples: 0 }; }
}
watch([() => route.value.name, range, () => store.updatedAt], loadAvailability, { immediate: true });
const allMetrics = computed(() => (target.value ? [...new Set(target.value.samples.map((s) => s.metric))].filter((m) => m !== "up") : []));
const activePreset = computed(() => presets.value.find((p) => p.name === preset.value) || null);
// Only presets that have something to draw for this device.
const usable = computed(() => presets.value.filter((p) => p.metrics.some((m) => allMetrics.value.includes(m))));
const metricTitle = (m) => {
  const text = t(`metric.${m}`);
  return (text === `metric.${m}` ? m : text) + (useRate(m) ? ` (${t("chart.perSecond")})` : "");
};
const metrics = computed(() => {
  if (preset.value === "main") return [];
  if (!activePreset.value) return allMetrics.value;
  return activePreset.value.metrics.filter((m) => allMetrics.value.includes(m));
});
const useRate = (m) => (activePreset.value ? activePreset.value.rate : COUNTER.test(m));
const unitFor = (m) => (activePreset.value ? activePreset.value.unit : (COUNTER.test(m) ? "/s" : ""));
// Combined presets: one graph with every metric, or one graph per interface (or other label value).
const partsOf = (p) => metrics.value.map((m) => ({ metric: m, ...(p.styles[m] || {}) }));
const combined = computed(() => {
  const p = activePreset.value;
  if (!p || p.layout === "separate" || !target.value || !metrics.value.length) return [];
  const base = { target: target.value.name };
  if (p.layout === "combined") return [{ key: "all", title: p.title, filters: base }];
  const seen = new Map();
  for (const s of target.value.samples) {
    if (!metrics.value.includes(s.metric)) continue;
    const text = labelText(s.labels);
    if (!seen.has(text)) seen.set(text, { key: text, title: text === "-" ? p.title : `${p.title}: ${text}`, filters: { ...base, ...s.labels } });
  }
  return [...seen.values()];
});
const latest = computed(() => (target.value ? target.value.samples : []));
const labelText = (labels) => Object.entries(labels).map(([k, v]) => (k === "ifIndex" ? ifName(route.value.name, v) : `${k} ${v}`)).join(" ") || "-";

// ---- summary: numbers on top, then graphs, then the interfaces
const valueOf = (metric) => target.value?.samples.find((s) => s.metric === metric)?.value ?? null;
const listOf = (metric) => (target.value ? target.value.samples.filter((s) => s.metric === metric) : []);
const pct = (v) => (v == null ? "-" : `${v.toFixed(v >= 10 ? 0 : 1)}%`);
const load = (v, warn, bad) => (v == null ? "idle" : v >= bad ? "bad" : v >= warn ? "warn" : "ok");
const uptime = computed(() => valueOf("sys_uptime_seconds"));
const cpu = computed(() => valueOf("cpu_percent"));
const memory = computed(() => valueOf("memory_used_percent"));
const memoryDetail = computed(() => {
  const used = valueOf("memory_used_bytes"), total = valueOf("memory_total_bytes");
  return total ? t("device.memoryOf", { used: human(used), total: human(total) }) : "";
});
const hottest = computed(() => listOf("temperature_celsius").reduce((a, b) => (!a || b.value > a.value ? b : a), null));

// Speed now: from the last two polls of every interface.
const speeds = ref({ in: {}, out: {} });
async function loadSpeeds() {
  if (!allMetrics.value.includes("if_in_octets")) return;
  const read = async (metric) => {
    const data = await get("/api/v1/history?" + new URLSearchParams({ metric, target: route.value.name, since: "900" }));
    return Object.fromEntries((data.series || []).map((s) => {
      const last = rate(s.points.slice(-2)).pop();
      return [s.labels.ifIndex, last ? last[1] * 8 : null];
    }));
  };
  try {
    const [i, o] = await Promise.all([read("if_in_octets"), read("if_out_octets")]);
    speeds.value = { in: i, out: o };
  } catch (_) { speeds.value = { in: {}, out: {} }; }
}
watch([() => route.value.name, () => store.updatedAt, allMetrics], loadSpeeds, { immediate: true });

const STATES = { 1: ["state.up", true], 2: ["state.down", false], 6: ["if.notPresent", null], 7: ["state.down", false] };
const interfaces = computed(() => {
  const rows = new Map();
  for (const s of target.value ? target.value.samples : []) {
    const index = s.labels.ifIndex;
    if (index === undefined) continue;
    if (!rows.has(index)) rows.set(index, { index, name: ifName(route.value.name, index) });
    rows.get(index)[s.metric] = s.value;
  }
  return [...rows.values()].map((r) => {
    const [text, ok] = STATES[r.if_oper_status] || ["if.other", null];
    return { ...r, text, ok, in: speeds.value.in[r.index] ?? null, out: speeds.value.out[r.index] ?? null,
      errors: (r.if_in_errors || 0) + (r.if_out_errors || 0) };
  }).sort((a, b) => (b.ok === true) - (a.ok === true) || a.index - b.index);
});
const upCount = computed(() => interfaces.value.filter((r) => r.ok === true).length);
const LIMIT = 25;
const showAll = ref(false);
const shown = computed(() => (showAll.value ? interfaces.value : interfaces.value.slice(0, LIMIT)));
// The graph starts with the busiest interface and then stays on it, until the person clicks another one.
const picked = ref("");
watch(() => route.value.name, () => { picked.value = ""; showAll.value = false; });
watch(interfaces, (rows) => {
  if (rows.some((r) => r.index === picked.value) || !rows.some((r) => r.in != null)) return;
  picked.value = rows.reduce((a, b) => ((b.in || 0) + (b.out || 0) > (a.in || 0) + (a.out || 0) ? b : a)).index;
});
const TRAFFIC = computed(() => [
  { metric: "if_in_octets", label: t("if.in"), color: "#15803d", factor: 8 },
  { metric: "if_out_octets", label: t("if.out"), color: "#3b6fe0", factor: 8 },
]);
const speed = (v) => (v == null ? "-" : v === 0 ? "0" : withUnit(v, "bit/s"));
</script>

<template>
  <div v-if="!target && !saved" class="py-16 text-center text-slate-500">{{ t("not.found") }}</div>
  <div v-else class="space-y-6">
    <div>
      <a href="#/" class="text-sm text-brand hover:underline">{{ t("nav.back") }}</a>
      <div class="mt-2 flex flex-wrap items-center gap-3">
        <h1 class="text-2xl font-bold tracking-tight">{{ route.name }}</h1>
        <StatusPill v-if="target" :ok="target.up" :ok-text="t('state.up')" :bad-text="t('state.down')" />
        <StatusPill v-else :ok="null" :bad-text="t('health.noPoll')" />
      </div>
      <p v-if="target && !target.up" class="mt-1 text-sm text-red-600 dark:text-red-400">{{ target.error }}</p>
      <p v-if="target" class="mt-1 text-sm text-slate-500 dark:text-slate-400">{{ [saved && saved.host, t("device.lastPoll", { ago: ago(target.checked_at) })].filter(Boolean).join(" · ") }}</p>
      <p v-if="!target && saved" class="mt-1 text-sm text-slate-500">{{ saved.host }}</p>
    </div>

    <div class="flex flex-wrap items-center gap-3">
      <span class="text-sm text-slate-500">{{ t("preset.label") }}</span>
      <div class="inline-flex flex-wrap rounded-xl border border-slate-200 bg-white p-1 dark:border-slate-800 dark:bg-slate-900">
        <button type="button" class="rounded-lg px-3 py-1.5 text-sm transition" :class="preset === 'main' ? 'bg-brand-soft font-semibold text-brand dark:bg-brand-soft/20' : 'text-slate-500 hover:text-slate-900 dark:hover:text-slate-100'" @click="preset = 'main'">{{ t("device.overview") }}</button>
        <button type="button" class="rounded-lg px-3 py-1.5 text-sm transition" :class="preset === 'all' ? 'bg-brand-soft font-semibold text-brand dark:bg-brand-soft/20' : 'text-slate-500 hover:text-slate-900 dark:hover:text-slate-100'" @click="preset = 'all'">{{ t("preset.all") }}</button>
        <button v-for="p in usable" :key="p.name" type="button" class="rounded-lg px-3 py-1.5 text-sm transition" :class="preset === p.name ? 'bg-brand-soft font-semibold text-brand dark:bg-brand-soft/20' : 'text-slate-500 hover:text-slate-900 dark:hover:text-slate-100'" @click="preset = p.name">{{ p.title }}</button>
      </div>
    </div>

    <div class="flex flex-wrap items-center gap-3">
      <span class="text-sm text-slate-500">{{ t("range.label") }}</span>
      <div class="inline-flex rounded-xl border border-slate-200 bg-white p-1 dark:border-slate-800 dark:bg-slate-900">
        <button v-for="(secs, r) in RANGES" :key="r" type="button" class="rounded-lg px-3 py-1.5 text-sm transition"
          :class="range === r ? 'bg-brand-soft font-semibold text-brand dark:bg-brand-soft/20' : 'text-slate-500 hover:text-slate-900 dark:hover:text-slate-100'"
          @click="range = r">{{ t(RANGE_KEYS[r]) }}</button>
      </div>
    </div>

    <div class="grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-3">
      <KpiCard :label="t('sla.title')" :value="avail.percent == null ? '-' : avail.percent.toFixed(2) + '%'" :detail="t('sla.window', { n: avail.samples })" :tone="avail.percent == null ? 'idle' : avail.percent >= 99 ? 'ok' : avail.percent >= 95 ? 'warn' : 'bad'" />
      <KpiCard v-if="uptime != null" :label="t('device.uptime')" :value="duration(uptime)" :detail="t('device.since', { time: localTime(target.checked_at - uptime) })" />
      <KpiCard v-if="interfaces.length" :label="t('device.interfaces')" :value="`${upCount} / ${interfaces.length}`" :detail="t('device.interfacesUp')" />
      <KpiCard v-if="cpu != null" :label="t('device.cpu')" :value="pct(cpu)" :detail="t('device.cores', { n: listOf('cpu_load_percent').length })" :tone="load(cpu, 70, 90)" />
      <KpiCard v-if="memory != null" :label="t('device.memory')" :value="pct(memory)" :detail="memoryDetail" :tone="load(memory, 80, 92)" />
      <KpiCard v-if="hottest" :label="t('device.temperature')" :value="`${fmt(hottest.value)} °C`" :detail="hottest.labels.sensor" :tone="load(hottest.value, 65, 80)" />
    </div>

    <template v-if="preset === 'main' && target">
      <div class="grid gap-5 lg:grid-cols-2">
        <ChartCard v-if="picked" :title="t('device.traffic', { name: ifName(target.name, picked) })" :parts="TRAFFIC" :filters="{ target: target.name, ifIndex: picked }" as-rate area unit="bit/s" :since="RANGES[range]" :refresh-key="store.updatedAt" />
        <ChartCard v-if="cpu != null" :title="t('metric.cpu_percent')" metric="cpu_percent" :filters="{ target: target.name }" unit="%" :max="100" area :since="RANGES[range]" :refresh-key="store.updatedAt" />
        <ChartCard v-if="memory != null" :title="t('metric.memory_used_percent')" metric="memory_used_percent" :filters="{ target: target.name }" unit="%" :max="100" area :since="RANGES[range]" :refresh-key="store.updatedAt" />
        <ChartCard v-if="hottest" :title="t('metric.temperature_celsius')" metric="temperature_celsius" :filters="{ target: target.name }" unit="°C" :since="RANGES[range]" :refresh-key="store.updatedAt" />
      </div>

      <section v-if="interfaces.length" class="card">
        <h2 class="text-base font-semibold">{{ t("device.interfaces") }}</h2>
        <p class="mb-3 text-sm text-slate-500 dark:text-slate-400">{{ t("device.pick") }}</p>
        <div class="overflow-x-auto">
          <table class="w-full">
            <thead><tr><th class="th">{{ t("if.name") }}</th><th class="th">{{ t("table.state") }}</th><th class="th text-right">{{ t("if.in") }}</th><th class="th text-right">{{ t("if.out") }}</th><th class="th text-right">{{ t("if.total") }}</th><th class="th text-right">{{ t("if.errors") }}</th></tr></thead>
            <tbody>
              <tr v-for="r in shown" :key="r.index" :class="r.index === picked ? 'bg-brand-soft/60 dark:bg-brand/15' : 'hover:bg-slate-50 dark:hover:bg-slate-800/50'">
                <td class="td"><button type="button" class="whitespace-nowrap text-left font-medium hover:underline" :aria-pressed="r.index === picked" @click="picked = r.index">{{ r.name }}</button></td>
                <td class="td whitespace-nowrap"><StatusPill :ok="r.ok === false ? null : r.ok" :ok-text="t(r.text)" :bad-text="t(r.text)" /></td>
                <td class="td whitespace-nowrap text-right tabular-nums">{{ speed(r.in) }}</td>
                <td class="td whitespace-nowrap text-right tabular-nums">{{ speed(r.out) }}</td>
                <td class="td whitespace-nowrap text-right tabular-nums text-slate-500">{{ human(r.if_in_octets) }} / {{ human(r.if_out_octets) }}</td>
                <td class="td text-right tabular-nums" :class="r.errors ? 'font-semibold text-red-600 dark:text-red-400' : 'text-slate-400'">{{ r.errors }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <button v-if="!showAll && interfaces.length > LIMIT" type="button" class="btn mt-3" @click="showAll = true">{{ t("device.showAll", { n: interfaces.length }) }}</button>
      </section>
    </template>

    <div v-if="preset !== 'main' || !target" class="grid gap-5 lg:grid-cols-2">
      <ChartCard v-if="target" :title="t('chart.reachable')" metric="up" :filters="{ target: target.name }" :since="RANGES[range]" :refresh-key="store.updatedAt" />
      <ChartCard v-else-if="saved" :title="t('chart.reachable')" metric="up" :filters="{ target: route.name }" :since="RANGES[range]" :refresh-key="store.updatedAt" />
      <ChartCard v-for="c in combined" :key="preset + c.key" :title="c.title" :parts="partsOf(activePreset)" :filters="c.filters"
        :as-rate="activePreset.rate" :unit="activePreset.unit" :area="activePreset.kind === 'area'" :since="RANGES[range]" :refresh-key="store.updatedAt" />
      <ChartCard v-for="m in (combined.length ? [] : metrics)" :key="preset + m" :title="metricTitle(m)"
        :metric="m" :filters="{ target: target.name }" :as-rate="useRate(m)" :unit="unitFor(m)"
        :since="RANGES[range]" :refresh-key="store.updatedAt" />
    </div>

    <details v-if="target" class="card">
      <summary class="cursor-pointer text-base font-semibold">{{ t("section.latest") }} ({{ latest.length }})</summary>
      <div class="mt-3 overflow-x-auto">
        <table class="w-full">
          <thead><tr><th class="th">{{ t("table.metric") }}</th><th class="th">{{ t("table.labels") }}</th><th class="th">{{ t("table.value") }}</th></tr></thead>
          <tbody>
            <tr v-for="(s, i) in latest" :key="i" class="hover:bg-slate-50 dark:hover:bg-slate-800/50">
              <td class="td font-mono text-xs">{{ s.metric }}</td><td class="td text-slate-500">{{ labelText(s.labels) }}</td><td class="td font-semibold">{{ fmt(s.value) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </details>
  </div>
</template>
