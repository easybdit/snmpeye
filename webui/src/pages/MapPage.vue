<script setup>
import { t } from "../lib/i18n.js";
import PageHeader from "../components/PageHeader.vue";
import TopologyMap from "../components/TopologyMap.vue";
</script>

<template>
  <div class="space-y-6">
    <PageHeader :title="t('nav.map')" :subtitle="t('map.intro')" />
    <TopologyMap editable />
  </div>
</template>
