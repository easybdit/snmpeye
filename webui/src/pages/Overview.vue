<script setup>
import { computed, ref } from "vue";
import { store, ifName } from "../lib/store.js";
import { t } from "../lib/i18n.js";
import { ago, localTime } from "../lib/format.js";
import StatusPill from "../components/StatusPill.vue";
import KpiCard from "../components/KpiCard.vue";
import TopologyMap from "../components/TopologyMap.vue";
import PageHeader from "../components/PageHeader.vue";

const search = ref("");
const onlyDown = ref(false);
const checkKeys = { database: "check.database", admin_token: "check.admin_token", polling: "check.polling", agents: "check.agents" };

const targets = computed(() => {
  const q = search.value.trim().toLowerCase();
  return store.targets.filter((x) => (!q || x.name.toLowerCase().includes(q)) && (!onlyDown.value || !x.up));
});
const agents = computed(() => store.agents.filter((a) => !search.value.trim() || a.host.toLowerCase().includes(search.value.trim().toLowerCase())));
const health = computed(() => (store.status && store.status.checks) || []);
const lastPoll = computed(() => (store.status && store.status.last_poll) ? t("health.lastPoll", { time: ago(store.status.last_poll) }) : t("health.noPoll"));
const upCount = computed(() => store.targets.filter((x) => x.up).length);
const onlineHosts = computed(() => store.agents.filter((a) => !a.stale).length);
const checksOk = computed(() => health.value.filter((c) => c.ok === true).length);
const checksTotal = computed(() => health.value.filter((c) => c.ok !== null).length);
const firing = computed(() => store.alerts.active.length);
const memFree = (m) => (m.memory_available_bytes != null && m.memory_total_bytes ? Math.round((100 * m.memory_available_bytes) / m.memory_total_bytes) + "%" : "-");
const diskUsed = (m) => (m.disk_used_bytes != null && m.disk_total_bytes ? Math.round((100 * m.disk_used_bytes) / m.disk_total_bytes) + "%" : "-");
</script>

