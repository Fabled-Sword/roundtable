<template>
  <!-- The right rail: you at the top, then where you can go, then who's here (or
       what room you're in). Search and alerts deliberately sit OUTSIDE it, in
       the content column's top-right corner — they act on the middle of the
       screen, not on this column, and putting them in here also trapped their
       dropdowns inside a scrolling box narrower than they are.
       Gone entirely below xl rather than hidden with CSS: AppShell renders the
       tools in a compact bar there, and a hidden-but-mounted rail would run a
       second copy of the search box and re-fetch the open room's links. -->
  <!-- No overflow on this column: the settings menu and search results hang out
       of it, and any overflow value here would clip them. -->
  <!-- One continuous rail, the mirror of the channel rail on the left: one
       surface down the window's edge with rules between its sections, rather
       than a stack of separate boxes floating in the gutter. The sections carry
       their own padding; the rail adds none. -->
  <aside
    v-if="isWide"
    class="flex w-[17.5rem] shrink-0 flex-col bg-iron border-l-hairline divide-y divide-pewter/40"
    aria-label="Tools and community"
  >
    <ShellIdentity :can-invite="canInvite" />

    <div class="shrink-0 p-2">
      <ShellDestinations />
    </div>

    <!-- The roster, on every route, so the community stays visible in the
         one place people actually are. A room sorts this list rather than
         replacing it: in this room, then elsewhere.

         The room's other half — pins, links, notify level, leaving — was never
         presence and doesn't need to be resident. RoomView opens it from the
         channel header. -->
    <MemberRail :room-id="roomId" />

    <!-- Last, and on every route, so the rules are visible in the place
         people are actually talking. -->
    <RulesRail />
  </aside>
</template>

<script setup lang="ts">
import { useIsWide } from "../composables/useMediaQuery";
import MemberRail from "./MemberRail.vue";
import RulesRail from "./RulesRail.vue";
import ShellDestinations from "./ShellDestinations.vue";
import ShellIdentity from "./ShellIdentity.vue";

// `roomId` is the whole context switch: set means "a conversation is open".
defineProps<{ canInvite?: boolean; roomId?: string | null }>();

const isWide = useIsWide();
</script>
