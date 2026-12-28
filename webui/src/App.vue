<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { store, refresh } from "./lib/store.js";
import { route, go, hash } from "./lib/router.js";
import { lang, setLang, t, languages } from "./lib/i18n.js";
import { clock } from "./lib/format.js";
import { api } from "./lib/api.js";
import Login from "./pages/Login.vue";
import Setup from "./pages/Setup.vue";
import Overview from "./pages/Overview.vue";
import Device from "./pages/Device.vue";
import Host from "./pages/Host.vue";
import Devices from "./pages/Devices.vue";
import MapPage from "./pages/MapPage.vue";
import Reports from "./pages/Reports.vue";
import Events from "./pages/Events.vue";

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
    case "map": return MapPage;
    case "reports": return Reports;
    case "events": return Events;
    default: return Overview;
  }
});
const needsSetup = computed(() => !!(store.setup && store.setup.needs_setup));
// Stays open after a password reset until the new recovery code is saved.
const needsLogin = computed(() => store.loginRequired && (!store.signedIn || !!store.recoveryCode));
async function signOut() {
  await api("POST", "/api/v1/logout").catch(() => null);
  await refresh();
}
const updated = computed(() => (store.updatedAt ? clock(store.updatedAt / 1000) : ""));
const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;

const links = [
  { key: "overview", href: "#/", label: "nav.overview", icon: "M3 12l9-8 9 8v8a1 1 0 01-1 1h-5v-6H9v6H4a1 1 0 01-1-1z" },
  { key: "devices", href: "#/devices", label: "nav.devices", icon: "M4 6h16v8H4zM9 18h6M12 14v4" },
  { key: "map", href: "#/map", label: "nav.map", icon: "M6 6h.01M18 8h.01M12 18h.01M6 6l12 2M18 8l-6 10M6 6l6 12" },
  { key: "events", href: "#/events", label: "nav.events", icon: "M12 4a5 5 0 015 5v4l2 3H5l2-3V9a5 5 0 015-5zM10 19h4" },
  { key: "reports", href: "#/reports", label: "nav.reports", icon: "M5 20V10M12 20V4M19 20v-7" },
];
const linkClass = (key) => (route.value.page === key
  ? "bg-brand-soft text-brand dark:bg-brand/15 dark:text-brand-dark"
  : "text-slate-600 hover:bg-slate-100 hover:text-slate-900 dark:text-slate-300 dark:hover:bg-slate-800 dark:hover:text-white");
</script>

