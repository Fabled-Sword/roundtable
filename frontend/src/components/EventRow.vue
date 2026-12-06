<template>
  <!-- One event in a day's list: its time (or "All day"), title, a mark when
       it repeats, where it is, and how many are going. Links to the event,
       at this occurrence when it is one of a series. -->
  <router-link
    :to="eventLink(event)"
    class="flex items-center gap-3 bg-iron border-hairline rounded-lg px-3 py-2 hover:bg-slate/40 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
  >
    <span class="text-ash text-xs w-16 shrink-0 tabular-nums">{{ event.all_day ? "All day" : timeLabel(event.starts_at) }}</span>
    <span class="min-w-0 flex-1">
      <span class="block text-parchment text-sm truncate">
        {{ event.title }}
        <span v-if="event.recurrence" class="text-ash" title="Repeating event">↻</span>
      </span>
      <span v-if="event.location" class="block text-ash text-xs truncate">{{ event.location }}</span>
    </span>
    <span v-if="event.rsvp_counts.going" class="text-ash text-xs shrink-0">{{ event.rsvp_counts.going }} going</span>
  </router-link>
</template>

<script setup lang="ts">
import type { EventSummary } from "../api/events";
import { timeLabel } from "../utils/eventTime";
import { eventLink } from "../utils/recurrence";

defineProps<{ event: EventSummary }>();
</script>
