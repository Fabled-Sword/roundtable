<template>
  <!-- Repeat picker shared by the create form (EventList) and the manage form
       (EventView). Mutates the passed-in reactive RepeatSpec directly. -->
  <div class="space-y-2">
    <label class="block text-vellum text-xs uppercase tracking-wide">Repeats</label>
    <select
      v-model="spec.freq"
      class="w-full px-2 py-1 rounded bg-obsidian border border-pewter text-parchment text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
    >
      <option value="">Does not repeat</option>
      <option value="DAILY">Daily</option>
      <option value="WEEKLY">Weekly</option>
      <option value="MONTHLY">Monthly</option>
      <option value="YEARLY">Yearly</option>
    </select>

    <div v-if="spec.freq" class="space-y-2 pl-1 border-l-2 border-pewter">
      <label class="flex items-center gap-2 text-vellum text-sm pl-2">
        Every
        <input
          v-model.number="spec.interval"
          type="number"
          min="1"
          max="99"
          class="w-16 px-2 py-1 rounded bg-obsidian border border-pewter text-parchment text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        />
        {{ unitLabel }}
      </label>

      <fieldset class="space-y-1 pl-2">
        <legend class="text-vellum text-[11px] font-medium uppercase tracking-wide">Ends</legend>
        <label class="flex items-center gap-2 text-parchment text-sm">
          <input v-model="spec.end" type="radio" value="never" class="accent-accent" /> Never
        </label>
        <label class="flex items-center gap-2 text-parchment text-sm">
          <input v-model="spec.end" type="radio" value="until" class="accent-accent" /> On
          <input
            v-model="spec.until"
            type="date"
            :disabled="spec.end !== 'until'"
            class="px-2 py-1 rounded bg-obsidian border border-pewter text-parchment text-sm disabled:opacity-40 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          />
        </label>
        <label class="flex items-center gap-2 text-parchment text-sm">
          <input v-model="spec.end" type="radio" value="count" class="accent-accent" /> After
          <input
            v-model.number="spec.count"
            type="number"
            min="1"
            max="365"
            :disabled="spec.end !== 'count'"
            class="w-16 px-2 py-1 rounded bg-obsidian border border-pewter text-parchment text-sm disabled:opacity-40 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          />
          times
        </label>
      </fieldset>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from "vue";
import type { RepeatSpec } from "../utils/recurrence";

const props = defineProps<{ spec: RepeatSpec }>();

const UNITS: Record<string, string> = {
  DAILY: "day(s)",
  WEEKLY: "week(s)",
  MONTHLY: "month(s)",
  YEARLY: "year(s)",
};
const unitLabel = computed(() => UNITS[props.spec.freq] ?? "");
</script>
