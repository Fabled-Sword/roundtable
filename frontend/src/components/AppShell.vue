<template>
  <!-- Three columns, no bar across the top. The full-width header held a logo
       and four icons and cost every view 64px of its height; the logo now heads
       the left rail and the icons head the right one, so the chrome lives in the
       columns instead of on top of them. -->
  <!-- No background of its own: body paints the page colour AND the ambient
       wash over it (theme.css --fs-page-wash), and an opaque shell here would
       cover the light before anyone saw it. -->
  <div class="h-screen flex text-parchment font-body">
    <template v-if="session.inCommunity">
      <!-- Drawer scrim (below lg only) -->
      <div
        v-if="drawerOpen"
        class="lg:hidden fixed inset-0 z-40 bg-scrim/50"
        @click="drawerOpen = false"
      ></div>
      <div
        id="channel-sidebar"
        class="shrink-0 h-full z-50 lg:z-auto transition-transform duration-200 lg:transition-none max-lg:fixed max-lg:left-0 max-lg:top-0 max-lg:bottom-0 max-lg:shadow-2xl"
        :class="drawerOpen ? 'max-lg:translate-x-0' : 'max-lg:-translate-x-full'"
      >
        <ChannelSidebar @navigate="drawerOpen = false" />
      </div>
    </template>

    <div class="relative flex-1 min-w-0 flex flex-col">
      <!-- The tools' fallback home. The right rail carries them at xl+; below
           that it has no gutter to live in, so they take a slim bar — which is
           also the only thing that can hold the drawer handle, as there is no
           header. Signed out, there is no rail at any width, so it stays. -->
      <!-- v-if, not xl:hidden: it holds the only #shell-tools target when the
           plate isn't showing, and a copy hidden by CSS is still a copy — two
           targets, and a view's actions teleport into whichever Vue finds
           first. (It also stops mounting a second search trigger and bell at
           xl, which is the bug shape that already bit useSearchModal.) -->
      <div
        v-if="!isWide || !session.inCommunity"
        class="shrink-0 h-14 px-3 flex items-center gap-2 border-b-hairline"
      >
        <button
          v-if="session.inCommunity"
          type="button"
          class="lg:hidden shrink-0 text-vellum hover:text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded p-1"
          :aria-expanded="drawerOpen"
          aria-controls="channel-sidebar"
          aria-label="Open channels"
          @click="drawerOpen = true"
        >
          <Menu :size="20" />
        </button>
        <!-- Only where the left rail isn't showing its own copy. -->
        <router-link
          to="/"
          class="flex items-center gap-2 font-display text-lg text-accent truncate min-w-0 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
          :class="session.inCommunity ? 'lg:hidden' : ''"
        >
          <RoundtableMark class="w-8 h-8 shrink-0" />
          <!-- The same name the rail shows. This bar is what a PHONE sees, so
               leaving the literal here meant a rebranded community was called
               by its own name on a desktop and by ours on a phone. -->
          <span class="truncate">{{ siteName }}</span>
        </router-link>
        <div class="flex-1"></div>
        <ShellTools :can-invite="canInvite" />
      </div>

      <!-- Above the band and above everything else in this column, taking real
           height. It PUSHES the chrome and the content down rather than covering
           any of it — which is only possible because the band stopped floating.
          Between the rails, so it heads the view rather than the
           window, and cannot be missed. -->
      <AnnouncementRibbon v-if="session.inCommunity" />

      <!-- The content column's chrome band: where you are on the left, what you
           can do on the right. Ahead of <main> in the template so its teleport
           targets exist before the router-view child that fills them mounts.

           IN THE FLOW, not floating over the column's corner: a floating plate
           hangs over the first card of any view without a header band of its
           own (the promoted stream especially) and clips it, and every row
           beneath it would have to step out from under it.

           Below xl the same band is the h-14 bar above, so the wide and narrow
           layouts share one pattern. -->
      <div v-if="session.inCommunity && isWide" class="shrink-0 border-b-hairline">
        <!-- Inset by the content column's gutters, so a room's name and the
             search box sit over the pane they head (theme.css .shell-band). -->
        <div class="shell-band h-14 flex items-center gap-1">
          <!-- Where you are. Optional: a view with no identity to contribute
               leaves it empty and the band carries the tools alone. -->
          <div id="shell-header-wide" class="contents"></div>
          <div class="flex-1 min-w-0"></div>
          <!-- Filled by whichever view is open, via ShellContextTools. `contents`
               so the group it teleports in becomes a flex child of the band
               rather than sitting in a box of its own. -->
          <div id="shell-tools-wide" class="contents"></div>
          <span class="h-9 flex items-center"><HeaderSearch /></span>
          <span class="h-9 flex items-center"><NotificationsBell /></span>
        </div>
      </div>

      <!-- min-h-0 or the column refuses to shrink and the page scrolls the
           whole shell instead of the content. -->
      <main class="flex-1 min-w-0 min-h-0 overflow-y-auto">
        <router-view />
      </main>

      <!-- Inside the content column, at its foot, taking real height rather
           than floating: on a phone the thing at the bottom of this column is
           the chat composer, and a bar sitting on the message box is worse than
           no bar at all. Signed in only — both client endpoints need a session,
           so on the login screen this could only ask a question it has no
           answer to. -->
      <AppInstallBanner v-if="session.inCommunity" />
    </div>

    <!-- Tools and destinations always; below them the community roster, or the
         open conversation's own info. -->
    <ShellRail
      v-if="session.inCommunity"
      :can-invite="canInvite"
      :room-id="openRoomId"
    />

    <!-- One palette for the whole app. Mounted here rather than beside a
         trigger because there are two triggers — the floating cluster and the
         compact bar — and the compact bar is hidden with CSS, so both are alive
         at once on a wide screen. -->
    <SearchModal v-if="searchOpen && session.inCommunity" @close="hideSearch" />

    <!-- The first-run disclosure: what this place does with your things, and
         where that stops. A takeover rather than a banner, and once ever —
         several of the behaviours it describes are easy to mistake for either a
         fault or for more protection than they are, and both misreadings are
         formed in the first few minutes.

         Mounted at the shell so it does not depend on which view somebody
         happens to land on, and only for a member who is actually in the
         community: it has nothing to say to a signed-out or suspended session. -->
    <div
      v-if="session.inCommunity && welcome.needsAck"
      class="fixed inset-0 z-[60] overflow-y-auto bg-obsidian/95 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-label="What happens to what you post"
    >
      <div class="page-container">
        <WelcomeDisclosure
          :disclosure="welcome.disclosure"
          :intro="welcome.intro"
          dismissible
          @dismiss="welcome.ack()"
        />
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, provide, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { Menu } from "lucide-vue-next";
import AnnouncementRibbon from "./AnnouncementRibbon.vue";
import AppInstallBanner from "./AppInstallBanner.vue";
import WelcomeDisclosure from "./WelcomeDisclosure.vue";
import { CHAT_KEY, useChat } from "../composables/useChat";
import { useSessionStore } from "../stores/session";
import { useNotifications } from "../stores/notifications";
import { useConfigStore } from "../stores/config";
import { usePresenceStore } from "../stores/presence";
import { useEmojiStore } from "../stores/emoji";
import { useRolesStore } from "../stores/roles";
import { useBadgesStore } from "../stores/badges";
import { useGoldStarsStore } from "../stores/goldStars";
import { useBlocksStore } from "../stores/blocks";
import { useAnnouncementsStore } from "../stores/announcements";
import { useRulesStore } from "../stores/rules";
import { useWelcomeStore } from "../stores/welcome";
import { playClip } from "../stores/soundboard";
import { useRealtime, type RealtimeEvent } from "../composables/useRealtime";
import { handleVoiceEvent, inCall, requestVoicePresenceSync, clearVoicePresence } from "../stores/voiceCall";
import ChannelSidebar from "./ChannelSidebar.vue";
import HeaderSearch from "./HeaderSearch.vue";
import SearchModal from "./SearchModal.vue";
import NotificationsBell from "./NotificationsBell.vue";
import RoundtableMark from "./RoundtableMark.vue";
import ShellRail from "./ShellRail.vue";
import ShellTools from "./ShellTools.vue";
import { useIsWide } from "../composables/useMediaQuery";
import { useSearchModal } from "../composables/useSearchModal";

