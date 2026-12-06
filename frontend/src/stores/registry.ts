import { ref } from "vue";

// Shared load-once lifecycle for the app-wide registry stores (roles, badges,
// emoji): each is fetched once on auth, refreshed when its source changes, and
// cleared on logout. Only the fetch + how the data maps onto store state differ,
// so they pass those in; the loaded/ensureLoaded/refresh/clear shape lives here.
// (The presence store is deliberately NOT built on this — it polls + applies live
// events rather than loading once.)
export function createRegistryStore<T>(opts: {
  fetch: () => Promise<T>;
  apply: (data: T) => void;
  reset: () => void;
}) {
  const loaded = ref(false);

  async function refresh() {
    try {
      opts.apply(await opts.fetch());
      loaded.value = true;
    } catch {
      // Non-fatal: keep whatever we already have.
    }
  }

  async function ensureLoaded() {
    if (!loaded.value) await refresh();
  }

  function clear() {
    opts.reset();
    loaded.value = false;
  }

  return { loaded, refresh, ensureLoaded, clear };
}
