<template>
  <!-- A conversation, rendered in the shell's main column. The channel sidebar
       and header stay put around it — opening a room is a content swap, not a
       navigation away. -->
  <div class="content-column h-full flex gap-3 overflow-hidden">
    <!-- No frame: the conversation sits on the page as the promoted cards'
         transcripts do. A bordered pane here made the column a box inside the
         rails' frame, the boxes-in-boxes look that reads as busy. -->
    <section class="flex-1 flex flex-col min-w-0 overflow-hidden">
      <template v-if="activeRoom && roomId">
        <!-- The room's identity heads the COLUMN, in the shell's band, not the
             pane, so the pane below can start with the conversation.

             The Chat/Gallery switch is NOT here — see ShellContextTools
             below for why it moved to the band's fixed end. -->
        <ShellHeader>
          <span class="w-7 h-7 shrink-0 rounded-full overflow-hidden flex items-center justify-center bg-accent/15 text-accent-fg">
            <img v-if="activeRoomAvatar" :src="activeRoomAvatar" :alt="roomTitle(activeRoom)" class="w-full h-full object-cover" />
            <Hash v-else-if="activeRoom.kind === 'standing'" :size="14" />
            <span v-else class="text-xs font-medium">{{ activeRoomInitial }}</span>
          </span>
          <h3 class="text-parchment font-medium truncate">{{ roomTitle(activeRoom) }}</h3>
        </ShellHeader>

        <!-- What this channel offers, in the chrome band beside search and
             alerts: they are things you DO here, and they read better as
             "what's available now" than as decoration on the room's name.
             Unguarded: room info is always offered, so the band always has
             something behind its divider. -->
        <ShellContextTools>
          <!-- Chat and Gallery are two views of one room, so this swaps content
               rather than navigating. Every channel has both, main space
               included — one consistent rule.

               Not beside the room's NAME: a control anchored to the end of a
               variable-length title moves every time you change channel, so
               you would have to find it before you could use it. Anchored to
               the band's fixed end it stays put. -->
          <SegmentedToggle
            :model-value="tab"
            :options="TABS"
            aria-label="Channel view"
            dense
            @update:model-value="(v: string) => (tab = v as Tab)"
          />
          <button
            v-if="canCall"
            type="button"
            class="shrink-0 flex items-center gap-1 rounded-full border-hairline text-vellum hover:text-parchment hover:border-accent/60 text-xs px-2.5 py-1 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            title="Start a voice call in this channel"
            @click="startCall(roomId)"
          >
            <Headphones :size="14" /> Call
          </button>
          <!-- At every width: the rail keeps the community roster, and the
               room's own settings are something you open when you want
               them. -->
          <button
            type="button"
            class="shrink-0 text-vellum hover:text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded p-1"
            :aria-expanded="infoOpen"
            :title="infoOpen ? 'Close room info' : 'Room info'"
            @click="infoOpen = !infoOpen"
          >
            <Info :size="16" />
          </button>
        </ShellContextTools>
        <template v-if="tab === 'chat'">
          <ChannelCallBar :room-id="roomId" :can-moderate="canModerateCall" />
          <!-- Auto-nomination: the engine offers a lively stretch, a human names
               it. Sits above the conversation so it reads as context, not as a
               message in the room. -->
          <RoomNomination :room-id="roomId" />
          <ChatConversation ref="conv" :room-id="roomId" show-seen @sent="noteSent()" />
        </template>
        <RoomGallery v-else :room-id="roomId" />
      </template>

      <!-- Room genuinely missing (bad link, or you left it). -->
      <div v-else-if="!loading" class="flex-1 flex flex-col items-center justify-center text-center px-6">
        <div class="w-12 h-12 rounded-full bg-slate border-hairline flex items-center justify-center text-accent mb-3">
          <MessageSquare :size="22" />
        </div>
        <p class="text-parchment text-sm font-medium">That conversation isn’t available</p>
        <p class="text-ash text-xs mt-1">You may have left it, or the link is out of date.</p>
        <router-link
          to="/"
          class="mt-3 text-accent text-xs hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
        >Back to Promoted</router-link>
      </div>
      <div v-else class="flex-1 flex items-center justify-center">
        <p class="text-ash text-sm">Loading…</p>
      </div>
    </section>

    <!-- The room's pins, links and settings, on demand. Overlaid rather than
         docked: what it covers while it's open is the roster, and the point of
         2927 is that the roster is there when you close it again. -->
    <RoomInfoPanel
      v-if="activeRoom && infoOpen"
      :room-id="roomId"
      dismissible
      class="fixed right-3 top-[4.25rem] bottom-3 w-64 z-40 shadow-2xl"
      @close="infoOpen = false"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, inject, nextTick, onMounted, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { Hash, Headphones, Info, MessageSquare } from "lucide-vue-next";
