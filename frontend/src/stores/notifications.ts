import { defineStore } from "pinia";
import { ref } from "vue";
import { notificationsApi } from "../api/notifications";

export const useNotifications = defineStore("notifications", () => {
  const unread = ref(0);

  async function refresh() {
    try {
      const res = await notificationsApi.unreadCount();
      unread.value = res.data.count;
    } catch {
      // logged out / transient — leave the count as-is
    }
  }

  return { unread, refresh };
});
