<script setup>
// Scan an address range for SNMP devices. Admins only. Nothing is added until you click Add.
import { onUnmounted, ref } from "vue";
import { api, get } from "../lib/api.js";
import { store, refresh } from "../lib/store.js";
import { t } from "../lib/i18n.js";

const emit = defineEmits(["added"]);
const range = ref("");
const communitiesText = ref("");
const confirmed = ref(false);
const busy = ref(false);
const msg = ref({ kind: "", text: "" });
const job = ref(null);
const communities = ref([]);
let poll = null;

function say(kind, text) { msg.value = { kind, text }; }

function errorText(err) {
  if (err.status === 401 || err.status === 403) return `${t("admin.refused")} (${err.message})`;
  return err.message;
}

async function start() {
  say("", "");
  communities.value = communitiesText.value.split("\n").map((x) => x.trim()).filter(Boolean);
  busy.value = true;
  try {
    job.value = await api("POST", "/api/v1/discovery", {
      range: range.value, communities: communities.value, confirm: confirmed.value,
    });
    watch();
  } catch (err) {
    say("bad", errorText(err));
  } finally {
    busy.value = false;
  }
}

// Forget the communities once the scan has finished and the results are shown.
function forgetCommunities() {
  communitiesText.value = "";
  communities.value = [];
}

function watch() {
  clearInterval(poll);
  poll = setInterval(async () => {
    try {
      job.value = await get("/api/v1/discovery/" + job.value.id);
      if (job.value.finished) { clearInterval(poll); forgetCommunities(); }
    } catch (err) {
      clearInterval(poll);
      say("bad", errorText(err));
    }
  }, 1200);
}

async function add(f) {
  const community = communities.value[f.community_index] || "";
  const name = window.prompt(t("discover.nameFor", { host: f.host }), f.name);
  if (!name) return;
  try {
    await api("POST", "/api/v1/devices", {
      name, host: f.host, profile: f.profile, community, timeout: 2, retries: 1, enabled: true,
    });
    say("ok", t("discover.added", { name }));
    emit("added");
    await refresh();
  } catch (err) {
    say("bad", errorText(err));
  }
}

onUnmounted(() => clearInterval(poll));
</script>

<template>
  <section class="card space-y-4">
    <div>
      <h2 class="text-base font-semibold">{{ t("discover.title") }}</h2>
      <p class="text-sm text-slate-500">{{ t("discover.intro") }}</p>
    </div>

    <p v-if="!(store.signedIn && store.role === 'admin')" class="text-sm text-slate-500">{{ t("agents.signInFirst") }}</p>

    <form v-else class="grid gap-4 sm:grid-cols-2" @submit.prevent="start">
      <label><span class="label">{{ t("discover.range") }}</span>
        <input v-model="range" required placeholder="192.0.2.0/24  or  192.0.2.10-192.0.2.40" class="input" />
      </label>
      <label><span class="label">{{ t("discover.communities") }}</span>
        <textarea v-model="communitiesText" rows="2" required spellcheck="false" autocomplete="off" class="input font-mono text-sm" :placeholder="t('discover.communitiesHint')"></textarea>
      </label>
      <label class="flex items-start gap-2 text-sm sm:col-span-2">
        <input v-model="confirmed" type="checkbox" class="mt-1" required />
        <span>{{ t("discover.confirm") }}</span>
      </label>
      <div class="flex flex-wrap items-center gap-3 sm:col-span-2">
        <button type="submit" class="btn btn-primary" :disabled="busy || (job && !job.finished)">{{ t("discover.start") }}</button>
        <span v-if="job && !job.finished" class="text-sm text-slate-500">{{ t("discover.running", { done: job.done, total: job.total }) }}</span>
        <span v-if="job && job.finished" class="text-sm text-slate-500">{{ t("discover.done", { found: job.findings.length, total: job.total }) }}</span>
      </div>
    </form>

    <p v-if="msg.text" class="rounded-xl px-4 py-3 text-sm" :class="msg.kind === 'ok' ? 'bg-emerald-50 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300' : 'bg-red-50 text-red-700 dark:bg-red-950 dark:text-red-300'">{{ msg.text }}</p>

    <div v-if="job && job.findings.length" class="overflow-x-auto">
      <table class="w-full">
        <thead><tr><th class="th">{{ t("table.host") }}</th><th class="th">{{ t("discover.name") }}</th><th class="th">{{ t("discover.vendor") }}</th><th class="th">{{ t("table.profile") }}</th><th class="th"></th></tr></thead>
        <tbody>
          <tr v-for="f in job.findings" :key="f.host">
            <td class="td font-mono text-xs">{{ f.host }}</td><td class="td">{{ f.sys_name || f.name }}</td>
            <td class="td">{{ f.vendor || "-" }}</td><td class="td">{{ f.profile }}</td>
            <td class="td text-right"><button class="btn" @click="add(f)">{{ t("discover.add") }}</button></td>
          </tr>
        </tbody>
      </table>
    </div>
    <p v-else-if="job && job.finished" class="text-sm text-slate-500">{{ t("discover.none") }}</p>
  </section>
</template>