const route = useRoute();
const session = useSessionStore();
const notifications = useNotifications();
// ONE chat instance for the whole app, provided here so the sidebar and the open
// room read the same rooms/unread state instead of two copies drifting apart.
const chat = useChat();
provide(CHAT_KEY, chat);
// Below lg the sidebar is a drawer rather than a column.
const drawerOpen = ref(false);
// The rail's breakpoint, shared so the floating search/alerts cluster appears
// exactly when the rail it sits beside does — below it, the compact bar has them.
const isWide = useIsWide();
// A room renders its own info rail, so the community roster stands down.
const inRoom = computed(() => route.path.startsWith("/rooms/"));
// The room the rail should describe, or null for the community roster. Read from
// the route rather than the chat store so the rail switches the instant you
// navigate, not after the room's data lands.
const openRoomId = computed(() => (inRoom.value ? String(route.params.id ?? "") || null : null));
// Navigating out of a room must clear the active marker: useChat treats the
// active room as "on screen" and skips its unread, which would otherwise keep
// swallowing new messages for a room you've long since navigated away from.
watch(inRoom, (nowInRoom) => {
  if (!nowInRoom) chat.activeRoomId.value = null;
});
const configStore = useConfigStore();
const presence = usePresenceStore();
const emojiStore = useEmojiStore();
const rolesStore = useRolesStore();
const badgesStore = useBadgesStore();
const goldStars = useGoldStarsStore();
// Loaded app-wide, not per view: the server filters what it serves, but a LIVE
// message is one payload broadcast to the whole room and can only be filtered
// here.
const blocksStore = useBlocksStore();
const rules = useRulesStore();
const welcome = useWelcomeStore();
const announcements = useAnnouncementsStore();
const realtime = useRealtime();
// One palette, opened by either trigger or by Ctrl/Cmd+K.
const { open: searchOpen, show: showSearch, hide: hideSearch } = useSearchModal();