<template>
  <div class="min-h-screen bg-slate-50 dark:bg-slate-950">
    <p v-if="!ready" class="py-24 text-center text-slate-500">{{ t("status.connecting") }}</p>

    <!-- first run: the wizard on its own, no navigation -->
    <main v-else-if="needsSetup" class="mx-auto flex min-h-screen max-w-2xl items-center px-4 py-10">
      <div class="w-full"><Setup /></div>
    </main>

    <Login v-else-if="needsLogin" />

    <div v-else class="lg:flex">
      <!-- sidebar (desktop) -->
      <aside class="hidden lg:sticky lg:top-0 lg:flex lg:h-screen lg:w-64 lg:flex-none lg:flex-col lg:border-r lg:border-slate-200 lg:bg-white lg:px-4 lg:py-6 dark:lg:border-slate-800 dark:lg:bg-slate-900">
        <a href="#/" class="flex items-center gap-2.5 px-2 font-bold tracking-tight text-slate-900 dark:text-white">
          <svg viewBox="0 0 32 32" class="h-8 w-8 text-brand" aria-hidden="true"><path d="M16 2.5l11.8 6.8v13.4L16 29.5 4.2 22.7V9.3z" fill="currentColor" opacity=".16"/><path d="M16 2.5l11.8 6.8v13.4L16 29.5 4.2 22.7V9.3z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/><circle cx="16" cy="16" r="3" fill="currentColor"/></svg>
          <span class="text-lg tracking-wide">SNMPeye</span><span class="ml-auto h-2 w-2 animate-pulse rounded-full bg-brand" aria-hidden="true"></span>
        </a>
        <nav class="mt-8 space-y-1" aria-label="Main">
          <a v-for="l in links" :key="l.key" :href="l.href" class="flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition" :class="linkClass(l.key)">
            <svg viewBox="0 0 24 24" class="h-5 w-5 flex-none" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path :d="l.icon" /></svg>
            {{ t(l.label) }}
          </a>
        </nav>
        <div class="mt-auto space-y-3 px-2 text-xs text-slate-500 dark:text-slate-400">
          <svg viewBox="0 0 220 60" class="mt-2 w-full text-brand/50" aria-hidden="true"><g fill="none" stroke="currentColor" stroke-width="1.2"><path d="M4 30h40l8-8h30l8 8h40l8 8h60"/><path d="M52 22v-12h28"/><path d="M118 38v12h30"/></g><g fill="currentColor"><circle cx="4" cy="30" r="2"/><circle cx="52" cy="10" r="2"/><circle cx="148" cy="50" r="2"/><circle cx="216" cy="46" r="2.5"/></g></svg>
          <p>{{ t("status.updated", { time: updated || "-" }) }}</p>
          <p>{{ t("footer.timezone", { zone: tz }) }}</p>
          <label class="flex items-center justify-between gap-2">
            {{ t("footer.language") }}
            <select :value="lang" class="rounded-lg border border-slate-300 bg-white px-2 py-1 text-xs dark:border-slate-700 dark:bg-slate-900" @change="setLang($event.target.value)">
              <option v-for="(name, code) in languages" :key="code" :value="code">{{ name }}</option>
            </select>
          </label>
        </div>
      </aside>

      <div class="min-w-0 flex-1">
        <!-- top bar: mobile brand + tabs, error state -->
        <header class="sticky top-0 z-10 border-b border-slate-200 bg-white/90 px-4 py-3 backdrop-blur lg:px-8 dark:border-slate-800 dark:bg-slate-900/90">
          <div class="flex flex-wrap items-center gap-3">
            <a href="#/" class="flex items-center gap-2 font-bold text-slate-900 lg:hidden dark:text-white">
              <svg viewBox="0 0 32 32" class="h-7 w-7 text-brand" aria-hidden="true"><rect width="32" height="32" rx="9" fill="currentColor" opacity=".14" /><circle cx="16" cy="16" r="6.5" fill="none" stroke="currentColor" stroke-width="2.6" /><circle cx="16" cy="16" r="2" fill="currentColor" /></svg>
              SNMPeye
            </a>
            <nav class="order-last flex w-full gap-1 overflow-x-auto text-sm lg:hidden" aria-label="Main mobile">
              <a v-for="l in links" :key="l.key" :href="l.href" class="flex-none rounded-lg px-3 py-1.5" :class="linkClass(l.key)">{{ t(l.label) }}</a>
            </nav>
            <div class="ml-auto flex items-center gap-3 text-sm">
              <span v-if="store.error" class="pill pill-bad">{{ t("status.unreachable", { error: store.error }) }}</span>
              <span v-else-if="store.signedIn" class="pill pill-ok" :title="t('login.signedIn')"><span class="sm:hidden">{{ t("login.signedInShort") }}</span><span class="hidden sm:inline">{{ t("login.signedIn") }}</span></span>
              <span v-else class="pill pill-idle" :title="t('login.needed')"><span class="sm:hidden">{{ t("login.signInShort") }}</span><span class="hidden sm:inline">{{ t("login.needed") }}</span></span>
              <button v-if="store.loginRequired && store.signedIn" class="btn px-3 py-1.5" @click="signOut">{{ t("login.signOut") }}</button>
            </div>
          </div>
        </header>

        <main class="mx-auto max-w-7xl px-4 py-6 lg:px-8 lg:py-8">
          <component :is="page" />
        </main>
      </div>
    </div>
  </div>
</template>
