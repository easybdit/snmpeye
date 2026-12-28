<script setup>
// Full-page sign-in, shown when the server has require_login on. Also resets the password with the recovery code.
import { ref } from "vue";
import { api } from "../lib/api.js";
import { store, refresh } from "../lib/store.js";
import { lang, setLang, t, languages } from "../lib/i18n.js";

const username = ref("admin");
const password = ref("");
const show = ref(false);
const busy = ref(false);
const msg = ref("");
const recovering = ref(false);
const recover = ref({ code: "", password: "", confirm: "" });

function explain(err, wrong) {
  if (err.status === 401) return t(wrong);
  if (err.status === 429) return t("login.blocked");
  return err.status === 422 ? err.message : t("signin.failed");
}

async function run(work, wrong) {
  msg.value = "";
  busy.value = true;
  try {
    await work();
    await refresh();
  } catch (err) {
    msg.value = explain(err, wrong);
  } finally {
    busy.value = false;
  }
}

const signIn = () => run(async () => {
  await api("POST", "/api/v1/login", { username: username.value.trim() || "admin", password: password.value });
  password.value = "";
}, "signin.wrong");

const reset = () => run(async () => {
  const r = await api("POST", "/api/v1/recover", { ...recover.value });
  store.recoveryCode = r.recovery_code;
  recover.value = { code: "", password: "", confirm: "" };
}, "recover.wrong");

function toggleRecover(on) {
  recovering.value = on;
  msg.value = "";
}
</script>

