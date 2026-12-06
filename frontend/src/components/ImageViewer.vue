<template>
  <Teleport to="body">
    <div
      v-if="src"
      class="fixed inset-0 z-50 flex items-center justify-center bg-scrim/90 p-4"
      role="dialog"
      aria-modal="true"
      :aria-label="alt || 'Image'"
      @click="close"
    >
      <!-- Fitted, never enlarged past its own pixels: a small picture blown up
           to fill a 4K viewport is worse than the small picture. -->
      <img
        :src="src"
        :alt="alt"
        class="max-h-full max-w-full object-contain"
        @click.stop
      />
      <button
        type="button"
        class="absolute right-4 top-4 rounded-full bg-iron/80 p-2 text-parchment hover:bg-iron focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        aria-label="Close"
        @click.stop="close"
      >
        <X :size="20" />
      </button>
    </div>
  </Teleport>
</template>

<script setup lang="ts">
// A picture at full size, over everything.
//
// The transcript caps how tall a picture may draw (see `.rt-body img` in
// theme.css) so one photo cannot own the whole channel — which means there has
// to be somewhere the whole thing can be seen, or the cap would just be
// cropping with extra steps. This is that somewhere.
//
// Teleported to <body> because the transcript is a scroll container with its own
// stacking context; rendered in place, a fixed overlay would be clipped by it.
import { onBeforeUnmount, watch } from "vue";
import { X } from "lucide-vue-next";
import { useImageViewer } from "../composables/useImageViewer";

// Mounted ONCE, in the shell. State comes from the module-level singleton so any
// message anywhere can open it without every message owning an overlay.
const { src, alt, close } = useImageViewer();

function onKey(e: KeyboardEvent) {
  if (e.key === "Escape") close();
}

// Bound only while open. A permanent listener on every message row in a long
// transcript is hundreds of handlers for a thing at most one of them is doing.
watch(
  src,
  (open) => {
    if (open) window.addEventListener("keydown", onKey);
    else window.removeEventListener("keydown", onKey);
  },
  { immediate: true },
);
onBeforeUnmount(() => window.removeEventListener("keydown", onKey));
</script>
