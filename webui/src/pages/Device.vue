<script setup>
import { computed, ref, onMounted, watch } from "vue";
import { get } from "../lib/api.js";
import { store } from "../lib/store.js";
import { route } from "../lib/router.js";
import { t } from "../lib/i18n.js";
import { fmt } from "../lib/format.js";
import ChartCard from "../components/ChartCard.vue";
import StatusPill from "../components/StatusPill.vue";
import KpiCard from "../components/KpiCard.vue";

const RANGES = { "1h": 3600, "6h": 21600, "24h": 86400 };
const RANGE_KEYS = { "1h": "range.1h", "6h": "range.6h", "24h": "range.24h" };
const COUNTER = /octets|errors|packets|discards/;
const range = ref("1h");
// Graph presets: a named set of metrics drawn together. "all" shows every metric of the device.
const presets = ref([]);
const preset = ref("all");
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
const metrics = computed(() => {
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
const labelText = (labels) => Object.entries(labels).map(([k, v]) => `${k} ${v}`).join(" ") || "-";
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
      <p v-if="!target && saved" class="mt-1 text-sm text-slate-500">{{ saved.host }}</p>
    </div>

    <div class="flex flex-wrap items-center gap-3">
      <span class="text-sm text-slate-500">{{ t("preset.label") }}</span>
      <div class="inline-flex flex-wrap rounded-xl border border-slate-200 bg-white p-1 dark:border-slate-800 dark:bg-slate-900">
        <button type="button" class="rounded-lg px-3 py-1.5 text-sm transition" :class="preset === 'all' ? 'bg-brand-soft font-semibold text-brand dark:bg-brand-soft/20' : 'text-slate-500 hover:text-slate-900 dark:hover:text-slate-100'" @click="preset = 'all'">{{ t("preset.all") }}</button>
        <button v-for="p in presets" :key="p.name" type="button" class="rounded-lg px-3 py-1.5 text-sm transition" :class="preset === p.name ? 'bg-brand-soft font-semibold text-brand dark:bg-brand-soft/20' : 'text-slate-500 hover:text-slate-900 dark:hover:text-slate-100'" @click="preset = p.name">{{ p.title }}</button>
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

    <div class="grid gap-4 sm:grid-cols-2">
      <KpiCard :label="t('sla.title')" :value="avail.percent == null ? '-' : avail.percent.toFixed(2) + '%'" :detail="t('sla.window', { n: avail.samples })" :tone="avail.percent == null ? 'idle' : avail.percent >= 99 ? 'ok' : avail.percent >= 95 ? 'warn' : 'bad'" />
    </div>

    <div class="grid gap-5 lg:grid-cols-2">
      <ChartCard v-if="target" :title="t('chart.reachable')" metric="up" :filters="{ target: target.name }" :since="RANGES[range]" :refresh-key="store.updatedAt" />
      <ChartCard v-else-if="saved" :title="t('chart.reachable')" metric="up" :filters="{ target: route.name }" :since="RANGES[range]" :refresh-key="store.updatedAt" />
      <ChartCard v-for="c in combined" :key="preset + c.key" :title="c.title" :parts="partsOf(activePreset)" :filters="c.filters"
        :as-rate="activePreset.rate" :unit="activePreset.unit" :area="activePreset.kind === 'area'" :since="RANGES[range]" :refresh-key="store.updatedAt" />
      <ChartCard v-for="m in (combined.length ? [] : metrics)" :key="preset + m" :title="useRate(m) ? `${m} (${t('chart.perSecond')})` : m"
        :metric="m" :filters="{ target: target.name }" :as-rate="useRate(m)" :unit="unitFor(m)"
        :since="RANGES[range]" :refresh-key="store.updatedAt" />
    </div>

    <section v-if="target" class="card">
      <h2 class="mb-3 text-base font-semibold">{{ t("section.latest") }}</h2>
      <div class="overflow-x-auto">
        <table class="w-full">
          <thead><tr><th class="th">{{ t("table.metric") }}</th><th class="th">{{ t("table.labels") }}</th><th class="th">{{ t("table.value") }}</th></tr></thead>
          <tbody>
            <tr v-for="(s, i) in latest" :key="i" class="hover:bg-slate-50 dark:hover:bg-slate-800/50">
              <td class="td font-mono text-xs">{{ s.metric }}</td><td class="td text-slate-500">{{ labelText(s.labels) }}</td><td class="td font-semibold">{{ fmt(s.value) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </div>
</template>
