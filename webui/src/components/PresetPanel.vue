<script setup>
// Graph template editor: pick metrics, set label, colour and factor for each, and see the graph before saving.
import { computed, onMounted, ref, watch } from "vue";
import { api, get } from "../lib/api.js";
import { store } from "../lib/store.js";
import { t } from "../lib/i18n.js";
import ChartCard from "./ChartCard.vue";

const PALETTE = ["#15803d", "#3b6fe0", "#e0643a", "#8e44ad", "#b45309", "#0e9aa7"];
const blank = () => ({ name: "", title: "", description: "", unit: "", rate: false, kind: "line", layout: "combined", rows: [] });

const presets = ref([]);
const known = ref([]); // every series the server has values for
const form = ref(blank());
const editing = ref(""); // name of the preset being changed; empty: a new one
const pick = ref("");
const device = ref("");
const msg = ref({ kind: "", text: "" });

async function load() {
  try {
    [presets.value, known.value] = await Promise.all([get("/api/v1/presets"), get("/api/v1/series")]);
  } catch (err) { msg.value = { kind: "bad", text: err.message }; }
}

const metricNames = computed(() => [...new Set(known.value.map((s) => s.metric))].filter((m) => m !== "up").sort());
const sourcesOf = (row) => known.value.filter((s) => s.metric === row.metric).map((s) => s.labels.target || s.labels.host);
const devices = computed(() => [...new Set(form.value.rows.flatMap(sourcesOf))].filter(Boolean).sort());
watch(devices, (list) => { if (!list.includes(device.value)) device.value = list[0] || ""; });

function addMetric() {
  const metric = pick.value.trim();
  if (!metric || form.value.rows.some((r) => r.metric === metric)) return;
  form.value.rows.push({ metric, label: "", color: PALETTE[form.value.rows.length % PALETTE.length], factor: 1 });
  pick.value = "";
}

function fill(p, name) {
  form.value = {
    name, title: p.title, description: p.description, unit: p.unit, rate: p.rate, kind: p.kind, layout: p.layout,
    rows: p.metrics.map((metric, i) => ({ metric, label: "", color: PALETTE[i % PALETTE.length], factor: 1, ...(p.styles[metric] || {}) })),
  };
  form.value.rows.forEach((r, i) => { r.color ||= PALETTE[i % PALETTE.length]; });
  editing.value = p.builtin || !name ? "" : p.name;
  msg.value = { kind: "", text: "" };
}
function reset() { form.value = blank(); editing.value = ""; }

// The preview shows one interface, the first one, when the template makes a graph per interface.
const preview = computed(() => {
  if (!device.value || !form.value.rows.length) return null;
  const names = form.value.rows.map((r) => r.metric);
  const first = known.value.find((s) => names.includes(s.metric) && (s.labels.target || s.labels.host) === device.value);
  if (!first) return null;
  const { target, host, ...rest } = first.labels;
  return { ...(target ? { target } : { host }), ...(form.value.layout === "per_index" ? rest : {}) };
});

async function save() {
  const { rows, ...rest } = form.value;
  if (!rows.length) { msg.value = { kind: "bad", text: t("preset.needMetric") }; return; }
  const body = { ...rest, metrics: rows.map((r) => r.metric),
    styles: Object.fromEntries(rows.map((r) => [r.metric, { label: r.label, color: r.color, factor: Number(r.factor) }])) };
  try {
    if (editing.value) await api("PUT", "/api/v1/presets/" + encodeURIComponent(editing.value), body);
    else await api("POST", "/api/v1/presets", body);
    reset();
    await load();
    msg.value = { kind: "ok", text: t("preset.created") };
  } catch (err) { msg.value = { kind: "bad", text: err.message }; }
}

async function remove(p) {
  if (!window.confirm(t("preset.confirmDelete", { name: p.name }))) return;
  try { await api("DELETE", "/api/v1/presets/" + encodeURIComponent(p.name)); if (editing.value === p.name) reset(); await load(); }
  catch (err) { msg.value = { kind: "bad", text: err.message }; }
}

onMounted(load);
</script>

