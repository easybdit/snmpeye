<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { store, refresh } from "./lib/store.js";
import { route, go, hash } from "./lib/router.js";
import { lang, setLang, t, languages } from "./lib/i18n.js";
import { clock } from "./lib/format.js";
import Setup from "./pages/Setup.vue";
import Overview from "./pages/Overview.vue";
import Device from "./pages/Device.vue";
import Host from "./pages/Host.vue";
import Devices from "./pages/Devices.vue";
import StatusPill from "./components/StatusPill.vue";

const REFRESH_MS = 30000;
let timer = null;
const ready = ref(false);

onMounted(async () => {
  document.documentElement.lang = lang.value;
  await refresh();
  ready.value = true;
  timer = setInterval(refresh, REFRESH_MS);
});
onUnmounted(() => clearInterval(timer));
// Fresh data whenever the person moves to another page (a new device or agent shows at once).
watch(hash, () => refresh());

const page = computed(() => {
  switch (route.value.page) {
    case "device": return Device;
    case "host": return Host;
    case "devices": return Devices;
    default: return Overview;
  }
});

const needsSetup = computed(() => !!(store.setup && store.setup.needs_setup));
const navActive = (name) => (route.value.page === name ? "bg-brand-soft text-brand dark:bg-brand-soft/20 font-semibold" : "text-slate-500 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-100");
const dbCheck = computed(() => (store.status && store.status.checks ? store.status.checks.find((c) => c.id === "database") : null));
const updated = computed(() => (store.updatedAt ? clock(store.updatedAt / 1000) : ""));
</script>

<template>
  <div class="min-h-screen">
    <header class="sticky top-0 z-10 border-b border-slate-200 bg-white/85 backdrop-blur dark:border-slate-800 dark:bg-slate-900/85">
      <div class="mx-auto flex max-w-6xl flex-wrap items-center gap-x-6 gap-y-2 px-4 py-3">
        <a href="#/" class="flex items-center gap-2.5 font-bold tracking-tight">
          <svg viewBox="0 0 32 32" class="h-7 w-7 text-brand" aria-hidden="true"><rect width="32" height="32" rx="8" fill="currentColor" opacity=".14" /><circle cx="16" cy="16" r="6.5" fill="none" stroke="currentColor" stroke-width="2.6" /><circle cx="16" cy="16" r="2" fill="currentColor" /></svg>
          SNMPeye
        </a>
        <nav v-if="!needsSetup && ready" class="flex gap-1 text-sm" aria-label="Main">
          <a href="#/" class="rounded-lg px-3 py-1.5 transition" :class="navActive('overview')">{{ t("nav.overview") }}</a>
          <a href="#/devices" class="rounded-lg px-3 py-1.5 transition" :class="navActive('devices')">{{ t("nav.devices") }}</a>
        </nav>
        <div class="ml-auto flex items-center gap-3 text-sm">
          <StatusPill v-if="store.error" :ok="false" :bad-text="t('status.unreachable', { error: store.error })" />
          <span v-else-if="updated" class="rounded-full bg-slate-100 px-3 py-1 text-xs text-slate-600 dark:bg-slate-800 dark:text-slate-300">{{ t("status.updated", { time: updated }) }}</span>
        </div>
      </div>
    </header>

    <main class="mx-auto max-w-6xl px-4 py-6 sm:py-8">
      <p v-if="!ready" class="py-20 text-center text-slate-500">{{ t("status.connecting") }}</p>
      <Setup v-else-if="needsSetup" />
      <component :is="page" v-else />
    </main>

    <footer class="mx-auto flex max-w-6xl flex-wrap items-center gap-x-5 gap-y-2 px-4 pb-10 text-xs text-slate-500 dark:text-slate-400">
      <span>{{ t("footer.api") }}: {{ t("footer.sameOrigin") }}</span>
      <span>{{ t("footer.refresh", { seconds: REFRESH_MS / 1000 }) }}</span>
      <span>{{ t("footer.timezone", { zone: Intl.DateTimeFormat().resolvedOptions().timeZone }) }}</span>
      <label class="ml-auto inline-flex items-center gap-2">
        {{ t("footer.language") }}
        <select :value="lang" class="rounded-md border border-slate-300 bg-white px-2 py-1 text-xs dark:border-slate-700 dark:bg-slate-900" @change="setLang($event.target.value)">
          <option v-for="(name, code) in languages" :key="code" :value="code">{{ name }}</option>
        </select>
      </label>
    </footer>
  </div>
</template>
