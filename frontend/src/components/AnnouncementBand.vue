<template>
  <div class="rounded-md border px-3 py-2" :class="TONE[announcement.importance].box" role="status">
    <div class="flex items-start gap-2.5">
      <!-- A glyph as well as a colour. Colour alone would be the only thing
           separating "we're upgrading on Sunday" from "the service is down",
           which fails anybody who cannot tell those two hues apart. -->
      <component
        :is="TONE[announcement.importance].icon"
        :size="16"
        class="shrink-0 mt-0.5"
        :class="TONE[announcement.importance].mark"
      />
      <div class="min-w-0 flex-1">
        <p class="text-sm text-parchment font-medium">{{ announcement.heading }}</p>
        <!-- Truncated by line-clamp, never by cutting the string: a resize must
             not be able to lose a word, and the rest is one click away rather
             than one navigation — reading the detail should not cost somebody
             their place. -->
        <p
          v-if="announcement.body"
          class="text-vellum text-xs whitespace-pre-wrap"
          :class="open ? '' : 'line-clamp-1'"
        >{{ announcement.body }}</p>
      </div>
      <button
        v-if="announcement.body"
        type="button"
        class="shrink-0 text-xs text-vellum hover:text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded px-1"
        :aria-expanded="open"
        @click="open = !open"
      >
        {{ open ? "Less" : "More" }}
      </button>
      <!-- Absent in the preview: there is nothing to dismiss, and a control that
           does nothing teaches the wrong thing about the one that does. -->
      <button
        v-if="!preview"
        type="button"
        class="shrink-0 text-xs text-ash hover:text-vellum focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded px-1"
        :aria-label="`Dismiss: ${announcement.heading}`"
        @click="emit('dismiss')"
      >
        Dismiss
      </button>
    </div>
  </div>
</template>

<script setup lang="ts">
// One announcement, drawn the one way. The ribbon renders these for real and the
// admin form renders one as a preview — the same component either way, because a
// preview that can drift from the thing it previews is worse than no preview.
import { ref } from "vue";
import { AlertTriangle, Info, OctagonAlert } from "lucide-vue-next";
import type { Announcement, Importance } from "../api/announcements";

const TONE: Record<Importance, { box: string; mark: string; icon: unknown }> = {
  critical: { box: "border-error/60 bg-error/10", mark: "text-error", icon: OctagonAlert },
  warning: { box: "border-secondary/60 bg-secondary/10", mark: "text-secondary", icon: AlertTriangle },
  info: { box: "border-accent/50 bg-accent/10", mark: "text-accent", icon: Info },
};

defineProps<{ announcement: Announcement; preview?: boolean }>();
const emit = defineEmits<{ dismiss: [] }>();

// Per-band and local: expanding one is a glance, not a preference, and it should
// not survive the notice being replaced by the next one.
const open = ref(false);
</script>
