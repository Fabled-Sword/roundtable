<template>
  <!-- Online indicator. Default: bottom-right of an avatar, with an iron ring that
       reads as a notch cut out of the avatar edge. `inline` mode drops the ring
       and positioning for use beside a name (e.g. a member list, no avatar). -->
  <span v-if="online" class="rounded-full bg-moss" :class="dotClass" aria-label="online"></span>
</template>

<script setup lang="ts">
import { computed } from "vue";

const props = withDefaults(
  defineProps<{ online: boolean; size?: "sm" | "md"; inline?: boolean }>(),
  { size: "md", inline: false },
);

// Literal class strings only — keeps Tailwind's JIT able to see every utility.
const dotClass = computed(() => {
  const sz = props.size === "sm" ? "w-2 h-2" : "w-2.5 h-2.5";
  if (props.inline) return `inline-block align-middle ${sz}`;
  const ring = props.size === "sm" ? "ring-1" : "ring-2";
  return `absolute bottom-0 right-0 ring-iron ${sz} ${ring}`;
});
</script>
