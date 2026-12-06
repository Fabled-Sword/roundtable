<template>
  <!-- `defer` because the target lives in the shell, which mounts this view
       (a router-view child) before it gets to its own later siblings. Vue 3.5
       resolves a deferred target after the current render tick, which is the
       supported answer to exactly this ordering. -->
  <Teleport defer :to="target">
    <div class="flex items-center gap-1">
      <slot />
      <!-- The seam, and the whole point of the divider: everything to the left
           belongs to where you are and will be gone on the next screen,
           everything to the right is always there. Drawn here rather than by
           the shell so it exists exactly when there is something to divide —
           a divider with nothing beside it reads as a button that failed to
           load. -->
      <span class="w-px h-5 mx-1 bg-pewter shrink-0" aria-hidden="true"></span>
    </div>
  </Teleport>
</template>

<script setup lang="ts">
// A view's own actions, rendered into the content column's chrome band instead
// of into the view. The band's right-hand end means one thing — what you can do
// from here — with search and alerts after the seam.
//
// What belongs here: verbs about the SCREEN (start a call, mark all read, make
// a group). What doesn't: controls owned by something drawn on the page (edit
// THIS profile, clear THIS filter), which read as orphaned once separated from
// what they act on. Those stay on the page, and nothing
// floats over them, so they need no clearance to do it.
//
// A view's IDENTITY goes to the band's other end — see ShellHeader. The
// Chat/Gallery switch went with the room's name rather than coming here: it
// says what you are LOOKING at, not what you can do.
//
// Two targets, not one with two homes: Teleport only re-resolves when `to`
// CHANGES, so a single id shared by the band and the compact bar would strand
// these buttons in a detached node the moment a resize crossed xl and swapped
// which bar exists. Distinct ids make the swap a `to` change, which Vue handles
// by moving the content.
import { computed } from "vue";
import { useIsWide } from "../composables/useMediaQuery";

const isWide = useIsWide();
const target = computed(() => (isWide.value ? "#shell-tools-wide" : "#shell-tools-compact"));
</script>
