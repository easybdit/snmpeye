<script setup>
// Who changed what, and when. Admins only. Passwords, tokens and communities are never recorded.
import { onMounted, ref } from "vue";
import { get } from "../lib/api.js";
import { t } from "../lib/i18n.js";
import { localTime } from "../lib/format.js";

const rows = ref([]);
const error = ref("");
const limit = ref(100);

async function load() {
  error.value = "";
  try {
    rows.value = await get("/api/v1/audit?limit=" + limit.value);
  } catch (err) {
    error.value = err.message;
  }
}

onMounted(load);
</script>

<template>
  <section class="card space-y-4">
    <div class="flex flex-wrap items-end justify-between gap-3">
      <div>
        <h2 class="text-base font-semibold">{{ t("audit.title") }}</h2>
        <p class="text-sm text-slate-500">{{ t("audit.intro") }}</p>
      </div>
      <button class="btn" @click="load">{{ t("audit.refresh") }}</button>
    </div>
    <p v-if="error" class="rounded-xl bg-red-50 px-4 py-3 text-sm text-red-700 dark:bg-red-950 dark:text-red-300">{{ error }}</p>
    <div class="overflow-x-auto">
      <table class="w-full">
        <thead><tr><th class="th">{{ t("audit.when") }}</th><th class="th">{{ t("audit.who") }}</th><th class="th">{{ t("audit.action") }}</th><th class="th">{{ t("audit.target") }}</th><th class="th">{{ t("audit.from") }}</th><th class="th">{{ t("audit.detail") }}</th></tr></thead>
        <tbody>
          <tr v-for="(r, i) in rows" :key="i">
            <td class="td whitespace-nowrap">{{ localTime(r.ts) }}</td>
            <td class="td">{{ r.actor }}<span v-if="r.role" class="text-xs text-slate-500"> ({{ r.role }})</span></td>
            <td class="td font-mono text-xs">{{ r.action }}</td>
            <td class="td">{{ r.target || '-' }}</td>
            <td class="td font-mono text-xs">{{ r.address }}</td>
            <td class="td text-slate-500">{{ r.detail || '-' }}</td>
          </tr>
          <tr v-if="!rows.length && !error"><td colspan="6" class="py-6 text-center text-sm text-slate-500">{{ t("audit.none") }}</td></tr>
        </tbody>
      </table>
    </div>
  </section>
</template>
