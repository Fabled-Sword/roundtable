import { defineStore } from "pinia";
import { ref } from "vue";
import { announcementsApi, type Announcement } from "../api/announcements";

// The service announcements live for this viewer right now. Same lifecycle as
// the rules store — refreshed on login and on the AppShell poll, cleared on
// logout — because both answer "what should the shell be showing me".
export const useAnnouncementsStore = defineStore("announcements", () => {
  const items = ref<Announcement[]>([]);
  const loaded = ref(false);

  async function refresh(): Promise<boolean> {
    try {
      const res = await announcementsApi.live();
      items.value = res.data.items;
      loaded.value = true;
      return true;
    } catch {
      // Transient: keep what we have rather than blanking the ribbon. A notice
      // that vanishes on one failed poll is worse than a slightly stale one —
      // the whole point is that it stays put until its window closes.
      return false;
    }
  }

  async function dismiss(id: string) {
    // Locally first. Dismiss is a gesture about the reader's own screen, and
    // making them watch a round trip to clear a banner they have finished with
    // is the one place latency is genuinely rude.
    items.value = items.value.filter((a) => a.id !== id);
    try {
      await announcementsApi.dismiss(id);
    } catch {
      // The server is the record; if this failed the ribbon returns on the next
      // refresh, which is the correct outcome — it was never dismissed.
    }
  }

  function clear() {
    items.value = [];
    loaded.value = false;
  }

  return { items, loaded, refresh, dismiss, clear };
});
