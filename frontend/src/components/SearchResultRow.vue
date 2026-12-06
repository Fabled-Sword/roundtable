<template>
  <router-link
    :to="to"
    class="flex items-center gap-3 bg-iron border border-pewter rounded-lg p-3 hover:bg-slate"
  >
    <span
      class="w-9 h-9 rounded-full overflow-hidden bg-accent/15 text-accent-fg flex items-center justify-center shrink-0"
    >
      <img v-if="avatarUrl" :src="avatarUrl" :alt="title" class="w-full h-full object-cover" />
      <component :is="icon" v-else-if="icon" :size="18" />
      <span v-else class="text-sm font-medium">{{ initial ?? "?" }}</span>
    </span>
    <span class="min-w-0">
      <span class="block text-parchment text-sm truncate">{{ title }}</span>
      <span v-if="subtitle" class="block text-ash text-xs truncate">{{ subtitle }}</span>
    </span>
  </router-link>
</template>

<script setup lang="ts">
import type { Component } from "vue";

// One compact search-result row: an avatar (people) or a kind icon disc, a
// title, and an optional subtitle. Links to the result's full surface.
defineProps<{
  to: string;
  title: string;
  subtitle?: string | null;
  avatarUrl?: string | null;
  icon?: Component | null;
  initial?: string;
}>();
</script>
