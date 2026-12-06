<template>
  <!-- A member's avatar: their image, or their initial on a slate disc. One
       source of truth for the /media path resolution + initial fallback, used
       by every card, rail, and menu. Pass `online`
       to show a presence dot; the default slot allows corner badges. -->
  <span class="relative shrink-0 inline-flex" :class="box">
    <span
      class="w-full h-full rounded-full flex items-center justify-center overflow-hidden"
      :class="[text, ring, url ? 'bg-slate text-vellum' : '']"
      :style="url ? undefined : discStyle"
    >
      <img v-if="url" :src="url" :alt="name ?? ''" class="w-full h-full object-cover" />
      <span v-else>{{ initial }}</span>
    </span>
    <PresenceDot v-if="online !== undefined" :online="!!online" :size="dotSize" />
    <slot />
  </span>
</template>

<script setup lang="ts">
import { computed } from "vue";
import PresenceDot from "./PresenceDot.vue";
import { mediaUrl } from "../utils/media";

const props = withDefaults(
  defineProps<{
    name?: string | null;
    avatarPath?: string | null;
    box?: string; // Tailwind w-/h- size classes (literal, for JIT)
    text?: string; // initial font-size class
    ring?: string; // optional ring/border class on the disc
    online?: boolean; // omit = no presence dot
    dotSize?: "sm" | "md";
  }>(),
  { box: "w-9 h-9", text: "text-sm", ring: "", dotSize: "md" },
);

const url = computed(() => mediaUrl(props.avatarPath));
const initial = computed(() => (props.name || "?").trim().slice(0, 1).toUpperCase());

// Deterministic hue from the name so each member's initial disc is distinct
// (was a flat slate, so a roomful of initials looked identical). Fixed
// saturation/lightness keeps near-white text legible on every hue.
const discStyle = computed(() => {
  const s = props.name || "?";
  let hash = 0;
  for (let i = 0; i < s.length; i++) hash = (hash * 31 + s.charCodeAt(i)) >>> 0;
  return { backgroundColor: `hsl(${hash % 360} 48% 40%)`, color: "#f8fafc" };
});
</script>
