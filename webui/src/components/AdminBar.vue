<script setup>
// Sign-in, recovery and sign-out. Shown on pages where changes are possible.
import { ref } from "vue";
import { api } from "../lib/api.js";
import { store, refresh } from "../lib/store.js";
import { t } from "../lib/i18n.js";

const password = ref("");
const username = ref("");
const msg = ref("");
const showRecover = ref(false);
const recover = ref({ code: "", password: "", confirm: "" });

async function signIn() {
  msg.value = "";
  try {
    await api("POST", "/api/v1/login", { password: password.value, username: username.value || "admin" });
    password.value = "";
    await refresh();
  } catch (err) {
    msg.value = err.status === 429 ? t("login.blocked") : t("login.wrong");
  }
}

async function resetWithCode() {
  msg.value = "";
  try {
    const r = await api("POST", "/api/v1/recover", { ...recover.value });
    store.recoveryCode = r.recovery_code;
    showRecover.value = false;
    recover.value = { code: "", password: "", confirm: "" };
    await refresh();
  } catch (err) {
    msg.value = err.status === 401 ? t("recover.wrong") : err.status === 429 ? t("login.blocked") : err.message;
  }
}

async function signOut() {
  await api("POST", "/api/v1/logout").catch(() => null);
  await refresh();
}
</script>

<template>
  <div class="card">
    <div v-if="store.signedIn" class="flex flex-wrap items-center gap-3">
      <span class="pill pill-ok">{{ t("login.signedIn") }}</span>
      <button class="btn" @click="signOut">{{ t("login.signOut") }}</button>
    </div>

    <form v-else-if="!showRecover" class="flex flex-wrap items-center gap-3" @submit.prevent="signIn">
      <span class="text-sm text-slate-600 dark:text-slate-300">{{ t("login.needed") }}</span>
      <input v-model="username" autocomplete="username" class="input max-w-[10rem]" :placeholder="t('login.username')" :aria-label="t('login.username')" />
      <input v-model="password" type="password" required autocomplete="current-password" class="input max-w-xs" :placeholder="t('login.password')" :aria-label="t('login.password')" />
      <button type="submit" class="btn btn-primary">{{ t("login.submit") }}</button>
      <button type="button" class="btn" @click="showRecover = true">{{ t("login.forgot") }}</button>
      <span v-if="msg" class="basis-full text-sm text-red-600 dark:text-red-400">{{ msg }}</span>
    </form>

    <form v-else class="grid gap-4 sm:grid-cols-3" @submit.prevent="resetWithCode">
      <div class="sm:col-span-3">
        <h3 class="text-base font-semibold">{{ t("recover.title") }}</h3>
        <p class="text-sm text-slate-500 dark:text-slate-400">{{ t("recover.text") }}</p>
      </div>
      <label><span class="label">{{ t("recover.code") }}</span><input v-model="recover.code" required autocomplete="off" class="input" placeholder="XXXXX-XXXXX-XXXXX-XXXXX" /></label>
      <label><span class="label">{{ t("wizard.password.label") }}</span><input v-model="recover.password" type="password" minlength="12" required autocomplete="new-password" class="input" /></label>
      <label><span class="label">{{ t("wizard.password.confirm") }}</span><input v-model="recover.confirm" type="password" minlength="12" required autocomplete="new-password" class="input" /></label>
      <div class="flex flex-wrap items-center gap-3 sm:col-span-3">
        <button type="submit" class="btn btn-primary">{{ t("recover.submit") }}</button>
        <button type="button" class="btn" @click="showRecover = false">{{ t("form.cancel") }}</button>
        <span v-if="msg" class="text-sm text-red-600 dark:text-red-400">{{ msg }}</span>
      </div>
    </form>
  </div>
</template>
