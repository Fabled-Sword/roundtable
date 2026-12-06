import { defineStore } from "pinia";
import { ref } from "vue";
import { badgesApi, type DisplayBadge } from "../api/badges";
import { createRegistryStore } from "./registry";

// App-wide registry of the ≤3 badges shown next to each member's name (pins, or
// 3-most-recent fallback). Loaded once on auth like the roles/emoji stores;
// refreshed after a member changes their pins or an admin awards a badge.
export const useBadgesStore = defineStore("badges", () => {
  const catalog = ref<Record<string, DisplayBadge>>({});
  const displays = ref<Record<string, string[]>>({});

  function badgesOf(userId: string | null | undefined): DisplayBadge[] {
    if (!userId) return [];
    return (displays.value[userId] ?? [])
      .map((id) => catalog.value[id])
      .filter((b): b is DisplayBadge => !!b);
  }

  const registry = createRegistryStore({
    fetch: () => badgesApi.display().then((res) => res.data),
    apply: (data: { badges: Record<string, DisplayBadge>; displays: Record<string, string[]> }) => {
      catalog.value = data.badges;
      displays.value = data.displays;
    },
    reset: () => {
      catalog.value = {};
      displays.value = {};
    },
  });

  return { catalog, displays, badgesOf, ...registry };
});
