<template>
  <div class="page-container space-y-4">
    <!-- Push is a standing preference about this browser, not something you do
         to this screen, so it stays on the page rather than joining the shell's
         tools. Its label is also far too long for a bar shared with search and
         alerts on a phone. -->
    <div class="flex items-center justify-between gap-2">
      <h1 class="font-display text-2xl text-parchment">Notifications</h1>
      <!-- Push is set in Settings, where the account preference and this
           browser's subscription sit together. This button managed only the
           subscription, so somebody could "disable browser push" here and keep
           receiving it on their other laptop — which is the confusion 2921 was
           about. One place, both halves. -->
      <router-link
        to="/settings"
        class="text-vellum text-xs hover:text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded px-1"
      >
        Push settings
      </router-link>
    </div>

    <!-- Acts on the whole screen rather than on any one notification, which is
         what the chrome band's tools are for — see ShellContextTools. -->
    <ShellContextTools v-if="items.length">
      <button
        type="button"
        class="text-vellum text-xs hover:text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded px-1"
        @click="markAllRead"
      >
        Mark all read
      </button>
    </ShellContextTools>

    <p v-if="loading && items.length === 0" class="text-ash text-sm">Loading…</p>
    <p v-else-if="!loading && items.length === 0" class="text-ash text-sm">Nothing yet.</p>

    <ul class="space-y-1">
      <li v-for="n in items" :key="n.id">
        <button
          type="button"
          class="w-full text-left flex items-center gap-3 px-3 py-2 rounded-md border border-pewter hover:bg-slate focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          :class="n.read ? 'bg-iron' : 'bg-slate/40'"
          @click="open(n)"
        >
          <span class="w-2 h-2 rounded-full shrink-0" :class="n.read ? 'bg-transparent' : 'bg-accent'"></span>
          <span class="flex-1 min-w-0 text-sm text-parchment">
            <span v-if="!isSelfContained(n.kind)" class="font-medium">{{ n.actor?.display_name ?? "Someone" }}</span>
            {{ notificationPhrase(n.kind) }}
            <!-- The noun the phrase leaves out: which badge, which level, what a
                 role opened. -->
            <span v-if="notificationDetail(n)" class="block text-vellum text-xs mt-0.5">
              {{ notificationDetail(n) }}
            </span>
          </span>
          <time class="text-ash text-xs shrink-0" :datetime="n.created_at">{{ relativeTime(n.created_at) }}</time>
        </button>
      </li>
    </ul>

    <div v-if="nextCursor" class="flex justify-center pt-2">
      <BaseButton variant="ghost" :disabled="loading" @click="loadMore">Load more</BaseButton>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { notificationsApi, type Notification } from "../api/notifications";
import { useNotifications } from "../stores/notifications";
import { isSelfContained, notificationDetail, notificationPhrase } from "../utils/notifications";
import { relativeTime } from "../utils/time";
import BaseButton from "../components/BaseButton.vue";
import ShellContextTools from "../components/ShellContextTools.vue";

const router = useRouter();
const store = useNotifications();

const items = ref<Notification[]>([]);
const nextCursor = ref<string | null>(null);
const loading = ref(false);


async function loadMore() {
  if (loading.value) return;
  loading.value = true;
  try {
    const res = await notificationsApi.list(nextCursor.value ?? undefined);
    items.value.push(...res.data.items);
    nextCursor.value = res.data.next_cursor;
  } finally {
    loading.value = false;
  }
}

async function markAllRead() {
  await notificationsApi.markRead();
  items.value = items.value.map((n) => ({ ...n, read: true }));
  await store.refresh();
}

async function open(n: Notification) {
  if (!n.read) {
    await notificationsApi.markRead([n.id]);
    n.read = true;
    await store.refresh();
  }
  if (n.link) router.push(n.link);
}

onMounted(async () => {
  await loadMore();
});
</script>
