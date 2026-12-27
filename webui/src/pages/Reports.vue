<script setup>
// Availability per device over days or months, against a goal, with a CSV download.
import { computed, ref, watch } from "vue";
import { get } from "../lib/api.js";
import { t } from "../lib/i18n.js";
import PageHeader from "../components/PageHeader.vue";
import StatusPill from "../components/StatusPill.vue";

const days = ref(30);
const goal = ref(99.9);
const report = ref(null);
const error = ref("");
const query = computed(() => `days=${days.value}&goal=${goal.value}`);

async function load() {
  error.value = "";
  try { report.value = await get("/api/v1/sla?" + query.value); } catch (err) { report.value = null; error.value = err.message; }
}
watch(query, load, { immediate: true });

const pct = (v) => (v == null ? "-" : v.toFixed(3).replace(/\.?0+$/, "") + "%");
function downtime(minutes) {
  if (minutes < 60) return t("sla.minutes", { n: Math.round(minutes) });
  return t("sla.hours", { h: Math.floor(minutes / 60), m: Math.round(minutes % 60) });
}
const barClass = (p) => (p >= goal.value ? "fill-emerald-500" : p >= 95 ? "fill-amber-500" : "fill-red-500");
</script>

<template>
  <div class="space-y-6">
    <PageHeader :title="t('nav.reports')" :subtitle="t('sla.intro')" />
    <section class="card space-y-4">
      <div class="flex flex-wrap items-end gap-4">
        <label><span class="label">{{ t("sla.period") }}</span>
          <select v-model.number="days" class="input"><option v-for="d in [7, 30, 90, 365]" :key="d" :value="d">{{ t("sla.days", { n: d }) }}</option></select>
        </label>
        <label><span class="label">{{ t("sla.goal") }}</span>
          <select v-model.number="goal" class="input"><option v-for="g in [99, 99.5, 99.9, 99.95, 99.99]" :key="g" :value="g">{{ g }}%</option></select>
        </label>
        <a class="btn" :href="'/api/v1/reports/sla.csv?' + query" download>{{ t("sla.csv") }}</a>
      </div>
      <p v-if="error" class="rounded-xl bg-red-50 px-4 py-3 text-sm text-red-700 dark:bg-red-950 dark:text-red-300">{{ error }}</p>
      <div v-if="report" class="overflow-x-auto">
        <table class="w-full" data-table="sla">
          <thead><tr><th class="th">{{ t("table.target") }}</th><th class="th">{{ t("sla.title") }}</th><th class="th">{{ t("sla.result") }}</th><th class="th">{{ t("sla.downtime") }}</th><th class="th hidden md:table-cell">{{ t("sla.worst") }}</th><th class="th hidden lg:table-cell">{{ t("sla.daily") }}</th></tr></thead>
          <tbody>
            <tr v-for="d in report.devices" :key="d.target">
              <td class="td"><a :href="'#/device/' + encodeURIComponent(d.target)" class="font-semibold text-brand hover:underline">{{ d.target }}</a></td>
              <td class="td font-semibold">{{ pct(d.percent) }}</td>
              <td class="td"><StatusPill :ok="d.meets_goal" :ok-text="t('sla.met')" :bad-text="t(d.meets_goal === null ? 'sla.noData' : 'sla.missed')" /></td>
              <td class="td whitespace-nowrap">{{ d.percent == null ? "-" : downtime(d.downtime_minutes) }}</td>
              <td class="td hidden whitespace-nowrap md:table-cell">{{ d.worst_day ? `${d.worst_day} (${pct(d.worst_percent)})` : "-" }}</td>
              <td class="td hidden lg:table-cell">
                <svg :viewBox="`0 0 ${d.daily.length * 6} 24`" :width="Math.min(d.daily.length * 6, 240)" height="24" preserveAspectRatio="none" role="img" :aria-label="t('sla.daily')">
                  <rect v-for="(x, i) in d.daily" :key="x.day" :x="i * 6" :y="24 - Math.max(2, x.percent * 0.24)" width="5" :height="Math.max(2, x.percent * 0.24)" :class="barClass(x.percent)"><title>{{ x.day }}: {{ pct(x.percent) }}</title></rect>
                </svg>
              </td>
            </tr>
            <tr v-if="!report.devices.length"><td colspan="6" class="py-8 text-center text-sm text-slate-500">{{ t("empty.targets") }}</td></tr>
          </tbody>
        </table>
      </div>
      <p class="text-xs text-slate-500">{{ t("sla.note") }}</p>
    </section>
  </div>
</template>