import { CHAT_KEY, type ChatApi } from "../composables/useChat";
import { useViewingRoom } from "../composables/useViewingRoom";
import ChatConversation from "../components/ChatConversation.vue";
import ChannelCallBar from "../components/ChannelCallBar.vue";
import RoomGallery from "../components/RoomGallery.vue";
import RoomInfoPanel from "../components/RoomInfoPanel.vue";
import RoomNomination from "../components/RoomNomination.vue";
import SegmentedToggle from "../components/SegmentedToggle.vue";
import ShellContextTools from "../components/ShellContextTools.vue";
import ShellHeader from "../components/ShellHeader.vue";
import { useSessionStore } from "../stores/session";
import { useConfigStore } from "../stores/config";
import { isCallActive, joinCall } from "../stores/voiceCall";

const route = useRoute();
const sessionStore = useSessionStore();
const configStore = useConfigStore();
const voiceEnabled = computed(() => configStore.config?.voice_enabled === true);

// The app-wide chat instance from AppShell — the sidebar reads the same one, so
// unread counts and room state stay in lockstep with what's on screen.
const chat = inject(CHAT_KEY) as ChatApi;
const { selfId, rooms, activeRoom, roomTitle, selectRoom, noteSent } = chat;

// The room is addressed by the URL now, so a conversation is linkable + back/
// forward works; `loading` distinguishes "still fetching rooms" from "no match".
const roomId = computed(() => String(route.params.id ?? ""));
// Say so, so the server can tell the difference between a notification worth
// interrupting somebody with and one about something they are looking at.
useViewingRoom(roomId);
const loading = ref(true);
const infoOpen = ref(false);
// Offer a call only where there isn't one already — a live call puts its own
// bar under the header, which is where you join it from.
const canCall = computed(() => voiceEnabled.value && !isCallActive(roomId.value));

type Tab = "chat" | "gallery";
const TABS = [
  { value: "chat", label: "Chat" },
  { value: "gallery", label: "Gallery" },
];
const tab = ref<Tab>("chat");

const conv = ref<{
  focus: () => void;
  scrollToBottom: () => void;
  scrollToStart: () => void;
  // offerReturn: false when the jump IS the arrival — see ChatConversation.
  jumpTo: (id: string, offerReturn?: boolean) => void;
} | null>(null);

const activeOther = computed(() => activeRoom.value?.members.find((m) => m.id !== selfId.value));
// Server enforces this identically; it only decides whether kick/mute render.
const canModerateCall = computed(
  () => sessionStore.user?.is_admin === true || activeRoom.value?.role === "admin",
);
const activeRoomAvatar = computed(() => {
  const r = activeRoom.value;
  if (!r || r.kind === "standing") return null;
  const p = activeOther.value?.avatar_path;
  if (!p) return null;
  return p.startsWith("/") ? p : `/media/${p}`;
});
const activeRoomInitial = computed(() => (activeOther.value?.display_name ?? "?").trim().slice(0, 1).toUpperCase());

function startCall(id: string) {
  if (!sessionStore.user) return;
  joinCall(id, {
    id: sessionStore.user.id,
    name: sessionStore.user.display_name,
    avatarPath: sessionStore.user.avatar_path,
  });
}

// This view is only the conversation, like every other view is only its own
// content. The room's members are in the shell rail's roster, sectioned rather
// than in place of it; its pins, links and settings are in
// RoomInfoPanel, opened from the header above.

// Open whatever room the URL names. AppShell has already kicked off loadRooms();
// awaiting it here keeps a cold deep-link from rendering the "not available"
// state before the room list has arrived.
async function openFromRoute() {
  const id = roomId.value;
  loading.value = true;
  infoOpen.value = false;
  try {
    if (!id) return;
    // AppShell loads the room list app-wide; only fetch here if we arrived cold
    // (deep link / refresh) and it hasn't landed yet.
    if (!rooms.value.length) await chat.loadRooms();
    const room = rooms.value.find((r) => r.id === id);
    if (!room) return;
    await selectRoom(room);
    // A link that names a message wins over the unread line: following
    // "Alice mentioned you" is asking for that message, not for a catch-up.
    const named = String(route.query.m ?? "");
    if (named) {
      const here = await chat.ensureLoaded(id, named);
      await nextTick();
      // No return pill on the way in: see ChatConversation.jumpTo.
      if (here) conv.value?.jumpTo(named, false);
      else conv.value?.scrollToStart();
    } else {
      await nextTick();
      // Where they left off, not the tail — see ChatConversation.scrollToStart.
      conv.value?.scrollToStart();
    }
    conv.value?.focus();
  } finally {
    loading.value = false;
  }
}

onMounted(openFromRoute);
watch(roomId, openFromRoute);
// A notification for the room you are already IN changes only the query, so the
// roomId watcher never fires — without this, the second mention in a channel
// you have open does nothing at all.
watch(() => route.query.m, (named) => {
  const id = roomId.value;
  if (!named || !id) return;
  void (async () => {
    const here = await chat.ensureLoaded(id, String(named));
    await nextTick();
    if (here) conv.value?.jumpTo(String(named));
  })();
});
// Changing rooms lands you in the conversation. Carrying the Gallery tab across
// would mean clicking a channel in the rail and not seeing what was said in it.
watch(roomId, () => (tab.value = "chat"));
</script>