<template>
  <div class="space-y-6">
    <PageHeader :title="t('nav.overview')" :subtitle="lastPoll" />

    <div class="grid grid-cols-2 gap-4 xl:grid-cols-4">
      <KpiCard :label="t('nav.devices')" :value="`${upCount} / ${store.targets.length}`" :detail="t('state.up')" tone="ok" />
      <KpiCard :label="t('section.agents')" :value="`${onlineHosts} / ${store.agents.length}`" :detail="t('state.online')" tone="brand" />
      <KpiCard :label="t('section.alerts')" :value="firing" :detail="t('state.firing')" :tone="firing ? 'bad' : 'idle'" />
      <KpiCard :label="t('section.health')" :value="`${checksOk} / ${checksTotal}`" :detail="t('health.noPoll')" :tone="checksOk === checksTotal ? 'ok' : 'warn'" />
    </div>

    <section class="card">
      <TopologyMap />
    </section>

    <section class="card">
      <h2 class="mb-4 text-base font-semibold">{{ t("section.health") }}</h2>
      <ul class="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <li v-for="c in health" :key="c.id" class="flex gap-3 rounded-xl border p-3.5" :class="c.ok === false ? 'border-red-200 bg-red-50/70 dark:border-red-900 dark:bg-red-950/30' : 'border-slate-200 bg-slate-50/70 dark:border-slate-800 dark:bg-slate-950/40'">
          <span class="mt-1.5 h-2.5 w-2.5 flex-none rounded-full" :class="c.ok === true ? 'bg-emerald-500' : c.ok === false ? 'bg-red-500' : 'bg-slate-400'"></span>
          <div class="min-w-0">
            <p class="text-sm font-semibold">{{ t(checkKeys[c.id] || c.id) }}</p>
            <p class="text-xs text-slate-500 dark:text-slate-400">{{ c.detail }}</p>
          </div>
        </li>
      </ul>
    </section>

    <div class="flex flex-wrap items-center gap-4">
      <input v-model="search" type="search" class="input max-w-sm" :placeholder="t('search.placeholder')" :aria-label="t('search.placeholder')" />
      <label class="inline-flex items-center gap-2 text-sm text-slate-600 dark:text-slate-300"><input v-model="onlyDown" type="checkbox" /> {{ t("filter.onlyDown") }}</label>
    </div>

    <section class="card">
      <h2 class="mb-3 text-base font-semibold">{{ t("section.targets") }}</h2>
      <div class="overflow-x-auto">
        <table class="w-full">
          <thead><tr><th class="th">{{ t("table.target") }}</th><th class="th">{{ t("table.state") }}</th><th class="th hidden sm:table-cell">{{ t("table.lastPoll") }}</th><th class="th hidden md:table-cell">{{ t("table.details") }}</th></tr></thead>
          <tbody>
            <tr v-for="x in targets" :key="x.name" class="hover:bg-slate-50 dark:hover:bg-slate-800/50">
              <td class="td"><a :href="'#/device/' + encodeURIComponent(x.name)" class="font-semibold text-brand hover:underline">{{ x.name }}</a></td>
              <td class="td"><StatusPill :ok="x.up" :ok-text="t('state.up')" :bad-text="t('state.down')" /></td>
              <td class="td hidden whitespace-nowrap sm:table-cell" :title="localTime(x.checked_at)">{{ ago(x.checked_at) }}</td>
              <td class="td hidden text-slate-500 md:table-cell">{{ x.up ? t("detail.samples", { count: x.samples.length }) : (x.error || t("detail.noAnswer")) }}</td>
            </tr>
            <tr v-if="!targets.length"><td colspan="4" class="py-8 text-center text-sm text-slate-500">{{ t("empty.targets") }}</td></tr>
          </tbody>
        </table>
      </div>
    </section>

    <section class="card">
      <h2 class="mb-3 text-base font-semibold">{{ t("section.agents") }}</h2>
      <div class="overflow-x-auto">
        <table class="w-full">
          <thead><tr><th class="th">{{ t("table.host") }}</th><th class="th">{{ t("table.state") }}</th><th class="th hidden md:table-cell">{{ t("table.lastSeen") }}</th><th class="th">{{ t("table.load1") }}</th><th class="th hidden md:table-cell">{{ t("table.memoryFree") }}</th><th class="th">{{ t("table.diskUsed") }}</th></tr></thead>
          <tbody>
            <tr v-for="a in agents" :key="a.host" class="hover:bg-slate-50 dark:hover:bg-slate-800/50">
              <td class="td"><a :href="'#/host/' + encodeURIComponent(a.host)" class="font-semibold text-brand hover:underline">{{ a.host }}</a></td>
              <td class="td"><StatusPill :ok="!a.stale" :ok-text="t('state.online')" :bad-text="t('state.stale')" /></td>
              <td class="td hidden whitespace-nowrap md:table-cell">{{ ago(a.last_seen) }}</td>
              <td class="td">{{ a.metrics.load1 != null ? a.metrics.load1.toFixed(2) : "-" }}</td>
              <td class="td hidden whitespace-nowrap md:table-cell">{{ memFree(a.metrics) }}</td>
              <td class="td">{{ diskUsed(a.metrics) }}</td>
            </tr>
            <tr v-if="!agents.length"><td colspan="6" class="py-8 text-center text-sm text-slate-500">{{ t("empty.agents") }}</td></tr>
          </tbody>
        </table>
      </div>
    </section>

    <section class="card">
      <h2 class="mb-3 text-base font-semibold">{{ t("section.alerts") }}</h2>
      <div class="overflow-x-auto">
        <table class="w-full">
          <thead><tr><th class="th">{{ t("table.when") }}</th><th class="th">{{ t("table.rule") }}</th><th class="th">{{ t("table.state") }}</th><th class="th">{{ t("table.event") }}</th></tr></thead>
          <tbody>
            <tr v-for="(a, i) in store.alerts.active" :key="'a' + i">
              <td class="td">-</td><td class="td">{{ a.rule }}</td><td class="td"><StatusPill :ok="false" :bad-text="t('state.firing')" /></td>
              <td class="td text-slate-500">{{ Object.entries(a.labels).map(([k, v]) => k === 'ifIndex' ? ifName(a.labels.target, v) : k + '=' + v).join(', ') }}</td>
            </tr>
            <tr v-for="(e, i) in store.alerts.history.slice(0, 50)" :key="'h' + i">
              <td class="td whitespace-nowrap">{{ localTime(e.timestamp) }}</td><td class="td">{{ e.rule }}</td>
              <td class="td"><StatusPill :ok="e.state === 'resolved' ? true : e.state === 'trap' ? null : false" :ok-text="t('state.resolved')" :bad-text="t(e.state === 'trap' ? 'state.trap' : e.state === 'escalated' ? 'state.escalated' : 'state.firing')" /></td>
              <td class="td text-slate-500">{{ e.title }}</td>
            </tr>
            <tr v-if="!store.alerts.active.length && !store.alerts.history.length"><td colspan="4" class="py-8 text-center text-sm text-slate-500">{{ t("empty.alerts") }}</td></tr>
          </tbody>
        </table>
      </div>
    </section>
  </div>
</template>
