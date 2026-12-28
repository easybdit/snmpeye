<script setup>
import { computed, onMounted, ref, watch } from "vue";
import { api, get } from "../lib/api.js";
import { store, refresh } from "../lib/store.js";
import { route, go } from "../lib/router.js";
import { t } from "../lib/i18n.js";
import { localTime } from "../lib/format.js";
import AdminBar from "../components/AdminBar.vue";
import StatusPill from "../components/StatusPill.vue";
import DiscoveryPanel from "../components/DiscoveryPanel.vue";
import UsersPanel from "../components/UsersPanel.vue";
import PresetPanel from "../components/PresetPanel.vue";
import AuditPanel from "../components/AuditPanel.vue";

const BUILTIN = ["standard-router", "mikrotik", "linux-snmpd"];
const canWrite = computed(() => store.signedIn && store.role === "admin");;
const devices = ref([]);
const agents = ref([]);
const templates = ref([]);
const inventory = ref({ summary: {}, devices: [] });
const flash = ref({ kind: "", text: "" });
const busy = ref(false);

const blank = () => ({ name: "", host: "", port: 161, community: "", profile: "standard-router", timeout: 2, retries: 1, enabled: true });
const form = ref(blank());
const editing = ref(false);
const tplForm = ref({ name: "", description: "", metrics: "" });
const agentName = ref("");
const tplError = ref("");

const profileOptions = computed(() => ["", ...BUILTIN, ...templates.value.map((x) => x.name)]);
const current = computed(() => (route.value.name ? devices.value.find((d) => d.name === route.value.name) : null));
const creating = computed(() => !!route.value.creating);

function say(kind, text) { flash.value = { kind, text }; }

function errorText(err) {
  if (err.status === 401 || err.status === 403) return `${t("admin.refused")} (${err.message})`;
  return t("msg.error", { error: err.message });
}

async function load() {
  try { devices.value = await get("/api/v1/devices"); } catch (err) { say("bad", errorText(err)); }
  try { agents.value = await get("/api/v1/registered-agents"); } catch (_) { agents.value = []; }
  try { templates.value = await get("/api/v1/templates"); } catch (_) { templates.value = []; }
  try { inventory.value = await get("/api/v1/inventory"); } catch (_) { inventory.value = { summary: {}, devices: [] }; }
}

// Fill the form when a device is opened for editing.
function syncForm() {
  if (current.value) {
    editing.value = true;
    form.value = { ...current.value, community: "" };
  } else {
    editing.value = false;
    if (creating.value) form.value = blank();
  }
}

async function saveDevice() {
  if (!canWrite.value) return say("bad", t("admin.needToken"));
  busy.value = true;
  const body = { ...form.value, port: Number(form.value.port), timeout: Number(form.value.timeout), retries: Number(form.value.retries) };
  if (!body.community) delete body.community;
  const name = body.name; // keep it: reloading the list resets the form
  try {
    if (editing.value) await api("PUT", "/api/v1/devices/" + encodeURIComponent(name), body);
    else await api("POST", "/api/v1/devices", body);
    say("ok", t("msg.saved"));
    await load();
    go("#/devices/" + encodeURIComponent(name));
  } catch (err) {
    say("bad", errorText(err));
  } finally {
    busy.value = false;
  }
}

async function testDevice() {
  if (!canWrite.value) return say("bad", t("admin.needToken"));
  busy.value = true;
  try {
    const r = await api("POST", "/api/v1/devices/" + encodeURIComponent(form.value.name) + "/test");
    say(r.up ? "ok" : "bad", r.up ? t("msg.testOk", { n: r.samples }) : t("msg.testFail", { error: r.error }));
  } catch (err) {
    say("bad", errorText(err));
  } finally {
    busy.value = false;
  }
}

async function deleteDevice() {
  if (!canWrite.value) return say("bad", t("admin.needToken"));
  if (!window.confirm(t("confirm.delete", { name: form.value.name }))) return;
  try {
    await api("DELETE", "/api/v1/devices/" + encodeURIComponent(form.value.name));
    say("ok", t("msg.deleted"));
    await load();
    go("#/devices");
  } catch (err) {
    say("bad", errorText(err));
  }
}

