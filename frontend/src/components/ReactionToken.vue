<template>
  <img
    v-if="custom"
    :src="custom.url"
    :alt="emoji"
    :title="custom.shortcode"
    class="inline-block align-middle object-contain"
    :class="size === 'md' ? 'w-5 h-5' : 'w-4 h-4'"
  />
  <span v-else>{{ emoji }}</span>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { useEmojiStore } from "../stores/emoji";

const props = withDefaults(defineProps<{ emoji: string; size?: "sm" | "md" }>(), { size: "sm" });
const store = useEmojiStore();
// A custom emoji renders as its image; everything else is a plain unicode glyph.
const custom = computed(() => store.resolve(props.emoji));
</script>
