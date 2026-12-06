import { defineStore } from "pinia";
import { ref } from "vue";
import { api } from "../api/client";

// Who's online, derived from the server's heartbeat window. Seeded by
// GET /api/chat/presence and refreshed periodically (to age out the offline),
// with live "presence" realtime events applied for instant coming-online.
export const usePresenceStore = defineStore("presence", () => {
  const online = ref<Set<string>>(new Set());

  function isOnline(userId: string | null | undefined): boolean {
    return userId != null && online.value.has(userId);
  }

  async function refresh() {
    try {
      const res = await api.get<{ online: string[] }>("/api/chat/presence");
      online.value = new Set(res.data.online);
    } catch {
      // logged out / transient — keep the current set
    }
  }

  function markOnline(userId: string) {
    if (!online.value.has(userId)) {
      online.value = new Set(online.value).add(userId);
    }
  }

  function clear() {
    online.value = new Set();
  }

  return { online, isOnline, refresh, markOnline, clear };
});
