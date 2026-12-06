<template>
  <!-- One reaction under a post or a message: the emoji, its count, pressed
       when it is yours, and the names of who reacted on hover or focus. Focus
       opens the names as well as hover, because they are the whole point of
       the chip for somebody who cannot hover at all. `relative` so the tooltip
       hangs off the chip it describes. -->
  <span
    class="relative inline-flex"
    @mouseenter="reactors.load(reaction.emoji)"
    @focusin="reactors.load(reaction.emoji)"
  >
    <!-- On your own post or message a gold star is something you were given,
         not a button you can press. -->
    <button
      type="button"
      :disabled="busy || (isGoldStar(reaction.emoji) && own)"
      :class="[
        'peer inline-flex items-center gap-1 px-1.5 py-0.5 rounded-full border text-xs transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-accent',
        chipTone(reaction.emoji, reaction.you),
      ]"
      :aria-pressed="reaction.you"
      @click="emit('toggle', reaction.emoji)"
    >
      <ReactionToken :emoji="reaction.emoji" /> <span class="tabular-nums">{{ reaction.count }}</span>
    </button>
    <ReactorTip
      class="hidden peer-hover:block peer-focus:block"
      :emoji="reaction.emoji"
      :names="reactors.names(reaction.emoji)"
      :count="reaction.count"
    />
  </span>
</template>

<script setup lang="ts">
import type { ReactionSummary } from "../api/posts";
import type { useReactors } from "../composables/useReactors";
import { chipTone, isGoldStar } from "../utils/goldStar";
import ReactionToken from "./ReactionToken.vue";
import ReactorTip from "./ReactorTip.vue";

defineProps<{
  reaction: ReactionSummary;
  /** The post's or message's useReactors, shared by all of its chips. */
  reactors: ReturnType<typeof useReactors>;
  busy: boolean;
  /** Whether the thing reacted to is the viewer's own. */
  own: boolean;
}>();
const emit = defineEmits<{ toggle: [emoji: string] }>();
</script>
