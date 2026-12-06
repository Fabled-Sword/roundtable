<template>
  <div ref="root" class="relative">
    <button
      type="button"
      class="relative text-vellum hover:text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded p-1"
      :aria-expanded="open"
      aria-label="Notifications"
      @click="toggle"
    >
      <Bell :size="18" />
      <span
        v-if="store.unread > 0"
        class="absolute -top-1 -right-1 bg-accent text-oncolor text-[10px] rounded-full px-1 leading-tight"
      >
        {{ store.unread > 99 ? "99+" : store.unread }}
      </span>
    </button>

    <template v-if="open">
      <div
        class="absolute right-0 mt-2 w-80 max-h-[70vh] overflow-y-auto z-40 bg-iron border border-pewter rounded-lg shadow-lg text-sm"
      >
        <div class="flex items-center justify-between px-3 py-2 border-b border-pewter">
          <span class="text-parchment font-medium">Notifications</span>
          <button
            v-if="items.length"
            type="button"
            class="text-vellum text-xs hover:text-parchment"
            @click="markAllRead"
          >
            Mark all read
          </button>
        </div>

        <p v-if="loading && items.length === 0" class="text-ash text-xs px-3 py-3">Loading…</p>
        <p v-else-if="!loading && items.length === 0" class="text-ash text-xs px-3 py-3">Nothing yet.</p>

        <ul>
          <li v-for="n in items" :key="n.id">
            <button
              type="button"
              class="w-full text-left flex items-center gap-2 px-3 py-2 border-b border-pewter/50 hover:bg-slate focus:outline-none focus:bg-slate"
              :class="n.read ? '' : 'bg-slate/40'"
              @click="open_(n)"
            >
              <span class="w-1.5 h-1.5 rounded-full shrink-0" :class="n.read ? 'bg-transparent' : 'bg-accent'"></span>
              <span class="flex-1 min-w-0 text-parchment text-xs">
                <!-- No name in front of a whole sentence: it read "Someone You
                     earned a new badge". -->
                <span v-if="!isSelfContained(n.kind)" class="font-medium">{{ n.actor?.display_name ?? "Someone" }}</span>
                {{ notificationPhrase(n.kind) }}
                <!-- One truncated line: which badge, which level. Without it
                     the bell said something happened and not what. -->
                <span v-if="notificationDetail(n)" class="block text-vellum text-[11px] truncate">
                  {{ notificationDetail(n) }}
                </span>
              </span>
              <time class="text-ash text-[10px] shrink-0">{{ relativeTime(n.created_at) }}</time>
            </button>
          </li>
        </ul>

        <div class="flex items-center justify-between px-3 py-2 border-t border-pewter">
          <span></span>
          <router-link to="/notifications" class="text-accent text-xs hover:underline" @click="open = false">
            See all
          </router-link>
        </div>
      </div>
    </template>
  </div>
</template>

<script setup lang="ts">
import { ref, watch } from "vue";
import { useRouter } from "vue-router";
import { Bell } from "lucide-vue-next";
import { notificationsApi, type Notification } from "../api/notifications";
import { useNotifications } from "../stores/notifications";
import { isSelfContained, notificationDetail, notificationPhrase } from "../utils/notifications";
import { relativeTime } from "../utils/time";
import { useDismiss } from "../composables/useDismiss";

const router = useRouter();
const store = useNotifications();

const root = ref<HTMLElement | null>(null);
const open = ref(false);
const items = ref<Notification[]>([]);
const loading = ref(false);


function toggle() {
  open.value = !open.value;
}

// Press outside, focus leaving, or Escape — the click-catcher this replaces
// swallowed the press that dismissed it, so reaching anything else took two.
useDismiss(root, () => open.value, () => { open.value = false; });

async function load() {
  loading.value = true;
  try {
    const res = await notificationsApi.list();
    items.value = res.data.items;
  } finally {
    loading.value = false;
  }
}

async function markAllRead() {
  await notificationsApi.markRead();
  items.value = items.value.map((n) => ({ ...n, read: true }));
  await store.refresh();
}

async function open_(n: Notification) {
  if (!n.read) {
    await notificationsApi.markRead([n.id]);
    n.read = true;
    await store.refresh();
  }
  open.value = false;
  if (n.link) router.push(n.link);
}


// Refresh the list (and push state) each time the panel opens.
watch(open, async (isOpen) => {
  if (!isOpen) return;
  await load();
});
</script>
