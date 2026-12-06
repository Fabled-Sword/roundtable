<template>
  <!-- The handle on a row of a list arranged by hand (useReorder). On a mouse
       it is a grip: press to arm the row for dragging, or focus it and use the
       arrow keys. On touch there is no drag and drop, and a grip that does
       nothing when tapped is worse than no control, so it is a pair of up and
       down buttons instead. Same reordering, two affordances. -->
  <template v-if="touch">
    <button
      type="button"
      class="shrink-0 p-1 rounded text-ash hover:text-parchment hover:bg-slate focus:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-30"
      :disabled="index === 0"
      :aria-label="`Move ${name} up`"
      @click="emit('move', -1)"
    >
      <ChevronUp :size="14" />
    </button>
    <button
      type="button"
      class="shrink-0 p-1 rounded text-ash hover:text-parchment hover:bg-slate focus:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-30"
      :disabled="index === count - 1"
      :aria-label="`Move ${name} down`"
      @click="emit('move', 1)"
    >
      <ChevronDown :size="14" />
    </button>
  </template>
  <button
    v-else
    type="button"
    class="shrink-0 p-1 rounded text-ash cursor-grab hover:text-parchment hover:bg-slate focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
    :aria-label="`Reorder ${name}, ${index + 1} of ${count}. Use the arrow keys.`"
    @mousedown="emit('arm')"
    @mouseup="emit('disarm')"
    @keydown="emit('keydown', $event)"
  >
    <GripVertical :size="14" />
  </button>
</template>

<script setup lang="ts">
import { ChevronDown, ChevronUp, GripVertical } from "lucide-vue-next";

defineProps<{
  /** What the row is called, for the buttons' labels. */
  name: string;
  /** The row's place in the list, from 0. */
  index: number;
  count: number;
  /** A coarse pointer: show up/down buttons instead of a grip. */
  touch: boolean;
}>();
const emit = defineEmits<{ move: [delta: number]; arm: []; disarm: []; keydown: [event: KeyboardEvent] }>();
</script>
