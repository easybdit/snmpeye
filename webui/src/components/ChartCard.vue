<script setup>
// Loads one history series for a device or host and draws it. Its own errors stay inside the card.
import { ref, watch, onMounted } from "vue";
import { get } from "../lib/api.js";
import SvgChart from "./SvgChart.vue";
import { rate } from "../lib/format.js";
import { t } from "../lib/i18n.js";

const props = defineProps({
  title: String,
  metric: String,
  filters: { type: Object, default: () => ({}) },
  asRate: { type: Boolean, default: false },
  unit: { type: String, default: "" },
  since: { type: Number, required: true },
  refreshKey: { type: Number, default: 0 },
});

const series = ref([]);
const error = ref("");
const loading = ref(true);

function seriesName(labels) {
  const parts = Object.entries(labels).filter(([k]) => k !== "target" && k !== "host").map(([k, v]) => `${k} ${v}`);
  return parts.length ? parts.join(" ") : t("chart.value");
}

async function load() {
  loading.value = true;
  error.value = "";
  try {
    const q = new URLSearchParams({ metric: props.metric, since: String(props.since), ...props.filters });
    const data = await get("/api/v1/history?" + q.toString());
    series.value = (data.series || []).map((s) => ({
      name: seriesName(s.labels),
      points: props.asRate ? rate(s.points) : s.points,
    }));
  } catch (err) {
    error.value = t("chart.error", { error: err.message });
  } finally {
    loading.value = false;
  }
}

onMounted(load);
watch(() => [props.since, props.metric, props.refreshKey], load);
</script>

<template>
  <article class="card">
    <h3 class="mb-3 text-sm font-semibold text-slate-700 dark:text-slate-200">{{ title }}</h3>
    <p v-if="error" class="text-sm text-red-600 dark:text-red-400">{{ error }}</p>
    <p v-else-if="loading && !series.length" class="py-10 text-center text-sm text-slate-400">{{ t("chart.loading") }}</p>
    <SvgChart v-else :series="series" :unit="unit" :no-data="t('chart.noData')" />
  </article>
</template>
