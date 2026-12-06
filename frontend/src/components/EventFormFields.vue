<template>
  <!-- The when-and-where fields of an event, for both creating and editing
       one. A timed event takes a start and a duration, and shows when it will
       end; an all-day event takes a date and an optional last day. -->
  <div class="space-y-2">
    <label class="flex items-center gap-2 text-vellum text-sm">
      <input v-model="form.allDay" type="checkbox" class="accent-accent" /> All day
    </label>

    <div class="grid grid-cols-2 gap-2">
      <label class="text-vellum text-xs uppercase tracking-wide">
        {{ form.allDay ? "Date" : "Start date" }}
        <input v-model="form.startDate" type="date" required
          class="mt-1 w-full px-2 py-1 rounded bg-obsidian border border-pewter text-parchment text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-accent" />
      </label>
      <label v-if="!form.allDay" class="text-vellum text-xs uppercase tracking-wide">
        Start time
        <input v-model="form.startTime" type="time" required
          class="mt-1 w-full px-2 py-1 rounded bg-obsidian border border-pewter text-parchment text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-accent" />
      </label>
      <label v-else class="text-vellum text-xs uppercase tracking-wide">
        End date (optional)
        <input v-model="form.endDate" type="date" :min="form.startDate"
          class="mt-1 w-full px-2 py-1 rounded bg-obsidian border border-pewter text-parchment text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-accent" />
      </label>
    </div>

    <!-- Duration drives the end for timed events (end = start + duration). -->
    <div v-if="!form.allDay" class="flex items-end gap-2 flex-wrap">
      <label class="text-vellum text-xs uppercase tracking-wide">
        Duration
        <select v-model="form.durationSel"
          class="mt-1 block px-2 py-1 rounded bg-obsidian border border-pewter text-parchment text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
          <option v-for="d in DURATION_PRESETS" :key="d.minutes" :value="String(d.minutes)">{{ d.label }}</option>
          <option value="custom">Custom…</option>
        </select>
      </label>
      <template v-if="form.durationSel === 'custom'">
        <label class="text-vellum text-xs flex items-center gap-1">
          <input v-model.number="form.customH" type="number" min="0" max="24"
            class="w-14 px-2 py-1 rounded bg-obsidian border border-pewter text-parchment text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-accent" /> h
        </label>
        <label class="text-vellum text-xs flex items-center gap-1">
          <input v-model.number="form.customM" type="number" min="0" max="59" step="5"
            class="w-14 px-2 py-1 rounded bg-obsidian border border-pewter text-parchment text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-accent" /> m
        </label>
      </template>
      <span v-if="endPreview" class="text-ash text-xs pb-1.5">{{ endPreview }}</span>
    </div>

    <input v-model="form.location" type="text" maxlength="200" placeholder="Location (optional)"
      class="w-full px-2 py-1 rounded bg-obsidian border border-pewter text-parchment text-sm placeholder-ash focus:outline-none focus-visible:ring-2 focus-visible:ring-accent" />
    <textarea v-model="form.description" rows="2" maxlength="1000" placeholder="Details (optional)"
      class="w-full px-2 py-1 rounded bg-obsidian border border-pewter text-parchment text-sm placeholder-ash focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"></textarea>
  </div>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { type EventFormState, formEndPreview } from "../utils/eventForm";
import { DURATION_PRESETS } from "../utils/eventTime";

// The parent owns the form and reads it on submit; these fields write into it.
const props = defineProps<{ form: EventFormState }>();
const endPreview = computed(() => formEndPreview(props.form));
</script>
