<template>
  <div v-if="shown.length" class="shrink-0 p-3">
    <p class="text-vellum text-[11px] font-medium uppercase tracking-wide mb-1.5">Community rules</p>
    <ul class="space-y-1.5">
      <li v-for="r in shown" :key="r.id">
        <button
          type="button"
          class="block w-full text-left rounded px-1 py-0.5 -mx-1 hover:bg-slate focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          @click="open = r"
        >
          <span class="block text-vellum text-xs truncate">{{ r.title }}</span>
          <!-- The rule itself, not just its name. A title alone ("Be kind")
               tells a member a rule exists without telling them what it asks,
               which is the half that matters when they're about to post. -->
          <span v-if="snippet(r)" class="block text-ash text-[11px] leading-snug line-clamp-2">
            {{ snippet(r) }}
          </span>
        </button>
      </li>
    </ul>
    <router-link
      to="/rules"
      class="inline-block text-accent text-[11px] mt-2 hover:opacity-80 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
    >
      All rules →
    </router-link>

    <RuleDialog v-if="open" :rule="open" @close="open = null" />
  </div>
</template>

<script setup lang="ts">
// The community's rules, where people are rather than on a page they have to
// remember to visit.
//
// Shows the moderators' highlighted rules when there are any — that toggle
// exists precisely so an admin can choose what belongs here — and falls back to
// the first few otherwise, so an instance that has never used the toggle still
// gets a rail worth reading instead of an empty space.
import { computed, ref } from "vue";
import { useRulesStore } from "../stores/rules";
import type { Rule } from "../api/rules";
import RuleDialog from "./RuleDialog.vue";

// Enough to be a reminder, few enough to stay a rail and not a page.
const FALLBACK_LIMIT = 4;

const rules = useRulesStore();
const open = ref<Rule | null>(null);

const shown = computed(() =>
  rules.highlighted.length ? rules.highlighted : rules.items.slice(0, FALLBACK_LIMIT),
);

// First line, or the opening of a long one. The dialog has the rest — this is
// the hook, not the text.
function snippet(rule: Rule): string {
  return (rule.body ?? "").trim().split("\n")[0] ?? "";
}
</script>