<template>
  <div class="grid min-h-screen lg:grid-cols-[1.1fr_1fr]">
    <!-- brand side (desktop) -->
    <aside class="relative hidden flex-col justify-between overflow-hidden bg-slate-950 p-12 text-white lg:flex">
      <svg viewBox="0 0 640 640" preserveAspectRatio="xMidYMid slice" class="absolute inset-0 h-full w-full text-brand" aria-hidden="true">
        <g fill="none" stroke="currentColor" stroke-width="1.5" opacity=".35">
          <path d="M320 320L150 210M320 320l180-130M320 320l-120 170M320 320l150 150M150 210L40 250M150 210l-30-120M500 190l100-70M500 190l110 60M200 490L70 520M200 490l20 120M470 470l130 20M470 470l-20 130" />
          <circle cx="320" cy="320" r="70" /><circle cx="320" cy="320" r="120" opacity=".5" /><circle cx="320" cy="320" r="180" opacity=".25" />
        </g>
        <g fill="currentColor">
          <circle cx="320" cy="320" r="12" />
          <circle cx="150" cy="210" r="7" /><circle cx="500" cy="190" r="7" /><circle cx="200" cy="490" r="7" /><circle cx="470" cy="470" r="7" />
          <g opacity=".6"><circle cx="40" cy="250" r="4" /><circle cx="120" cy="90" r="4" /><circle cx="600" cy="120" r="4" /><circle cx="610" cy="250" r="4" /><circle cx="70" cy="520" r="4" /><circle cx="220" cy="610" r="4" /><circle cx="600" cy="490" r="4" /><circle cx="450" cy="600" r="4" /></g>
        </g>
      </svg>
      <div class="absolute inset-x-0 bottom-0 h-1/2 bg-gradient-to-t from-slate-950 via-slate-950 to-transparent" aria-hidden="true"></div>
      <p class="relative text-2xl font-bold tracking-wide">SNMPeye</p>
      <div class="relative max-w-md">
        <h2 class="text-3xl font-bold leading-tight">{{ t("signin.headline") }}</h2>
        <p class="mt-3 leading-relaxed text-slate-300">{{ t("signin.sub") }}</p>
      </div>
    </aside>

    <!-- form side -->
    <main class="flex flex-col bg-white px-6 py-6 dark:bg-slate-900">
      <div class="flex items-center justify-between lg:justify-end">
        <span class="text-lg font-bold tracking-wide lg:hidden">SNMPeye</span>
        <select :value="lang" :aria-label="t('footer.language')" class="rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-sm dark:border-slate-700 dark:bg-slate-900" @change="setLang($event.target.value)">
          <option v-for="(name, code) in languages" :key="code" :value="code">{{ name }}</option>
        </select>
      </div>

      <div class="mx-auto flex w-full max-w-sm flex-1 flex-col justify-center py-10">
        <!-- new recovery code, shown once after a reset -->
        <div v-if="store.recoveryCode" class="space-y-4">
          <h1 class="text-2xl font-bold">{{ t("recovery.title") }}</h1>
          <p class="text-sm text-slate-600 dark:text-slate-300">{{ t("recovery.text") }}</p>
          <code class="block break-all rounded-lg border border-amber-300 bg-amber-50 px-3 py-3 font-mono dark:border-amber-800 dark:bg-amber-950/40">{{ store.recoveryCode }}</code>
          <p class="text-xs text-amber-700 dark:text-amber-300">{{ t("recovery.note") }}</p>
          <button class="btn btn-primary w-full py-2.5" @click="store.recoveryCode = null">{{ t("signin.continue") }}</button>
        </div>

        <form v-else-if="!recovering" class="space-y-5" @submit.prevent="signIn">
          <div>
            <h1 class="text-2xl font-bold">{{ t("signin.title") }}</h1>
            <p class="mt-1 text-sm text-slate-500 dark:text-slate-400">{{ t("signin.text") }}</p>
          </div>
          <div>
            <label for="signin-user" class="mb-1.5 block text-sm font-medium">{{ t("signin.username") }}</label>
            <input id="signin-user" v-model="username" required autocomplete="username" autocapitalize="none" spellcheck="false" class="input py-2.5 text-base" />
          </div>
          <div>
            <label for="signin-pass" class="mb-1.5 block text-sm font-medium">{{ t("signin.password") }}</label>
            <div class="relative">
              <input id="signin-pass" v-model="password" :type="show ? 'text' : 'password'" required autofocus autocomplete="current-password" class="input py-2.5 pr-20 text-base" />
              <button type="button" class="absolute inset-y-0 right-0 px-3 text-sm font-medium text-slate-500 hover:text-slate-900 dark:text-slate-400 dark:hover:text-white" :aria-pressed="show" @click="show = !show">{{ show ? t("signin.hide") : t("signin.show") }}</button>
            </div>
          </div>
          <p v-if="msg" role="alert" class="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700 dark:bg-red-950 dark:text-red-300">{{ msg }}</p>
          <button type="submit" class="btn btn-primary w-full py-2.5 text-base" :disabled="busy">{{ busy ? t("signin.busy") : t("signin.title") }}</button>
          <button type="button" class="block w-full text-center text-sm text-slate-500 underline-offset-4 hover:underline dark:text-slate-400" @click="toggleRecover(true)">{{ t("login.forgot") }}</button>
        </form>

        <form v-else class="space-y-5" @submit.prevent="reset">
          <div>
            <h1 class="text-2xl font-bold">{{ t("recover.title") }}</h1>
            <p class="mt-1 text-sm text-slate-500 dark:text-slate-400">{{ t("recover.text") }}</p>
          </div>
          <label class="block"><span class="mb-1.5 block text-sm font-medium">{{ t("recover.code") }}</span><input v-model="recover.code" required autocomplete="off" class="input py-2.5 font-mono" placeholder="XXXXX-XXXXX-XXXXX-XXXXX" /></label>
          <label class="block"><span class="mb-1.5 block text-sm font-medium">{{ t("wizard.password.label") }}</span><input v-model="recover.password" type="password" minlength="12" required autocomplete="new-password" class="input py-2.5" /></label>
          <label class="block"><span class="mb-1.5 block text-sm font-medium">{{ t("wizard.password.confirm") }}</span><input v-model="recover.confirm" type="password" minlength="12" required autocomplete="new-password" class="input py-2.5" /></label>
          <p v-if="msg" role="alert" class="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700 dark:bg-red-950 dark:text-red-300">{{ msg }}</p>
          <button type="submit" class="btn btn-primary w-full py-2.5" :disabled="busy">{{ t("recover.submit") }}</button>
          <button type="button" class="block w-full text-center text-sm text-slate-500 underline-offset-4 hover:underline dark:text-slate-400" @click="toggleRecover(false)">{{ t("signin.back") }}</button>
        </form>
      </div>
    </main>
  </div>
</template>
