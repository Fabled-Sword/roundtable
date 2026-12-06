<template>
  <div class="page-container space-y-4">
    <div class="flex items-center justify-between gap-3">
      <h1 class="font-display text-2xl text-accent">Calendar</h1>
      <SegmentedToggle
        :model-value="view"
        :options="VIEWS"
        aria-label="Calendar view"
        @update:model-value="(v: string) => setView(v as CalView)"
      />
    </div>

    <MonthGrid v-if="view === 'month'" />
    <EventList v-else label="" />
  </div>
</template>

<script setup lang="ts">
import { ref } from "vue";
import EventList from "../components/EventList.vue";
import MonthGrid from "../components/MonthGrid.vue";
import SegmentedToggle from "../components/SegmentedToggle.vue";

type CalView = "agenda" | "month";
const VIEWS: { value: CalView; label: string }[] = [
  { value: "agenda", label: "Agenda" },
  { value: "month", label: "Month" },
];

// Remember the last-used view across visits.
const STORE_KEY = "rt.calendar.view";
const stored = localStorage.getItem(STORE_KEY);
const view = ref<CalView>(stored === "month" ? "month" : "agenda");

function setView(v: CalView) {
  view.value = v;
  localStorage.setItem(STORE_KEY, v);
}
</script>
