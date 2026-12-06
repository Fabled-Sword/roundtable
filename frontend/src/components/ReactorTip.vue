<template>
  <!-- Above the chip, because a reaction row usually sits at the BOTTOM of the
       thing it belongs to, and a tooltip below it would hang over the next
       message. `pointer-events-none` so it can never eat the click on the chip
       it is describing. -->
  <span
    role="tooltip"
    class="pointer-events-none absolute bottom-full left-1/2 -translate-x-1/2 mb-1 z-40 w-max max-w-56 rounded-md border-hairline bg-iron px-2 py-1 text-xs text-vellum shadow-lg"
  >
    <span class="block">{{ label }}</span>
  </span>
</template>

<script setup lang="ts">
// The names behind a reaction chip.
//
// Shared by the chat row and the post bar: they draw their chips differently
// but this says the same thing in both, and two copies of a tooltip is how one
// of them ends up phrasing a list of three people differently from the other.
import { computed } from "vue";

const props = defineProps<{
  emoji: string;
  /** The names, or null while they are still being fetched. */
  names: string[] | null;
  /** How many the chip is claiming — used only until the names arrive. */
  count: number;
}>();

// Everyone, up to a point. A channel of forty people all putting 👍 on one
// message is a real thing, and a tooltip taller than the message it describes
// helps nobody — so it names a few and counts the rest, which is the answer
// somebody hovering actually wants ("is X in there?").
const MAX_NAMES = 8;

const label = computed(() => {
  const names = props.names;
  // Not "Loading…": the count is already on the chip, so the honest thing to
  // say while the names travel is the thing we already know.
  if (names === null) return `${props.count} reacted ${props.emoji}`;
  if (names.length === 0) return `Nobody, now`;
  if (names.length <= MAX_NAMES) return `${listed(names)} reacted ${props.emoji}`;
  const rest = names.length - MAX_NAMES;
  return `${listed(names.slice(0, MAX_NAMES))} and ${rest} more reacted ${props.emoji}`;
});

/** "Ana", "Ana and Boris", "Ana, Boris and Cleo" — the way a person would say it. */
function listed(names: string[]): string {
  if (names.length === 1) return names[0];
  return `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
}
</script>
