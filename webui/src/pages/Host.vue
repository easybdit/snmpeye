<script setup>
import { computed, ref } from "vue";
import { store } from "../lib/store.js";
import { route } from "../lib/router.js";
import { t } from "../lib/i18n.js";
import { ago, human, percent } from "../lib/format.js";
import ChartCard from "../components/ChartCard.vue";
import StatusPill from "../components/StatusPill.vue";

const RANGES = { "1h": 3600, "6h": 21600, "24h": 86400 };
const RANGE_KEYS = { "1h": "range.1h", "6h": "range.6h", "24h": "range.24h" };
const range = ref("1h");

const host = computed(() => store.agents.find((a) => a.host === route.value.name) || null);
</script>

<template>
  <div v-if="!host" class="py-16 text-center text-slate-500">{{ t("not.found") }}</div>
  <div v-else class="space-y-6">
    <div>
      <a href="#/" class="text-sm text-brand hover:underline">{{ t("nav.back") }}</a>
      <div class="mt-2 flex flex-wrap items-center gap-3">
        <h1 class="text-2xl font-bold tracking-tight">{{ host.host }}</h1>
        <StatusPill :ok="!host.stale" :ok-text="t('state.online')" :bad-text="t('state.stale')" />
      </div>
      <p class="mt-1 text-sm text-slate-500">{{ t("table.lastSeen") }}: {{ ago(host.last_seen) }}</p>
    </div>

    <div class="flex flex-wrap items-center gap-3">
      <span class="text-sm text-slate-500">{{ t("range.label") }}</span>
      <div class="inline-flex rounded-xl border border-slate-200 bg-white p-1 dark:border-slate-800 dark:bg-slate-900">
        <button v-for="(secs, r) in RANGES" :key="r" type="button" class="rounded-lg px-3 py-1.5 text-sm transition"
          :class="range === r ? 'bg-brand-soft font-semibold text-brand dark:bg-brand-soft/20' : 'text-slate-500 hover:text-slate-900 dark:hover:text-slate-100'"
          @click="range = r">{{ t(RANGE_KEYS[r]) }}</button>
      </div>
    </div>

    <div class="grid gap-5 lg:grid-cols-2">
      <ChartCard :title="t('table.load1')" metric="host_load1" :filters="{ host: host.host }" :since="RANGES[range]" :refresh-key="store.updatedAt" />
      <ChartCard :title="t('chart.memoryAvailable')" metric="host_memory_available_bytes" :filters="{ host: host.host }" unit="B" :since="RANGES[range]" :refresh-key="store.updatedAt" />
      <ChartCard :title="t('chart.diskUsed')" metric="host_disk_used_bytes" :filters="{ host: host.host }" unit="B" :since="RANGES[range]" :refresh-key="store.updatedAt" />
    </div>

    <section class="card">
      <h2 class="mb-3 text-base font-semibold">{{ t("section.latest") }}</h2>
      <dl class="grid gap-4 sm:grid-cols-3">
        <div><dt class="label">{{ t("table.load1") }}</dt><dd class="text-lg font-semibold">{{ host.metrics.load1 != null ? host.metrics.load1.toFixed(2) : "-" }}</dd></div>
        <div><dt class="label">{{ t("table.memoryFree") }}</dt><dd class="text-lg font-semibold">{{ percent(host.metrics.memory_available_bytes, host.metrics.memory_total_bytes) }} <span class="text-sm font-normal text-slate-500">({{ human(host.metrics.memory_available_bytes) }})</span></dd></div>
        <div><dt class="label">{{ t("table.diskUsed") }}</dt><dd class="text-lg font-semibold">{{ percent(host.metrics.disk_used_bytes, host.metrics.disk_total_bytes) }}</dd></div>
      </dl>
    </section>
  </div>
</template>
