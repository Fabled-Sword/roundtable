<template>
  <AppShell />
  <!-- One picture viewer for the whole app. Mounted here rather than inside the
       message renderer, which would be one overlay per message. -->
  <ImageViewer />
</template>

<script setup lang="ts">
import { onMounted, watch } from "vue";
import AppShell from "./components/AppShell.vue";
import ImageViewer from "./components/ImageViewer.vue";
import { useConfigStore } from "./stores/config";
import { applyBrand } from "./utils/brand";

// Apply per-instance brand colors as soon as public config is known, and re-apply
// whenever it changes (e.g. after an admin saves + refreshes it) — live, no reload.
const configStore = useConfigStore();
watch(() => configStore.config, (c) => applyBrand(c), { immediate: true });
onMounted(() => {
  configStore.ensure();
});
</script>
