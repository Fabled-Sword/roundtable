<template>
  <div>
    <p class="px-4 pt-3 pb-1 text-[10px] uppercase tracking-wide text-ash">{{ label }}</p>
    <slot />
  </div>
</template>

<script setup lang="ts">
// A labelled group of results in the search palette.
defineProps<{ label: string }>();
</script>
