<script setup>
// First-run wizard: check the database, create the admin password, show the recovery code, add a device.
import { computed, ref } from "vue";
import { api } from "../lib/api.js";
import { store, refresh } from "../lib/store.js";
import { t } from "../lib/i18n.js";
import { go } from "../lib/router.js";

const step = ref(0);
const password = ref("");
const confirm = ref("");
const show = ref(false);
const msg = ref("");
const busy = ref(false);

const dbOk = computed(() => {
  const c = store.status && store.status.checks ? store.status.checks.find((x) => x.id === "database") : null;
  return !!(c && c.ok === true);
});
const steps = ["wizard.step.welcome", "wizard.step.password", "wizard.step.done"];

function genPassword(length) {
  const chars = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789!@#$%^&*-_=+";
  const n = chars.length;
  const limit = Math.floor(0x100000000 / n) * n;
  const out = [];
  const buf = new Uint32Array(1);
  while (out.length < length) {
    crypto.getRandomValues(buf);
    if (buf[0] < limit) out.push(chars[buf[0] % n]);
  }
  return out.join("");
}

function generate() {
  const pw = genPassword(20);
  password.value = pw;
  confirm.value = pw;
  show.value = true;
}

async function create() {
  msg.value = "";
  if (password.value.length < 12) { msg.value = t("wizard.password.short"); return; }
  if (password.value !== confirm.value) { msg.value = t("wizard.password.mismatch"); return; }
  busy.value = true;
  try {
    const r = await api("POST", "/api/v1/setup", { password: password.value, confirm: confirm.value });
    store.recoveryCode = r.recovery_code;
    password.value = "";
    confirm.value = "";
    step.value = 2; // refresh happens only when the person has saved the code (see finish)
  } catch (err) {
    msg.value = err.message;
  } finally {
    busy.value = false;
  }
}

// Leave the wizard only after the recovery code is saved (or there is none to show).
async function finish(path) {
  store.recoveryCode = null;
  await refresh();
  go(path);
}

async function copy() {
  try { await navigator.clipboard.writeText(store.recoveryCode); } catch (_) { /* select manually */ }
}
</script>

<template>
  <div class="mx-auto max-w-xl">
    <div class="mb-6 flex items-center gap-3">
      <svg viewBox="0 0 32 32" class="h-10 w-10 text-brand" aria-hidden="true"><rect width="32" height="32" rx="8" fill="currentColor" opacity=".14" /><circle cx="16" cy="16" r="6.5" fill="none" stroke="currentColor" stroke-width="2.6" /><circle cx="16" cy="16" r="2" fill="currentColor" /></svg>
      <div>
        <p class="text-lg font-bold">SNMPeye</p>
        <p class="text-sm text-slate-500 dark:text-slate-400">{{ t("wizard.subtitle") }}</p>
      </div>
    </div>

    <section class="card">
      <p class="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-500">{{ t("wizard.progress", { n: Math.min(step + 1, 3), total: 3 }) }}</p>
      <ol class="mb-6 grid grid-cols-3 gap-2">
        <li v-for="(key, i) in steps" :key="key" class="flex min-w-0 items-center gap-2 text-xs sm:text-sm" :class="i === step ? 'font-semibold text-slate-900 dark:text-white' : i < step ? 'text-emerald-600 dark:text-emerald-400' : 'text-slate-400'">
          <span class="grid h-7 w-7 flex-none place-items-center rounded-full border-2 text-xs font-bold" :class="i === step ? 'border-brand bg-brand text-white' : i < step ? 'border-emerald-500 bg-emerald-50 text-emerald-600 dark:bg-emerald-950' : 'border-slate-300 dark:border-slate-700'">{{ i < step ? "✓" : i + 1 }}</span>
          <span class="truncate">{{ t(key) }}</span>
        </li>
      </ol>

      <!-- step 0: check -->
      <div v-if="step === 0">
        <template v-if="dbOk">
          <h2 class="text-xl font-bold">{{ t("wizard.welcome.title") }}</h2>
          <p class="mt-2 leading-relaxed text-slate-600 dark:text-slate-300">{{ t("wizard.welcome.text") }}</p>
          <button class="btn btn-primary mt-6 w-full" @click="step = 1">{{ t("wizard.start") }}</button>
        </template>
        <template v-else>
          <h2 class="text-xl font-bold">{{ t("wizard.dbMissing.title") }}</h2>
          <p class="mt-2 text-slate-600 dark:text-slate-300">{{ t("wizard.dbMissing.text") }}</p>
          <pre class="mt-4 overflow-x-auto rounded-xl border border-slate-200 bg-slate-50 p-4 font-mono text-sm dark:border-slate-800 dark:bg-slate-950">[server]