function onSearchShortcut(e: KeyboardEvent) {
  if (e.key !== "k" || !(e.ctrlKey || e.metaKey) || !session.inCommunity) return;
  e.preventDefault();
  showSearch();
}

const canInvite = computed(
  () => session.user?.is_admin === true || configStore.config?.members_can_invite === true,
);

// The shipped name is a first-paint fallback only — the column is NOT NULL, so
// a loaded config always has one.
const siteName = computed(() => configStore.config?.site_name || "Roundtable");

// The live call is anchored at the foot of the left rail (SidebarCallStrip), so
// the shell mounts no bar of its own; destinations live in ShellRail.

let timer: ReturnType<typeof setInterval> | undefined;

function poll() {
  if (session.inCommunity) {
    notifications.refresh();
    rules.refresh();
    // On the poll, not only at login: an announcement's window opens on the
    // clock, so the one that starts in ten minutes has to arrive without
    // anybody reloading the page.
    announcements.refresh();
  }
}

// One session-long realtime subscription (keeps the socket alive app-wide) that
// feeds presence + voice-call presence; chat/feed components add their own
// subscriptions on top.
let rtUnsub: (() => void) | undefined;
let rtOpenUnsub: (() => void) | undefined;
let presenceTimer: ReturnType<typeof setInterval> | undefined;

function startRealtime() {
  if (rtUnsub) return;
  rtUnsub = realtime.subscribe((ev: RealtimeEvent) => {
    if (ev.type === "presence" && ev.online) presence.markOnline(ev.user_id);
    // Voice-call presence (roster of live calls) rides this same stream so it
    // surfaces in channels we're only watching, not just ones we've joined.
    handleVoiceEvent(ev);
    // A fired clip. Handled app-wide rather than in the call bar, because the
    // sound should arrive whether or not the member happens to be looking at
    // that channel. The server scopes the frame to call participants, but that
    // is per USER — every device they're signed in on gets it — so this gates
    // on whether THIS connection is in the call: the tab in the huddle plays,
    // the phone quietly reading the channel stays silent.
    if (ev.type === "soundboard" && inCall(ev.room_id)) playClip(ev);
  });
  // Re-ask for live-call rosters on every (re)connect — covers calls already in
  // progress when we connect, which emit no join/leave event for us to catch.
  // The notification badge re-asks too: its nudge frames are fire-and-forget,
  // so ones sent during a disconnect never arrive. (Chat's own reconnect
  // catch-up lives in useChat, next to the state it refetches.)
  rtOpenUnsub = realtime.onOpen(() => {
    requestVoicePresenceSync();
    notifications.refresh();
  });
  presence.refresh();
  // Periodic re-fetch ages out users who went offline (no explicit offline event).
  presenceTimer = setInterval(() => presence.refresh(), 30000);
}

function stopRealtime() {
  rtUnsub?.();
  rtUnsub = undefined;
  rtOpenUnsub?.();
  rtOpenUnsub = undefined;
  if (presenceTimer) clearInterval(presenceTimer);
  presence.clear();
  clearVoicePresence();
}

onMounted(() => {
  window.addEventListener("keydown", onSearchShortcut);
  configStore.ensure();
  // Deliberately here rather than inside `poll()`: a reload with a session
  // already in hand never fires the login watch below, and this version changes
  // only when the code does — so it wants loading once, not every minute.
  if (session.inCommunity) welcome.ensure();
  poll();
  timer = setInterval(poll, 60000);
  if (session.inCommunity) {
    startRealtime();
    emojiStore.ensureLoaded();
    rolesStore.ensureLoaded();
    badgesStore.ensureLoaded();
    blocksStore.ensureLoaded();
    // The sidebar is always on screen, so the room list has to be populated
    // app-wide rather than by whichever chat view happened to mount.
    chat.loadRooms();
  }
});
onBeforeUnmount(() => {
  window.removeEventListener("keydown", onSearchShortcut);
  if (timer) clearInterval(timer);
  stopRealtime();
});
// React to login/logout: refresh badge + config, and start/stop realtime+presence.
watch(() => session.inCommunity, (auth) => {
  if (auth) {
    notifications.refresh();
    rules.refresh();
    welcome.ensure();
    announcements.refresh();
    configStore.ensure();
    startRealtime();
    emojiStore.ensureLoaded();
    rolesStore.ensureLoaded();
    badgesStore.ensureLoaded();
    blocksStore.ensureLoaded();
    chat.loadRooms();
  } else {
    stopRealtime();
    drawerOpen.value = false;
    emojiStore.clear();
    rolesStore.clear();
    badgesStore.clear();
    goldStars.clear();
    blocksStore.clear();
    rules.clear();
    welcome.clear();
    announcements.clear();
  }
});
</script>
