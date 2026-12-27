<script setup>
// Admins create custom graph presets: a name, a title and the metrics to draw together.
import { onMounted, ref } from "vue";
import { api, get } from "../lib/api.js";
import { t } from "../lib/i18n.js";

const presets = ref([]);
const msg = ref({ kind: "", text: "" });
const form = ref({ name: "", title: "", description: "", metricsText: "", unit: "", rate: false });

async function load() {
  try { presets.value = await get("/api/v1/presets"); } catch (err) { msg.value = { kind: "bad", text: err.message }; }
}

async function create() {
  const metrics = form.value.metricsText.split(/[\n,]+/).map((x) => x.trim()).filter(Boolean);
  try {
    await api("POST", "/api/v1/presets", { name: form.value.name, title: form.value.title, description: form.value.description,
      metrics, unit: form.value.unit, rate: form.value.rate, kind: "line" });
    form.value = { name: "", title: "", description: "", metricsText: "", unit: "", rate: false };
    msg.value = { kind: "ok", text: t("preset.created") };
    await load();
  } catch (err) { msg.value = { kind: "bad", text: err.message }; }
}

async function remove(p) {
  if (!window.confirm(t("preset.confirmDelete", { name: p.name }))) return;
  try { await api("DELETE", "/api/v1/presets/" + encodeURIComponent(p.name)); await load(); }
  catch (err) { msg.value = { kind: "bad", text: err.message }; }
}

onMounted(load);
</script>

<template>
  <section class="card space-y-4">
    <div>
      <h2 class="text-base font-semibold">{{ t("preset.title") }}</h2>
      <p class="text-sm text-slate-500">{{ t("preset.intro") }}</p>
    </div>
    <form class="grid gap-4 sm:grid-cols-2" autocomplete="off" @submit.prevent="create">
      <label><span class="label">{{ t("preset.name") }}</span><input v-model="form.name" required pattern="[A-Za-z0-9][A-Za-z0-9._\-]{0,62}" class="input" /></label>
      <label><span class="label">{{ t("preset.titleField") }}</span><input v-model="form.title" required maxlength="80" class="input" /></label>
      <label class="sm:col-span-2"><span class="label">{{ t("preset.metrics") }}</span>
        <textarea v-model="form.metricsText" rows="3" required spellcheck="false" class="input font-mono text-sm" placeholder="if_in_octets, if_out_octets"></textarea>
      </label>
      <label><span class="label">{{ t("preset.unit") }}</span><input v-model="form.unit" maxlength="12" class="input" /></label>
      <label class="flex items-center gap-2 self-end text-sm"><input v-model="form.rate" type="checkbox" /> {{ t("preset.rate") }}</label>
      <div class="sm:col-span-2"><button type="submit" class="btn btn-primary">{{ t("preset.create") }}</button></div>
    </form>
    <p v-if="msg.text" class="rounded-xl px-4 py-3 text-sm" :class="msg.kind === 'ok' ? 'bg-emerald-50 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300' : 'bg-red-50 text-red-700 dark:bg-red-950 dark:text-red-300'">{{ msg.text }}</p>
    <div class="overflow-x-auto">
      <table class="w-full">
        <thead><tr><th class="th">{{ t("preset.name") }}</th><th class="th">{{ t("preset.titleField") }}</th><th class="th">{{ t("preset.metrics") }}</th><th class="th"></th></tr></thead>
        <tbody>
          <tr v-for="p in presets" :key="p.name">
            <td class="td font-mono text-xs">{{ p.name }}<span v-if="p.builtin" class="ml-2 text-xs text-slate-500">({{ t("preset.builtin") }})</span></td>
            <td class="td">{{ p.title }}</td>
            <td class="td text-slate-500">{{ p.metrics.join(", ") }}</td>
            <td class="td text-right"><button v-if="!p.builtin" class="btn btn-danger" @click="remove(p)">{{ t("form.delete") }}</button></td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>
