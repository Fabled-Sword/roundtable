<template>
  <!-- Month calendar grid. Loads its own events for the visible range, so it
       reuses the same data shape as the agenda. Reused by the calendar page
       (community) and group views (a group's events) via the optional groupId. -->
  <div class="space-y-3">
    <!-- Month nav -->
    <div class="flex items-center justify-between gap-2">
      <h2 class="font-display text-lg text-parchment">{{ monthLabel(cursor.year, cursor.month) }}</h2>
      <div class="flex items-center gap-1">
        <button
          type="button"
          class="px-2 py-1 rounded text-vellum hover:bg-slate/40 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          aria-label="Previous month"
          @click="step(-1)"
        >‹</button>
        <button
          type="button"
          class="px-2 py-1 rounded text-vellum text-xs hover:bg-slate/40 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          @click="goToday"
        >Today</button>
        <button
          type="button"
          class="px-2 py-1 rounded text-vellum hover:bg-slate/40 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          aria-label="Next month"
          @click="step(1)"
        >›</button>
      </div>
    </div>

    <!-- Weekday header -->
    <div class="grid grid-cols-7">
      <span
        v-for="w in WEEKDAY_LABELS"
        :key="w"
        class="text-vellum text-[11px] font-medium uppercase tracking-wide text-center py-1"
      >{{ w }}</span>
    </div>

    <!-- Day grid -->
    <div class="grid grid-cols-7 gap-px bg-pewter border border-pewter rounded-lg overflow-hidden">
      <div
        v-for="cell in cells"
        :key="cell.key"
        role="button"
        tabindex="0"
        class="min-h-[5rem] bg-iron p-1 flex flex-col gap-0.5 cursor-pointer hover:bg-slate/30 focus:outline-none focus-visible:ring-1 focus-visible:ring-inset focus-visible:ring-accent"
        :class="[
          cell.inMonth ? '' : 'opacity-45',
          cell.key === selectedKey ? 'ring-1 ring-inset ring-accent bg-slate/30' : '',
        ]"
        @click="selectedKey = cell.key"
        @keydown.enter.prevent="selectedKey = cell.key"
        @keydown.space.prevent="selectedKey = cell.key"
      >
        <span
          class="text-xs tabular-nums self-end leading-none px-0.5"
          :class="cell.isToday
            ? 'text-oncolor bg-accent rounded-full w-4 h-4 flex items-center justify-center'
            : 'text-vellum'"
        >{{ cell.day }}</span>
        <span
          v-for="e in cell.events.slice(0, 3)"
          :key="`${e.id}:${e.occurrence_start ?? ''}`"
          class="block w-full truncate rounded px-1 py-px text-[10px] leading-tight bg-accent/15 text-parchment"
          :title="e.title"
        >{{ e.all_day ? "" : timeLabel(e.starts_at) + " " }}{{ e.title }}</span>
        <span v-if="cell.events.length > 3" class="text-ash text-[10px] px-1">
          +{{ cell.events.length - 3 }} more
        </span>
      </div>
    </div>

    <p v-if="loading" class="text-ash text-sm">Loading…</p>

    <!-- Selected day's events -->
    <div v-if="selectedKey" class="border-t border-pewter pt-3">
      <p class="text-vellum text-xs font-medium mb-1.5">{{ selectedDayLabel }}</p>
      <ul v-if="selectedEvents.length" class="space-y-1.5">
        <li v-for="e in selectedEvents" :key="`${e.id}:${e.occurrence_start ?? ''}`">
          <EventRow :event="e" />
        </li>
      </ul>
      <p v-else class="text-ash text-sm">No events this day.</p>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import { eventsApi, type EventSummary } from "../api/events";
import {
  WEEKDAY_LABELS,
  dayKeyOf,
  eventDayKey,
  fullDayLabel,
  gridRange,
  monthGridDays,
  monthLabel,
  timeLabel,
} from "../utils/eventTime";
import EventRow from "./EventRow.vue";

const props = defineProps<{ groupId?: string }>();

const today = new Date();
const cursor = reactive({ year: today.getFullYear(), month: today.getMonth() });
const selectedKey = ref<string | null>(dayKeyOf(today));
const events = ref<EventSummary[]>([]);
const loading = ref(true);

const todayKey = dayKeyOf(today);

// Bucket the loaded events by calendar day so each cell renders in O(1). The key
// is all-day-aware (all-day uses its UTC date so it lands on the intended day in
// any timezone); a multi-day all-day event is added to every day it spans.
const eventsByDay = computed(() => {
  const map = new Map<string, EventSummary[]>();
  const push = (key: string, e: EventSummary) => {
    if (!map.has(key)) map.set(key, []);
    map.get(key)!.push(e);
  };
  for (const e of events.value) {
    if (e.all_day && e.ends_at) {
      const start = new Date(e.starts_at);
      const end = new Date(e.ends_at);
      const d = new Date(Date.UTC(start.getUTCFullYear(), start.getUTCMonth(), start.getUTCDate()));
      const last = new Date(Date.UTC(end.getUTCFullYear(), end.getUTCMonth(), end.getUTCDate()));
      while (d <= last) {
        push(eventDayKey(d.toISOString(), true), e);
        d.setUTCDate(d.getUTCDate() + 1);
      }
    } else {
      push(eventDayKey(e.starts_at, e.all_day), e);
    }
  }
  return map;
});

interface Cell {
  key: string;
  day: number;
  inMonth: boolean;
  isToday: boolean;
  events: EventSummary[];
}

const cells = computed<Cell[]>(() =>
  monthGridDays(cursor.year, cursor.month).map((d) => {
    const key = dayKeyOf(d);
    return {
      key,
      day: d.getDate(),
      inMonth: d.getMonth() === cursor.month,
      isToday: key === todayKey,
      events: eventsByDay.value.get(key) ?? [],
    };
  }),
);

const selectedEvents = computed(() =>
  selectedKey.value ? eventsByDay.value.get(selectedKey.value) ?? [] : [],
);
const selectedDayLabel = computed(() => {
  if (!selectedKey.value) return "";
  const [y, m, d] = selectedKey.value.split("-").map(Number);
  return fullDayLabel(new Date(y, m - 1, d));
});

function step(delta: number) {
  const next = new Date(cursor.year, cursor.month + delta, 1);
  cursor.year = next.getFullYear();
  cursor.month = next.getMonth();
}
function goToday() {
  cursor.year = today.getFullYear();
  cursor.month = today.getMonth();
  selectedKey.value = todayKey;
}

async function load() {
  loading.value = true;
  try {
    const { from, to } = gridRange(cursor.year, cursor.month);
    const res = await eventsApi.list(props.groupId, { from, to });
    events.value = res.data.items;
  } catch {
    events.value = [];
  } finally {
    loading.value = false;
  }
}

onMounted(load);
watch([() => cursor.year, () => cursor.month, () => props.groupId], load);

// Let a parent refresh the grid after creating an event elsewhere.
defineExpose({ reload: load });
</script>