<template>
  <section class="card space-y-4" data-panel="presets">
    <div>
      <h2 class="text-base font-semibold">{{ t("preset.title") }}</h2>
      <p class="text-sm text-slate-500">{{ t("preset.intro") }}</p>
    </div>
    <form class="grid gap-4 sm:grid-cols-2" autocomplete="off" @submit.prevent="save">
      <label><span class="label">{{ t("preset.name") }}</span><input v-model="form.name" required :disabled="!!editing" pattern="[A-Za-z0-9][A-Za-z0-9._\-]{0,62}" class="input" /></label>
      <label><span class="label">{{ t("preset.titleField") }}</span><input v-model="form.title" required maxlength="80" class="input" /></label>
      <div class="sm:col-span-2">
        <label class="label" for="preset-pick">{{ t("preset.addMetric") }}</label>
        <div class="flex gap-2">
          <input id="preset-pick" v-model="pick" list="preset-metrics" class="input font-mono text-sm" placeholder="if_in_octets" @keydown.enter.prevent="addMetric" />
          <datalist id="preset-metrics"><option v-for="m in metricNames" :key="m" :value="m" /></datalist>
          <button type="button" class="btn flex-none" @click="addMetric">{{ t("preset.add") }}</button>
        </div>
      </div>
      <div v-if="form.rows.length" class="overflow-x-auto sm:col-span-2">
        <table class="w-full">
          <thead><tr><th class="th">{{ t("table.metric") }}</th><th class="th">{{ t("preset.label2") }}</th><th class="th">{{ t("preset.color") }}</th><th class="th">{{ t("preset.factor") }}</th><th class="th"></th></tr></thead>
          <tbody>
            <tr v-for="(r, i) in form.rows" :key="r.metric">
              <td class="td font-mono text-xs">{{ r.metric }}</td>
              <td class="td"><input v-model="r.label" maxlength="40" class="input min-w-[7rem]" :aria-label="t('preset.label2')" /></td>
              <td class="td"><input v-model="r.color" type="color" class="h-9 w-12 rounded border border-slate-300 dark:border-slate-700" :aria-label="t('preset.color')" /></td>
              <td class="td"><input v-model="r.factor" type="number" step="any" required class="input w-24" :aria-label="t('preset.factor')" /></td>
              <td class="td text-right"><button type="button" class="btn" @click="form.rows.splice(i, 1)">{{ t("preset.removeMetric") }}</button></td>
            </tr>
          </tbody>
        </table>
        <p class="mt-1 text-xs text-slate-500">{{ t("preset.factorHint") }}</p>
      </div>
      <label><span class="label">{{ t("preset.layout") }}</span>
        <select v-model="form.layout" class="input">
          <option value="combined">{{ t("preset.layoutCombined") }}</option>
          <option value="per_index">{{ t("preset.layoutPerIndex") }}</option>
          <option value="separate">{{ t("preset.layoutSeparate") }}</option>
        </select>
      </label>
      <label><span class="label">{{ t("preset.kind") }}</span>
        <select v-model="form.kind" class="input"><option value="line">{{ t("preset.kindLine") }}</option><option value="area">{{ t("preset.kindArea") }}</option></select>
      </label>
      <label><span class="label">{{ t("preset.unit") }}</span><input v-model="form.unit" maxlength="12" class="input" /></label>
      <label class="flex items-center gap-2 self-end pb-2 text-sm"><input v-model="form.rate" type="checkbox" /> {{ t("preset.rate") }}</label>
      <div v-if="preview" class="space-y-2 sm:col-span-2">
        <label class="flex items-center gap-2 text-sm text-slate-500">{{ t("preset.preview") }}
          <select v-model="device" class="input max-w-xs"><option v-for="d in devices" :key="d" :value="d">{{ d }}</option></select>
        </label>
        <ChartCard :title="form.title || t('preset.preview')" :parts="form.rows" :filters="preview" :as-rate="form.rate" :unit="form.unit" :area="form.kind === 'area'" :since="3600" :refresh-key="store.updatedAt" />
      </div>
      <div class="flex gap-2 sm:col-span-2">
        <button type="submit" class="btn btn-primary">{{ t(editing ? "preset.update" : "preset.create") }}</button>
        <button v-if="editing" type="button" class="btn" @click="reset">{{ t("form.cancel") }}</button>
      </div>
    </form>
    <p v-if="msg.text" class="rounded-xl px-4 py-3 text-sm" :class="msg.kind === 'ok' ? 'bg-emerald-50 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300' : 'bg-red-50 text-red-700 dark:bg-red-950 dark:text-red-300'">{{ msg.text }}</p>
    <div class="overflow-x-auto">
      <table class="w-full">
        <thead><tr><th class="th">{{ t("preset.name") }}</th><th class="th">{{ t("preset.titleField") }}</th><th class="th hidden md:table-cell">{{ t("table.metric") }}</th><th class="th"></th></tr></thead>
        <tbody>
          <tr v-for="p in presets" :key="p.name">
            <td class="td font-mono text-xs">{{ p.name }}<span v-if="p.builtin" class="ml-2 text-xs text-slate-500">({{ t("preset.builtin") }})</span></td>
            <td class="td">{{ p.title }}</td>
            <td class="td hidden text-slate-500 md:table-cell">{{ p.metrics.join(", ") }}</td>
            <td class="td whitespace-nowrap text-right">
              <button v-if="!p.builtin" class="btn mr-2" @click="fill(p, p.name)">{{ t("preset.edit") }}</button>
              <button v-else class="btn" @click="fill(p, p.name + '-copy')">{{ t("preset.copy") }}</button>
              <button v-if="!p.builtin" class="btn btn-danger" @click="remove(p)">{{ t("form.delete") }}</button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>
