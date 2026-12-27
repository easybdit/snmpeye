<script setup>
import { computed } from "vue";
const props = defineProps({ ok: { type: Boolean, default: null }, okText: String, badText: String });
const kind = computed(() => (props.ok === true ? "pill-ok" : props.ok === false ? "pill-bad" : "pill-idle"));
</script>

<template>
  <span class="pill" :class="kind">
    <span class="h-1.5 w-1.5 rounded-full bg-current" aria-hidden="true"></span>
    {{ ok === true ? okText : ok === false ? badText : badText }}
  </span>
</template>
