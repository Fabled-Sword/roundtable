<template>
  <!-- Only when somebody is actually sending a picture. A call where everyone
       is audio-only is the NORMAL case, not a degraded one, and space reserved
       for video would take the conversation's room every time. -->
  <div v-if="shared || tiles.length" class="px-3 pb-2 space-y-2">
    <!-- A shared screen gets the whole width, above the faces. It is the thing
         being looked at; a face is context for it. Giving both equal billing in
         one row makes the screen — the only one with detail that matters —
         exactly as small as a head. -->
    <div
      v-if="shared"
      class="relative overflow-hidden rounded-md bg-obsidian border-hairline"
    >
      <!-- `shared?.` even inside the v-if above: template narrowing does not
           reach into a ref callback, which is its own function body. -->
      <video
        :ref="(el) => bind(el as HTMLVideoElement | null, shared?.shareStream ?? null)"
        class="w-full max-h-72 object-contain"
        autoplay
        playsinline
      ></video>
      <span
        class="absolute inset-x-0 bottom-0 truncate bg-scrim/60 px-1.5 py-0.5 text-[11px] text-parchment"
      >
        {{ shared.name }}'s screen
      </span>
    </div>
    <div v-if="tiles.length" class="grid gap-2" :class="gridClass">
      <div
        v-for="tile in tiles"
        :key="tile.id"
        class="relative aspect-video overflow-hidden rounded-md bg-obsidian border-hairline"
      >
        <video
          :ref="(el) => bind(el as HTMLVideoElement | null, tile.videoStream)"
          class="h-full w-full object-cover"
          autoplay
          playsinline
          :muted="tile.isSelf"
        ></video>
        <!-- Your own picture, mirrored. Everyone expects to see themselves the
             way a mirror shows them; un-mirrored reads as wrong even though it
             is what others see. -->
        <span
          class="absolute inset-x-0 bottom-0 truncate bg-scrim/60 px-1.5 py-0.5 text-[11px] text-parchment"
        >
          {{ tile.isSelf ? "You" : tile.name }}
        </span>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from "vue";
import type { CallParticipant } from "../stores/voiceCall";

const props = defineProps<{ participants: CallParticipant[] }>();

const tiles = computed(() => props.participants.filter((p) => p.videoStream));
// At most one share per room, enforced server-side — so the first is the one.
const shared = computed(() => props.participants.find((p) => p.shareStream));

// Columns by count rather than a fixed grid: two people side by side beats two
// people in a four-slot frame with two holes in it.
const gridClass = computed(() => {
  const n = tiles.value.length;
  if (n <= 1) return "grid-cols-1";
  if (n <= 4) return "grid-cols-2";
  return "grid-cols-3";
});

/**
 * Attach a stream to its element.
 *
 * `srcObject` is a property, not an attribute, so it cannot be bound in the
 * template — this is the standard ref callback for it. Guarded on identity
 * because Vue re-runs ref callbacks on re-render, and reassigning the same
 * stream restarts playback (a visible flicker on every tile whenever anyone
 * starts speaking).
 */
function bind(el: HTMLVideoElement | null, stream: MediaStream | null): void {
  if (!el || !stream || el.srcObject === stream) return;
  el.srcObject = stream;
}
</script>

<style scoped>
/* Your own tile only. The others are shown as they are — mirroring someone
   else's picture would flip text they are holding up to the camera. */
video[muted] {
  transform: scaleX(-1);
}
</style>