database = "/var/lib/snmpeye/snmpeye.db"</pre>
          <button class="btn mt-6 w-full" @click="refresh">{{ t("wizard.retry") }}</button>
        </template>
      </div>

      <!-- step 1: password -->
      <form v-else-if="step === 1" class="space-y-4" autocomplete="off" @submit.prevent="create">
        <div>
          <h2 class="text-xl font-bold">{{ t("wizard.password.title") }}</h2>
          <p class="mt-2 text-sm text-slate-600 dark:text-slate-300">{{ t("wizard.password.text") }}</p>
        </div>
        <label class="block"><span class="label">{{ t("wizard.password.label") }}</span>
          <input v-model="password" :type="show ? 'text' : 'password'" minlength="12" required autocomplete="new-password" class="input" />
        </label>
        <label class="block"><span class="label">{{ t("wizard.password.confirm") }}</span>
          <input v-model="confirm" :type="show ? 'text' : 'password'" minlength="12" required autocomplete="new-password" class="input" />
        </label>
        <div class="flex flex-wrap items-center gap-3">
          <button type="button" class="btn" @click="generate">{{ t("wizard.gen.button") }}</button>
          <label class="inline-flex items-center gap-2 text-sm text-slate-500"><input v-model="show" type="checkbox" /> {{ t("wizard.show") }}</label>
        </div>
        <p class="text-xs text-slate-500 dark:text-slate-400">{{ t("wizard.password.rule") }}</p>
        <p v-if="msg" class="text-sm text-red-600 dark:text-red-400">{{ msg }}</p>
        <button type="submit" class="btn btn-primary w-full" :disabled="busy">{{ t("wizard.password.create") }}</button>
      </form>

      <!-- step 2: done + recovery code -->
      <div v-else class="space-y-5">
        <div>
          <h2 class="text-xl font-bold">{{ t("wizard.done.title") }}</h2>
          <p class="mt-2 text-sm text-slate-600 dark:text-slate-300">{{ t("wizard.done.text") }}</p>
        </div>
        <div v-if="store.recoveryCode" class="space-y-3 rounded-xl border border-amber-300 bg-amber-50 p-4 dark:border-amber-800 dark:bg-amber-950/40">
          <h3 class="font-semibold">{{ t("recovery.title") }}</h3>
          <p class="text-sm text-slate-600 dark:text-slate-300">{{ t("recovery.text") }}</p>
          <code class="block break-all rounded-lg bg-white px-3 py-2 font-mono text-base dark:bg-slate-900">{{ store.recoveryCode }}</code>
          <p class="text-xs text-amber-700 dark:text-amber-300">{{ t("recovery.note") }}</p>
          <div class="flex flex-wrap gap-2">
            <button class="btn" @click="copy">{{ t("wizard.gen.copy") }}</button>
            <button class="btn btn-primary" @click="store.recoveryCode = null">{{ t("recovery.saved") }}</button>
          </div>
        </div>
        <div class="flex flex-col gap-2 sm:flex-row">
          <button class="btn btn-primary flex-1" :disabled="!!store.recoveryCode" @click="finish('#/devices/new')">{{ t("wizard.done.addDevice") }}</button>
          <button class="btn flex-1" :disabled="!!store.recoveryCode" @click="finish('#/')">{{ t("wizard.done.overview") }}</button>
        </div>
      </div>
    </section>
  </div>
</template>
