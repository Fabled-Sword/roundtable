<template>
  <!-- Shown at the top of the feed when the community rules changed since the
       viewer last acknowledged them. Dismiss (or visiting /rules) acks. -->
  <div
    v-if="rules.needsAck"
    class="flex items-center gap-3 rounded-lg border border-accent/50 bg-accent/10 px-4 py-2.5"
    role="status"
  >
    <BellRing :size="16" class="text-accent shrink-0" />
    <p class="text-sm text-parchment min-w-0 flex-1">
      Our community rules were updated.
      <router-link to="/rules" class="text-accent underline hover:opacity-80 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded">
        Review them
      </router-link>
    </p>
    <button
      type="button"
      class="text-xs text-ash hover:text-vellum focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded px-1 shrink-0"
      @click="rules.ack()"
    >
      Dismiss
    </button>
  </div>
</template>

<script setup lang="ts">
import { BellRing } from "lucide-vue-next";
import { useRulesStore } from "../stores/rules";

const rules = useRulesStore();
</script>
