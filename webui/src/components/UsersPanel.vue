<script setup>
// Admins manage viewer and admin accounts here. The main "admin" account is managed by its password.
import { onMounted, ref } from "vue";
import { api, get } from "../lib/api.js";
import { t } from "../lib/i18n.js";

const users = ref([]);
const msg = ref({ kind: "", text: "" });
const form = ref({ username: "", role: "viewer", password: "" });

async function load() {
  try { users.value = await get("/api/v1/users"); } catch (err) { msg.value = { kind: "bad", text: err.message }; }
}

function say(kind, text) { msg.value = { kind, text }; }

async function create() {
  try {
    await api("POST", "/api/v1/users", { ...form.value });
    form.value = { username: "", role: "viewer", password: "" };
    say("ok", t("users.created"));
    await load();
  } catch (err) { say("bad", err.message); }
}

async function toggle(u) {
  try {
    await api("PUT", "/api/v1/users/" + encodeURIComponent(u.username), { disabled: !u.disabled });
    await load();
  } catch (err) { say("bad", err.message); }
}

async function remove(u) {
  if (!window.confirm(t("users.confirmDelete", { name: u.username }))) return;
  try {
    await api("DELETE", "/api/v1/users/" + encodeURIComponent(u.username));
    await load();
  } catch (err) { say("bad", err.message); }
}

onMounted(load);
</script>

<template>
  <section class="card space-y-4">
    <div>
      <h2 class="text-base font-semibold">{{ t("users.title") }}</h2>
      <p class="text-sm text-slate-500">{{ t("users.intro") }}</p>
    </div>
    <form class="grid gap-4 sm:grid-cols-4" autocomplete="off" @submit.prevent="create">
      <label><span class="label">{{ t("users.username") }}</span><input v-model="form.username" required pattern="[A-Za-z0-9][A-Za-z0-9._\-]{0,62}" class="input" /></label>
      <label><span class="label">{{ t("users.role") }}</span>
        <select v-model="form.role" class="input"><option value="viewer">{{ t("users.viewer") }}</option><option value="admin">{{ t("users.admin") }}</option></select>
      </label>
      <label><span class="label">{{ t("users.password") }}</span><input v-model="form.password" type="password" minlength="12" required autocomplete="new-password" class="input" /></label>
      <div class="flex items-end"><button type="submit" class="btn btn-primary w-full">{{ t("users.create") }}</button></div>
    </form>
    <p v-if="msg.text" class="rounded-xl px-4 py-3 text-sm" :class="msg.kind === 'ok' ? 'bg-emerald-50 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300' : 'bg-red-50 text-red-700 dark:bg-red-950 dark:text-red-300'">{{ msg.text }}</p>
    <div class="overflow-x-auto">
      <table class="w-full">
        <thead><tr><th class="th">{{ t("users.username") }}</th><th class="th">{{ t("users.role") }}</th><th class="th">{{ t("table.state") }}</th><th class="th"></th></tr></thead>
        <tbody>
          <tr v-for="u in users" :key="u.username">
            <td class="td font-semibold">{{ u.username }}</td><td class="td">{{ u.role }}</td>
            <td class="td">{{ u.disabled ? t("state.disabled") : t("state.enabled") }}</td>
            <td class="td text-right space-x-2">
              <button class="btn" @click="toggle(u)">{{ u.disabled ? t("users.enable") : t("users.disable") }}</button>
              <button class="btn btn-danger" @click="remove(u)">{{ t("form.delete") }}</button>
            </td>
          </tr>
          <tr v-if="!users.length"><td colspan="4" class="py-6 text-center text-sm text-slate-500">{{ t("users.none") }}</td></tr>
        </tbody>
      </table>
    </div>
  </section>
</template>