async function createAgent() {
  try {
    const r = await api("POST", "/api/v1/registered-agents", { name: agentName.value });
    store.newAgentToken = { name: r.name, token: r.token };
    agentName.value = "";
    await load();
  } catch (err) {
    say("bad", errorText(err));
  }
}

async function removeAgent(name) {
  if (!window.confirm(t("agents.confirmDelete", { name }))) return;
  try {
    await api("DELETE", "/api/v1/registered-agents/" + encodeURIComponent(name));
    await load();
  } catch (err) {
    say("bad", errorText(err));
  }
}

async function createTemplate() {
  tplError.value = "";
  let metrics;
  try { metrics = JSON.parse(tplForm.value.metrics); } catch (_) { tplError.value = t("tpl.badJson"); return; }
  try {
    await api("POST", "/api/v1/templates", { name: tplForm.value.name, description: tplForm.value.description, metrics });
    tplForm.value = { name: "", description: "", metrics: "" };
    await load();
  } catch (err) {
    tplError.value = errorText(err);
  }
}

async function removeTemplate(name) {
  if (!window.confirm(t("tpl.confirmDelete", { name }))) return;
  try {
    await api("DELETE", "/api/v1/templates/" + encodeURIComponent(name));
    await load();
  } catch (err) {
    tplError.value = errorText(err);
  }
}

onMounted(load);
// Open the right form whenever the route or the device list changes.
watch([current, creating, devices], syncForm, { immediate: true });
</script>

