<script setup>
// SNMP traps as they arrive, and planned maintenance windows.
import { computed, ref, watch } from "vue";
import { api, get } from "../lib/api.js";
import { store } from "../lib/store.js";
import { t } from "../lib/i18n.js";
import { localTime } from "../lib/format.js";
import PageHeader from "../components/PageHeader.vue";
import StatusPill from "../components/StatusPill.vue";

const traps = ref({ listening: false, traps: [] });
const windows = ref([]);
const error = ref("");
const msg = ref("");
const canWrite = computed(() => store.signedIn && store.role === "admin");
const names = computed(() => [...store.targets.map((x) => x.name), ...store.agents.map((a) => a.host)]);

// datetime-local wants the browser's own time without a zone
const local = (date) => new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
const blank = () => ({ target: "*", start: local(new Date()), end: local(new Date(Date.now() + 7200000)), reason: "" });
const form = ref(blank());

async function load() {
  try {
    [traps.value, windows.value] = await Promise.all([get("/api/v1/traps?limit=200"), get("/api/v1/maintenance")]);
    error.value = "";
  } catch (err) { error.value = err.message; }
}
watch(() => store.updatedAt, load, { immediate: true });

async function add() {
  msg.value = "";
  const seconds = (text) => Math.floor(new Date(text).getTime() / 1000);
  try {
    await api("POST", "/api/v1/maintenance", { ...form.value, start: seconds(form.value.start), end: seconds(form.value.end) });
    form.value = blank();
    await load();
  } catch (err) { msg.value = err.message; }
}
async function remove(w) {
  if (!window.confirm(t("maint.confirmDelete", { target: w.target }))) return;
  try { await api("DELETE", "/api/v1/maintenance/" + w.id); await load(); } catch (err) { msg.value = err.message; }
}
</script>

<template>
  <div class="space-y-6">
    <PageHeader :title="t('nav.events')" :subtitle="t('events.intro')" />
    <p v-if="error" class="rounded-xl bg-red-50 px-4 py-3 text-sm text-red-700 dark:bg-red-950 dark:text-red-300">{{ error }}</p>

    <section class="card space-y-4" data-panel="maintenance">
      <div>
        <h2 class="text-base font-semibold">{{ t("maint.title") }}</h2>
        <p class="text-sm text-slate-500">{{ t("maint.intro") }}</p>
      </div>
      <form v-if="canWrite" class="grid gap-4 sm:grid-cols-2 lg:grid-cols-4" @submit.prevent="add">
        <label><span class="label">{{ t("maint.target") }}</span>
          <select v-model="form.target" class="input"><option value="*">{{ t("maint.all") }}</option><option v-for="n in names" :key="n" :value="n">{{ n }}</option></select>
        </label>
        <label><span class="label">{{ t("maint.start") }}</span><input v-model="form.start" type="datetime-local" required class="input" /></label>
        <label><span class="label">{{ t("maint.end") }}</span><input v-model="form.end" type="datetime-local" required class="input" /></label>
        <label><span class="label">{{ t("maint.reason") }}</span><input v-model="form.reason" maxlength="200" class="input" /></label>
        <div><button type="submit" class="btn btn-primary">{{ t("maint.add") }}</button></div>
      </form>
      <p v-if="msg" class="rounded-xl bg-red-50 px-4 py-3 text-sm text-red-700 dark:bg-red-950 dark:text-red-300">{{ msg }}</p>
      <div class="overflow-x-auto">
        <table class="w-full">
          <thead><tr><th class="th">{{ t("maint.target") }}</th><th class="th">{{ t("maint.start") }}</th><th class="th">{{ t("maint.end") }}</th><th class="th">{{ t("maint.reason") }}</th><th class="th"></th></tr></thead>
          <tbody>
            <tr v-for="w in windows" :key="w.id">
              <td class="td font-semibold">{{ w.target === "*" ? t("maint.all") : w.target }} <StatusPill v-if="w.active" :ok="null" :bad-text="t('maint.active')" /></td>
              <td class="td whitespace-nowrap">{{ localTime(w.start) }}</td><td class="td whitespace-nowrap">{{ localTime(w.end) }}</td>
              <td class="td text-slate-500">{{ w.reason || "-" }}</td>
              <td class="td text-right"><button v-if="canWrite" class="btn btn-danger" @click="remove(w)">{{ t("form.delete") }}</button></td>
            </tr>
            <tr v-if="!windows.length"><td colspan="5" class="py-6 text-center text-sm text-slate-500">{{ t("maint.none") }}</td></tr>
          </tbody>
        </table>
      </div>
    </section>

    <section class="card space-y-4" data-panel="traps">
      <h2 class="text-base font-semibold">{{ t("trap.title") }}</h2>
      <p v-if="!traps.listening" class="rounded-xl bg-slate-100 px-4 py-3 text-sm text-slate-600 dark:bg-slate-800 dark:text-slate-300">{{ t("trap.off") }}</p>
      <div class="overflow-x-auto">
        <table class="w-full">
          <thead><tr><th class="th">{{ t("table.when") }}</th><th class="th">{{ t("table.target") }}</th><th class="th">{{ t("trap.name") }}</th><th class="th hidden md:table-cell">{{ t("table.details") }}</th></tr></thead>
          <tbody>
            <tr v-for="(x, i) in traps.traps" :key="i">
              <td class="td whitespace-nowrap">{{ localTime(x.ts) }}</td><td class="td">{{ x.device || x.address }}</td>
              <td class="td break-all font-semibold">{{ x.name }}</td><td class="td hidden break-all font-mono text-xs text-slate-500 md:table-cell">{{ x.detail || "-" }}</td>
            </tr>
            <tr v-if="!traps.traps.length"><td colspan="4" class="py-6 text-center text-sm text-slate-500">{{ t("trap.none") }}</td></tr>
          </tbody>
        </table>
      </div>
    </section>
  </div>
</template>
