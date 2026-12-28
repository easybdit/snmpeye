<script setup>
// Loads one metric (or several, with `parts`) for a device or host and draws them together. Its own errors stay inside the card.
import { ref, watch, onMounted } from "vue";
import { get } from "../lib/api.js";
import SvgChart from "./SvgChart.vue";
import { rate } from "../lib/format.js";
import { ifName } from "../lib/store.js";
import { t } from "../lib/i18n.js";

const props = defineProps({
  title: String,
  metric: { type: String, default: "" },
  // [{ metric, label, color, factor }]: several metrics in one graph
  parts: { type: Array, default: null },
  area: { type: Boolean, default: false },
  filters: { type: Object, default: () => ({}) },
  asRate: { type: Boolean, default: false },
  unit: { type: String, default: "" },
  since: { type: Number, required: true },
  max: { type: Number, default: 0 }, // a fixed top for the axis, for example 100 for percent
  refreshKey: { type: Number, default: 0 },
});

const series = ref([]);
const error = ref("");
const loading = ref(true);

function seriesName(labels) {
  const parts = Object.entries(labels).filter(([k]) => k !== "target" && k !== "host").map(([k, v]) => (k === "ifIndex" ? ifName(props.filters.target || labels.target, v) : k === "sensor" ? v : `${k} ${v}`));
  return parts.length ? parts.join(" ") : t("chart.value");
}

async function load() {
  loading.value = true;
  error.value = "";
  try {
    const parts = props.parts || [{ metric: props.metric }];
    const answers = await Promise.all(parts.map((p) =>
      get("/api/v1/history?" + new URLSearchParams({ metric: p.metric, since: String(props.since), ...props.filters }))));
    series.value = answers.flatMap((data, i) => (data.series || []).map((s, _, all) => {
      const { label, metric, color, factor = 1 } = parts[i];
      const points = props.asRate ? rate(s.points) : s.points;
      const own = props.parts ? label || metric : "";
      const labels = seriesName(Object.fromEntries(Object.entries(s.labels).filter(([k]) => !(k in props.filters))));
      return {
        name: own ? (all.length > 1 ? `${own} ${labels}` : own) : labels,
        color: all.length > 1 ? "" : color, // one colour cannot tell many interfaces apart
        points: factor === 1 ? points : points.map(([ts, v]) => [ts, v * factor]),
      };
    }));
  } catch (err) {
    error.value = t("chart.error", { error: err.message });
  } finally {
    loading.value = false;
  }
}

onMounted(load);
watch(() => [props.since, props.metric, props.refreshKey, props.asRate, JSON.stringify([props.parts, props.filters])], load);
</script>

<template>
  <article class="card">
    <h3 class="mb-3 text-sm font-semibold text-slate-700 dark:text-slate-200">{{ title }}</h3>
    <p v-if="error" class="text-sm text-red-600 dark:text-red-400">{{ error }}</p>
    <p v-else-if="loading && !series.length" class="py-10 text-center text-sm text-slate-400">{{ t("chart.loading") }}</p>
    <SvgChart v-else :series="series" :unit="unit" :area="area" :max="max" :no-data="t('chart.noData')" />
  </article>
</template>
