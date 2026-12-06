<template>
  <!-- What a suspension answers, drawn the same way wherever it is read: on the
       exile screen by the member it happened to, in the appeals queue by whoever
       is reviewing it, and on a profile by a moderator checking another
       moderator's work.

       The empty state is not a fallback — it is the feature. A suspension that
       cites nothing is allowed, and its lack of a reason should be obvious,
       which it is only if every surface says so out
       loud rather than rendering nothing. -->
  <div class="rounded-md border border-pewter bg-obsidian p-3 space-y-1">
    <p class="text-ash text-xs">{{ cited ? "What this was about" : "Cited report" }}</p>

    <p v-if="!cited" class="text-vellum text-sm italic">{{ emptyLabel }}</p>

    <template v-else>
      <p class="text-xs text-vellum">
        Reported as <span class="text-parchment capitalize">{{ cited.category }}</span>
        <template v-if="cited.rule">
          · breaks <span class="text-parchment">{{ cited.rule.title }}</span>
        </template>
      </p>
      <EmojiHtml
        v-if="cited.excerpt"
        class="text-parchment text-sm break-words"
        :html="cited.excerpt"
      />
      <p v-else class="text-ash text-sm italic">That content is no longer available.</p>
      <p v-if="cited.removed" class="text-error text-xs">This content has been removed.</p>
    </template>
  </div>
</template>

<script setup lang="ts">
import type { SuspensionCitation } from "../api/reports";
import EmojiHtml from "./EmojiHtml.vue";

withDefaults(
  defineProps<{
    cited: SuspensionCitation | null;
    // Worded by the reader. A moderator wants "no report cited"; the person it
    // happened to is owed a sentence rather than a field name.
    emptyLabel?: string;
  }>(),
  { emptyLabel: "No report was cited." },
);
</script>
