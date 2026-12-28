<script setup>
// One number on the dashboard: a label, the main value, a short detail and an accent colour.
defineProps({
  label: { type: String, required: true },
  value: { type: [String, Number], required: true },
  detail: { type: String, default: "" },
  tone: { type: String, default: "brand" }, // brand | ok | bad | warn | idle
});
const bar = {
  brand: "bg-brand",
  ok: "bg-emerald-500",
  bad: "bg-red-500",
  warn: "bg-amber-500",
  idle: "bg-slate-400",
};
</script>

<template>
  <div class="card-glow relative overflow-hidden rounded-2xl border border-slate-200 bg-white p-4 sm:p-5 shadow-sm transition hover:shadow-md dark:border-slate-800 dark:bg-slate-900">
    <span class="absolute inset-y-0 left-0 w-1" :class="bar[tone] || bar.brand" aria-hidden="true"></span>
    <p class="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">{{ label }}</p>
    <p class="readout mt-2 text-2xl sm:text-3xl font-bold tracking-tight text-slate-900 dark:text-white">{{ value }}</p>
    <p v-if="detail" class="mt-1 text-xs sm:text-sm text-slate-500 dark:text-slate-400">{{ detail }}</p>
  </div>
</template>
