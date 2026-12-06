<template>
  <!-- The gold star: its own button, beside the reactions rather than in the
       quick row, because it is the one reaction you have a few of. The count
       is your hand, not the message's — the chip below says how many it has. -->
  <button
    v-if="store.enabled && !own"
    type="button"
    :disabled="busy || (!you && spent)"
    :aria-pressed="you"
    :aria-label="label"
    :title="label"
    class="inline-flex items-center gap-0.5 rounded focus:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-40 disabled:cursor-not-allowed"
    :class="[
      compact ? 'px-1 text-base leading-none' : 'px-1.5 py-0.5 rounded-full text-xs border',
      you
        ? 'border-bronze bg-bronze/15 text-bronze-fg'
        : compact
          ? 'hover:bg-slate'
          : 'border-transparent text-ash hover:bg-slate',
    ]"
    @click="emit('give')"
  >
    <span aria-hidden="true">{{ GOLD_STAR }}</span>
    <span v-if="store.hand" class="tabular-nums text-[9px] font-medium text-vellum">{{ store.hand.left }}</span>
  </button>
</template>

<script setup lang="ts">
import { computed, onMounted, watch } from "vue";
import { useGoldStarsStore } from "../stores/goldStars";
import { GOLD_STAR, handLine } from "../utils/goldStar";

const props = defineProps<{
  // You already gave this one a star — the button takes it back.
  you: boolean;
  // Your own words: no button at all, since a star there would mean nothing.
  own: boolean;
  busy?: boolean;
  // The hover toolbar's icon size rather than the inline pill.
  compact?: boolean;
}>();
const emit = defineEmits<{ give: [] }>();

const store = useGoldStarsStore();
const spent = computed(() => store.hand !== null && store.hand.left <= 0);
const label = computed(() => {
  if (props.you) return "Take back your gold star";
  return store.hand ? handLine(store.hand) : "Give a gold star";
});

// Asked once, by the first button drawn, and only on an instance with stars on.
onMounted(() => {
  if (store.enabled) void store.ensureLoaded();
});
watch(
  () => store.enabled,
  (on) => {
    if (on) void store.ensureLoaded();
  },
);
</script>
