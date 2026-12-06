import { defineStore } from "pinia";
import { computed, ref } from "vue";
import { rulesApi, type Rule } from "../api/rules";

// App-wide community-rules state: the ordered list (read on the /rules page and
// the right rail) plus the on-change ack flag that drives the resurface banner.
// Refreshed on the AppShell poll / login, cleared on logout.
export const useRulesStore = defineStore("rules", () => {
  const items = ref<Rule[]>([]);
  const version = ref(0);
  const needsAck = ref(false);
  const loaded = ref(false);

  // Subset shown in the right rail.
  const highlighted = computed(() => items.value.filter((r) => r.highlighted));

  async function refresh(): Promise<boolean> {
    try {
      const res = await rulesApi.list();
      items.value = res.data.items;
      version.value = res.data.version;
      needsAck.value = res.data.needs_ack;
      loaded.value = true;
      return true;
    } catch {
      // transient; keep the last known list rather than flashing empty
      return false;
    }
  }

  // Record that the viewer has seen the current version — stands the banner down.
  async function ack() {
    try {
      const res = await rulesApi.ack();
      version.value = res.data.version;
      needsAck.value = res.data.needs_ack;
    } catch {
      // transient — the banner simply reappears next load
    }
  }

  function clear() {
    items.value = [];
    version.value = 0;
    needsAck.value = false;
    loaded.value = false;
  }

  return { items, version, needsAck, highlighted, loaded, refresh, ack, clear };
});
