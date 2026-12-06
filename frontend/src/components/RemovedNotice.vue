<template>
  <div class="rounded border border-pewter/60 bg-slate/20 p-2 space-y-1">
    <p class="text-ash text-xs italic flex items-center gap-1 flex-wrap">
      <span>Removed{{ byLabel }}</span>
      <span v-if="removedAt">· {{ relativeTime(removedAt) }}</span>
      <template v-if="canReview">
        <span>·</span>
        <!-- Collapsed by default even for the person who can restore it: they
             need to be ABLE to check what would come back, not to keep reading
             a thing that is supposed to be gone. -->
        <button
          type="button"
          class="underline hover:text-vellum focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
          @click="expanded = !expanded"
        >
          {{ expanded ? "hide content" : "show content" }}
        </button>
        <span>·</span>
        <button
          type="button"
          class="underline hover:text-vellum focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
          @click="emit('history')"
        >
          view history
        </button>
      </template>
      <template v-if="canRestore">
        <span>·</span>
        <button
          type="button"
          class="underline hover:text-vellum focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
          @click="emit('restore')"
        >
          restore
        </button>
      </template>
    </p>
    <div v-if="canReview && expanded">
      <slot />
    </div>
  </div>
</template>

<script setup lang="ts">
// Muted wrapper for removed content. Everyone sees the notice line; only a
// reviewer (author / moderator) gets the expand toggle, history, and restore —
// and the original body sits in the default slot, collapsed until asked for.
// The server redacts the body for non-reviewers anyway; `canReview` here just
// keeps dead controls off their screen.
//
// Kept out of the template on purpose: a comment before the root element
// makes this component multi-root, and Vue cannot auto-inherit fallthrough
// attributes onto a fragment — so a `class` from the call site is silently
// dropped. Several call sites pass one.
import { computed, ref } from "vue";
import type { Author } from "../api/posts";
import { relativeTime } from "../utils/time";

const props = withDefaults(
  defineProps<{
    removedBy?: Author | null;
    removedAt?: string | null;
    canRestore?: boolean;
    canReview?: boolean;
  }>(),
  // Default true so existing call sites (PostCard) keep their review affordances.
  { canReview: true },
);
const emit = defineEmits<{ history: []; restore: [] }>();

const expanded = ref(false);
const byLabel = computed(() => (props.removedBy ? ` by ${props.removedBy.display_name}` : ""));
</script>
