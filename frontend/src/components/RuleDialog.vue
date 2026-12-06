<template>
  <BaseModal :label="rule.title" :title="rule.title" @close="emit('close')">
    <!-- whitespace-pre-wrap: a rule's body is plain text with the author's own
         line breaks (community_rule.body — rich text was deferred), and
         collapsing them would run a numbered list into one paragraph. -->
    <div class="px-4 py-3 overflow-y-auto text-vellum text-sm whitespace-pre-wrap">
      <template v-if="rule.body.trim()">{{ rule.body }}</template>
      <span v-else class="text-ash italic">No further explanation given.</span>
    </div>
    <div class="shrink-0 px-4 py-3 border-t border-pewter flex justify-end">
      <router-link
        to="/rules"
        class="text-accent text-xs hover:opacity-80 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
        @click="emit('close')"
      >
        All rules →
      </router-link>
    </div>
  </BaseModal>
</template>

<script setup lang="ts">
// One rule, in full, over whatever the reader was doing. A rule is short enough
// that sending someone to another page to read it means they mostly won't — and
// the rail's snippet exists to prompt exactly this.
//
// The scrim, the panel and the Escape handling are BaseModal's now; this file
// had its own copies for about an hour before search and new-conversation made
// three, which is where a shared shell stopped being premature.
import type { Rule } from "../api/rules";
import BaseModal from "./BaseModal.vue";

defineProps<{ rule: Rule }>();
const emit = defineEmits<{ close: [] }>();
</script>
