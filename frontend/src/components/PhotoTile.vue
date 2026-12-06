<template>
  <!-- One square in a photo grid: a lazy thumbnail that opens the photo.
       Anything in the default slot sits over the corner of the tile (a marker
       like "hidden from your profile"). -->
  <button
    type="button"
    class="group relative block w-full aspect-square rounded-md overflow-hidden border border-pewter focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
    :aria-label="`Open ${description}`"
    @click="emit('open')"
  >
    <img
      :src="renditionUrl(photo, 320)"
      :alt="description"
      loading="lazy"
      class="w-full h-full object-cover transition-transform group-hover:scale-105"
    />
    <slot />
  </button>
</template>

<script setup lang="ts">
import { renditionUrl, type MediaAsset } from "../api/media";

defineProps<{
  photo: MediaAsset;
  /** What the picture shows, read aloud; the button says "Open" before it. */
  description: string;
}>();
const emit = defineEmits<{ open: [] }>();
</script>