<template>
  <div class="space-y-6">
    <AdminBar />

    <div v-if="store.recoveryCode" class="card border-amber-300 dark:border-amber-800">
      <h3 class="font-semibold">{{ t("recovery.title") }}</h3>
      <p class="mt-1 text-sm text-slate-600 dark:text-slate-300">{{ t("recovery.text") }}</p>
      <code class="mt-3 block break-all rounded-lg bg-slate-50 px-3 py-2 font-mono dark:bg-slate-950">{{ store.recoveryCode }}</code>
      <p class="mt-2 text-xs text-amber-700 dark:text-amber-300">{{ t("recovery.note") }}</p>
      <button class="btn btn-primary mt-3" @click="store.recoveryCode = null">{{ t("recovery.saved") }}</button>
    </div>

    <div class="flex flex-wrap items-center justify-between gap-3">
      <div>
        <h1 class="text-2xl font-bold tracking-tight">{{ t("devices.title") }}</h1>
        <p class="text-sm text-slate-500">{{ t("devices.intro") }}</p>
      </div>
      <a v-if="canWrite" href="#/devices/new" class="btn btn-primary">{{ t("devices.add") }}</a>
    </div>

    <p v-if="flash.text" class="rounded-xl px-4 py-3 text-sm" :class="flash.kind === 'ok' ? 'bg-emerald-50 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300' : 'bg-red-50 text-red-700 dark:bg-red-950 dark:text-red-300'">{{ flash.text }}</p>

    <section v-if="(creating || current) && canWrite" class="card">
      <h2 class="mb-4 text-base font-semibold">{{ t(editing ? 'devices.edit' : 'devices.add') }}</h2>
      <p v-if="!canWrite" class="mb-4 text-sm text-slate-500">{{ t('admin.needToken') }}</p>
      <form class="grid gap-4 sm:grid-cols-2 lg:grid-cols-3" autocomplete="off" @submit.prevent="saveDevice">
        <label><span class="label">{{ t("form.name") }}</span><input v-model="form.name" :readonly="editing" required pattern="[A-Za-z0-9][A-Za-z0-9._\-]{0,62}" class="input" /></label>
        <label><span class="label">{{ t("form.host") }}</span><input v-model="form.host" required placeholder="192.0.2.1" class="input" /></label>
        <label><span class="label">{{ t("form.port") }}</span><input v-model.number="form.port" type="number" min="1" max="65535" class="input" /></label>
        <label><span class="label">{{ t("form.community") }}</span><input v-model="form.community" type="password" :required="!editing" :placeholder="editing ? t('form.communityKeep') : ''" class="input" autocomplete="off" /></label>
        <label><span class="label">{{ t("form.profile") }}</span>
          <select v-model="form.profile" class="input"><option v-for="p in profileOptions" :key="p" :value="p">{{ p || '-' }}</option></select>
        </label>
        <label><span class="label">{{ t("form.timeout") }}</span><input v-model.number="form.timeout" type="number" step="0.5" min="0.5" max="30" class="input" /></label>
        <label><span class="label">{{ t("form.retries") }}</span><input v-model.number="form.retries" type="number" min="0" max="5" class="input" /></label>
        <label class="flex items-center gap-2 self-end text-sm"><input v-model="form.enabled" type="checkbox" /> {{ t("form.enabled") }}</label>
        <div class="flex flex-wrap items-center gap-2 sm:col-span-2 lg:col-span-3">
          <button type="submit" class="btn btn-primary" :disabled="busy">{{ t("form.save") }}</button>
          <template v-if="editing">
            <button type="button" class="btn" :disabled="busy" @click="testDevice">{{ t("form.test") }}</button>
            <button type="button" class="btn btn-danger" @click="deleteDevice">{{ t("form.delete") }}</button>
          </template>
          <a href="#/devices" class="ml-auto text-sm text-slate-500 hover:underline">{{ t("form.cancel") }}</a>
        </div>
      </form>
    </section>

    <section class="card space-y-4">
      <div class="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 class="text-base font-semibold">{{ t("inv.title") }}</h2>
          <p class="text-sm text-slate-500">{{ t("inv.intro") }}</p>
        </div>
        <a href="/api/v1/reports/devices.csv" class="btn" download>{{ t("inv.csv") }}</a>
      </div>
      <p class="text-sm text-slate-500">{{ t("inv.summary", { total: inventory.summary.total || 0, up: inventory.summary.up || 0, down: inventory.summary.down || 0, notPolled: inventory.summary.not_polled || 0 }) }}</p>
      <div class="overflow-x-auto">
        <table class="w-full">
          <thead><tr><th class="th">{{ t("table.target") }}</th><th class="th">{{ t("table.state") }}</th><th class="th">{{ t("inv.interfaces") }}</th><th class="th">{{ t("inv.cpu") }}</th><th class="th">{{ t("sla.title") }}</th></tr></thead>
          <tbody>
            <tr v-for="d in inventory.devices" :key="d.name">
              <td class="td font-semibold">{{ d.name }}</td>
              <td class="td"><StatusPill :ok="d.polled ? d.up : null" :ok-text="t('state.up')" :bad-text="d.polled ? t('state.down') : t('health.noPoll')" /></td>
              <td class="td">{{ d.interfaces }}</td>
              <td class="td">{{ d.cpu_percent == null ? '-' : d.cpu_percent.toFixed(1) + '%' }}</td>
              <td class="td">{{ d.availability_percent == null ? '-' : d.availability_percent.toFixed(2) + '%' }}</td>
            </tr>
            <tr v-if="!inventory.devices.length"><td colspan="5" class="py-6 text-center text-sm text-slate-500">{{ t("devices.none") }}</td></tr>
          </tbody>
        </table>
      </div>
    </section>

    <DiscoveryPanel v-if="canWrite" @added="load" />
    <PresetPanel v-if="canWrite" />
    <UsersPanel v-if="canWrite" />
    <AuditPanel v-if="canWrite" />

    <section class="card">
      <div class="overflow-x-auto">
        <table class="w-full">
          <thead><tr><th class="th">{{ t("table.target") }}</th><th class="th">{{ t("table.host") }}</th><th class="th">{{ t("table.profile") }}</th><th class="th">{{ t("table.state") }}</th></tr></thead>
          <tbody>
            <tr v-for="d in devices" :key="d.name" class="hover:bg-slate-50 dark:hover:bg-slate-800/50">
              <td class="td"><a :href="'#/devices/' + encodeURIComponent(d.name)" class="font-semibold text-brand hover:underline">{{ d.name }}</a></td>
              <td class="td">{{ d.host }}</td><td class="td">{{ d.profile || '-' }}</td>
              <td class="td"><StatusPill :ok="d.enabled" :ok-text="t('state.enabled')" :bad-text="t('state.disabled')" /></td>
            </tr>
            <tr v-if="!devices.length"><td colspan="4" class="py-8 text-center text-sm text-slate-500">{{ t("devices.none") }}</td></tr>
          </tbody>
        </table>
      </div>
    </section>

    <section class="card space-y-4">
      <div>
        <h2 class="text-base font-semibold">{{ t("agents.title") }}</h2>
        <p class="text-sm text-slate-500">{{ t("agents.intro") }}</p>
      </div>
      <div v-if="store.newAgentToken" class="space-y-2 rounded-xl border border-amber-300 bg-amber-50 p-4 dark:border-amber-800 dark:bg-amber-950/40">
        <p class="font-semibold">{{ t("agents.tokenTitle") }}: {{ store.newAgentToken.name }}</p>
        <code class="block break-all rounded-lg bg-white px-3 py-2 font-mono text-sm dark:bg-slate-900">{{ store.newAgentToken.token }}</code>
        <p class="text-xs text-amber-700 dark:text-amber-300">{{ t("agents.tokenNote") }}</p>
        <button class="btn btn-primary" @click="store.newAgentToken = null">{{ t("recovery.saved") }}</button>
      </div>
      <form v-if="canWrite" class="flex flex-wrap items-end gap-3" @submit.prevent="createAgent">
        <label class="min-w-[14rem] flex-1"><span class="label">{{ t("agents.name") }}</span><input v-model="agentName" required pattern="[A-Za-z0-9][A-Za-z0-9._\-]{0,62}" placeholder="web-1" class="input" /></label>
        <button type="submit" class="btn btn-primary">{{ t("agents.create") }}</button>
      </form>
      <p v-else class="text-sm text-slate-500">{{ t("agents.signInFirst") }}</p>
      <div class="overflow-x-auto">
        <table class="w-full">
          <thead><tr><th class="th">{{ t("table.host") }}</th><th class="th">{{ t("agents.created") }}</th><th class="th"></th></tr></thead>
          <tbody>
            <tr v-for="a in agents" :key="a.name"><td class="td font-semibold">{{ a.name }}</td><td class="td">{{ localTime(a.created_at) }}</td>
              <td class="td text-right"><button v-if="canWrite" class="btn btn-danger" @click="removeAgent(a.name)">{{ t("form.delete") }}</button></td></tr>
            <tr v-if="!agents.length"><td colspan="3" class="py-6 text-center text-sm text-slate-500">{{ t("agents.none") }}</td></tr>
          </tbody>
        </table>
      </div>
    </section>

    <section class="card space-y-4">
      <div>
        <h2 class="text-base font-semibold">{{ t("tpl.title") }}</h2>
        <p class="text-sm text-slate-500">{{ t("tpl.intro") }}</p>
      </div>
      <form v-if="canWrite" class="grid gap-4 sm:grid-cols-2" @submit.prevent="createTemplate">
        <label><span class="label">{{ t("tpl.name") }}</span><input v-model="tplForm.name" required pattern="[A-Za-z0-9][A-Za-z0-9._\-]{0,62}" class="input" /></label>
        <label><span class="label">{{ t("tpl.description") }}</span><input v-model="tplForm.description" maxlength="200" class="input" /></label>
        <label class="sm:col-span-2"><span class="label">{{ t("tpl.metrics") }}</span>
          <textarea v-model="tplForm.metrics" rows="6" required spellcheck="false" class="input font-mono text-xs" placeholder='[{"name":"sys_uptime_seconds","oid":"1.3.6.1.2.1.1.3.0","scale":0.01}]'></textarea>
        </label>
        <div class="sm:col-span-2 flex items-center gap-3">
          <button type="submit" class="btn btn-primary">{{ t("tpl.create") }}</button>
          <span v-if="tplError" class="text-sm text-red-600 dark:text-red-400">{{ tplError }}</span>
        </div>
      </form>
      <div class="overflow-x-auto">
        <table class="w-full">
          <thead><tr><th class="th">{{ t("tpl.name") }}</th><th class="th">{{ t("tpl.description") }}</th><th class="th">{{ t("tpl.count") }}</th><th class="th"></th></tr></thead>
          <tbody>
            <tr v-for="x in templates" :key="x.name"><td class="td font-semibold">{{ x.name }}</td><td class="td text-slate-500">{{ x.description || '-' }}</td><td class="td">{{ x.metrics.length }}</td>
              <td class="td text-right"><button v-if="canWrite" class="btn btn-danger" @click="removeTemplate(x.name)">{{ t("form.delete") }}</button></td></tr>
            <tr v-if="!templates.length"><td colspan="4" class="py-6 text-center text-sm text-slate-500">{{ t("tpl.none") }}</td></tr>
          </tbody>
        </table>
      </div>
    </section>
  </div>
</template>
