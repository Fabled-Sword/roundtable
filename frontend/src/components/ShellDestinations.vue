<template>
  <!-- Groups / Calendar / Rules. These swap the main column rather than
       navigating "away": nothing but settings leaves this interface. They sit under the tools in the right rail rather than pinned
       to the foot of the left one, where a long channel list left them stranded
       an inch of empty space below the conversation they belong beside. -->
  <nav class="flex flex-col gap-0.5" aria-label="Destinations">
    <router-link
      v-for="d in destinations"
      :key="d.to"
      :to="d.to"
      class="group relative w-full flex items-center gap-2 px-2 py-1.5 rounded-md text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
      :class="isActive(d) ? 'bg-slate text-parchment' : 'text-vellum hover:bg-slate hover:text-parchment'"
      :aria-current="isActive(d) ? 'page' : undefined"
      @click="emit('navigate')"
    >
      <!-- The active marker is a bar, not an outline: an outline here would read
           as a focus ring, which this app draws in the same accent. -->
      <span
        v-if="isActive(d)"
        class="absolute left-0 top-1.5 bottom-1.5 w-0.5 rounded-full bg-accent"
        aria-hidden="true"
      ></span>
      <component :is="d.icon" :size="16" class="shrink-0" />
      <span class="truncate">{{ d.label }}</span>
    </router-link>
  </nav>
</template>

<script setup lang="ts">
import { type Component } from "vue";
import { useRoute } from "vue-router";
import { CalendarDays, ScrollText, Users } from "lucide-vue-next";

const emit = defineEmits<{ navigate: [] }>();
const route = useRoute();

interface Destination {
  to: string;
  label: string;
  icon: Component;
  extra?: string[];
}
// `extra` keeps a destination lit on its detail pages (an event belongs to Calendar).
const destinations: Destination[] = [
  { to: "/groups", label: "Groups", icon: Users },
  { to: "/calendar", label: "Calendar", icon: CalendarDays, extra: ["/events"] },
  { to: "/rules", label: "Rules", icon: ScrollText },
];

function isActive(d: Destination): boolean {
  const p = route.path;
  const matches = (base: string) => p === base || p.startsWith(`${base}/`);
  return matches(d.to) || (d.extra ?? []).some(matches);
}
</script>
