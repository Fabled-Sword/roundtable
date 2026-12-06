<template>
  <!-- The permanent left sidebar: every destination in the app lives here, so
       navigating never swaps the shell out from under you. Sits IN the layout
       flow on lg+ (not an overlay); below lg the parent renders it inside a
       swipe/tap drawer. -->
  <!-- `shell-drawer` is not decoration: below lg this nav floats over the
       transcript, and theme.css keys the opaque surface off that class. Without
       it the glass treatment every plate wears let the messages read straight
       through the navigation. -->
  <nav
    class="shell-drawer w-60 shrink-0 h-full flex flex-col bg-iron border-r-hairline"
    aria-label="Channels and destinations"
  >
    <!-- The app's mark and name head the rail: the identity belongs with the
         navigation it labels. -->
    <!-- No rule under it: the name and the first heading below it are already
         two different sizes in two different faces, and a line between them cut
         the rail in half for no gain. -->
    <router-link
      to="/"
      class="shrink-0 flex items-center gap-2.5 px-3 h-14 font-display text-accent focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
      @click="emit('navigate')"
    >
      <RoundtableMark class="w-10 h-10 shrink-0" />
      <!-- Sized to the space rather than set in advance: the rail is a fixed
           width and the name isn't, so useFitText finds the largest size that
           still fits and lets a name with spaces take a second line. `truncate`
           was the old answer, and truncating your own community's name is a
           poor look. -->
      <span ref="brandBox" class="flex-1 min-w-0 h-full flex items-center overflow-hidden">
        <!-- The community's name, set by whoever runs the instance, not the
             product's. useFitText copes with a long one wrapping to two
             lines. -->
        <span ref="brandText" class="w-full leading-none break-words">{{ siteName }}</span>
      </span>
    </router-link>

    <!-- Promoted — messages someone lifted out of a channel because they're
         worth a wider look.

         This used to render as `# general`, styled identically to a chat
         channel on the reasoning that "the stream IS a channel". It isn't: it's
         a view OVER the channels, and a real room called General sits directly
         below it under Conversations. Two entries with one name, one of them a
         costume. No Hash — that glyph means "a place you
         can talk", and you can't talk here. -->
    <div class="px-2 pt-3">
      <p class="px-2 text-vellum text-[11px] font-medium uppercase tracking-wide mb-1">Community</p>
      <router-link
        to="/"
        class="relative w-full flex items-center gap-2 px-2 py-1.5 rounded-md text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        :class="isHome ? 'bg-slate text-parchment' : 'text-vellum hover:bg-slate hover:text-parchment'"
        :aria-current="isHome ? 'page' : undefined"
        @click="emit('navigate')"
      >
        <!-- Marked as the right rail's destinations are: a bar, not an outline,
             which would read as the focus ring. -->
        <span
          v-if="isHome"
          class="absolute left-0 top-1.5 bottom-1.5 w-0.5 rounded-full bg-accent"
          aria-hidden="true"
        ></span>
        <!-- Same glyph the catch-up blocks use (MissedBlock, RoomNomination):
             throughout the app, sparkles means "surfaced for you". Who did the
             surfacing — a person or the engine — is carried by each card's
             attribution, which is where it can actually be read. -->
        <Sparkles :size="16" class="shrink-0 text-accent" />
        <span class="truncate">Promoted</span>
      </router-link>
    </div>

    <!-- Channels + DMs -->
    <div class="flex-1 overflow-y-auto no-scrollbar px-2 pt-3 pb-2">
      <div class="flex items-center justify-between px-2 mb-1">
        <!-- This section used to hold DMs AND the community's channels — a
             person and a place in one list, told apart by a small grey #. They
             are separated now, so each heading can say what is actually under
             it. "Direct messages" rather than "People" to match the phone, and
             because it names the KIND of thing below rather than who is in it. -->
        <p class="text-vellum text-[11px] font-medium uppercase tracking-wide">Direct messages</p>
        <!-- A labelled action, not a glyph. A bare + beside a heading reads as
             "add a row to this list" — of what, exactly, is left to the reader.
             The word carries the meaning; the pencil
             says which kind of new. -->
        <button
          type="button"
          class="flex items-center gap-1 px-1.5 py-0.5 rounded text-ash hover:text-parchment hover:bg-slate focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          :aria-expanded="newDmOpen"
          title="Start a conversation"
          @click="newDmOpen = !newDmOpen"
        >
          <Pencil :size="12" />
          <span class="text-[11px] normal-case tracking-normal">Compose</span>
        </button>
      </div>

      <p v-if="isEmpty" class="px-2 py-2 text-ash text-xs">
        No conversations yet — use <span class="text-vellum">Compose</span> to start one.
      </p>
      <p v-else-if="!people.length" class="px-2 py-1 text-ash text-xs">
        Nobody yet — <span class="text-vellum">Compose</span> to message someone.
      </p>

      <ul class="space-y-0.5">
        <li v-for="room in people" :key="room.id">
          <SidebarRoomRow
            :room="room"
            :active="room.id === activeRoomId"
            :title="roomTitle(room)"
            :preview="room.last_message ? preview(room.last_message) : ''"
            @navigate="emit('navigate')"
            @menu="openMenu(room, $event)"
          />
        </li>
      </ul>

      <!-- The community's own channels, under the community's own name. They
           had no heading at all before — the only grouping in the app without
           one, while every space had one. -->
      <!-- "Channels", not the community's NAME. That was an identity label doing
           a kind label's job: it sat as a peer of the space headings below while
           being a different sort of thing, and told a newcomer nothing about
           what was under it. The community already names itself at the top of
           this rail — identity is said once, and sections say what they hold. -->
      <div v-if="communityChannels.length" class="mt-3">
        <p class="px-2 mb-1 text-[10px] uppercase tracking-wide text-ash truncate">
          Channels
        </p>
        <ul class="space-y-0.5">
          <li v-for="room in communityChannels" :key="room.id">
            <SidebarRoomRow
              :room="room"
              :active="room.id === activeRoomId"
              :title="roomTitle(room)"
              preview=""
              @navigate="emit('navigate')"
              @menu="openMenu(room, $event)"
            />
          </li>
        </ul>
      </div>

      <!-- One section per space, each holding its own channels, so a space
           with four channels reads as one place rather than four rows scattered
           through a flat list. -->
      <div v-for="space in spaces" :key="space.id" class="mt-3">
        <button
          type="button"
          class="w-full flex items-center gap-1 px-2 py-1 rounded text-ash hover:text-vellum focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          :aria-expanded="isOpen(space.id)"
          @click="toggle(space.id)"
        >
          <ChevronRight
            :size="12"
            class="shrink-0 transition-transform"
            :class="isOpen(space.id) ? 'rotate-90' : ''"
          />
          <!-- The space's own picture, or its initial. A section heading that is
               only small grey text makes the most significant grouping in the
               rail the least visible thing in it. -->
          <img
            v-if="space.avatarPath"
            :src="mediaUrl(space.avatarPath) ?? undefined"
            alt=""
            class="w-7 h-7 shrink-0 rounded object-cover"
          />
          <span
            v-else
            class="w-7 h-7 shrink-0 rounded bg-slate grid place-items-center text-[11px] text-vellum"
            aria-hidden="true"
          >{{ space.initial }}</span>
          <span class="text-[11px] font-medium tracking-wide truncate">{{ space.name }}</span>
          <!-- The whole reason a section can be closed at all: shut, it still
               has to say there is something to read inside it. Kept when open
               too — the rail scrolls, and a heading that changes meaning
               depending on how far you've scrolled is worse than one that
               repeats itself.
               The heading follows the same ranking as the rows beneath it: a
               number only when somebody in there addressed you, a plain mark
               otherwise. That is what makes a shut space safe to leave shut —
               closing a section can hide a conversation, but never hides the
               fact that one of them was for you. -->
          <!-- Shut, this is the only thing left saying a call is happening in
               there. Outside the ranking below and drawn alongside it, not
               instead of it: what you missed and what is happening now are two
               different facts, and a space can carry both at once. -->
          <Headphones
            v-if="space.live"
            :size="12"
            class="ml-auto shrink-0 text-moss"
            aria-label="A call is live in this space"
          />
          <span
            v-if="space.mentions > 0"
            class="bg-accent text-oncolor text-[10px] rounded-full px-1.5 py-0.5 shrink-0 tabular-nums"
            :class="space.live ? '' : 'ml-auto'"
          >
            {{ space.mentions > 99 ? "99+" : space.mentions }}
          </span>
          <span
            v-else-if="space.unread > 0"
            class="w-1.5 h-1.5 rounded-full bg-parchment shrink-0"
            :class="space.live ? '' : 'ml-auto'"
            aria-hidden="true"
          ></span>
        </button>
        <ul v-if="isOpen(space.id)" class="space-y-0.5 mt-0.5">
          <li v-for="room in space.rooms" :key="room.id">
            <SidebarRoomRow
              :room="room"
              :active="room.id === activeRoomId"
              :title="roomTitle(room)"
              preview=""
              nested
              @navigate="emit('navigate')"
              @menu="openMenu(room, $event)"
            />
          </li>
        </ul>
      </div>
    </div>

    <!-- The way out of an unread-first rail.
         Channels sort by name and people by recency, but unread lifts a row
         above both — so one conversation nobody will ever open sits at the top
         of its section forever, and the only way to dismiss it was to go in and
         read it.

         At the FOOT, deliberately. It clears every conversation at once and
         there is no undo, so it is kept as far from the rows as the rail allows
         — nowhere near the headings people reach for. That distance is what buys
         it the right to act without a confirm dialog.

         Absent when nothing is unread, which is most of the time: a control that
         would do nothing is worse than no control, and it cannot be mis-hit if
         it is not there. `totalUnread` skips silenced rooms, so this appears on
         exactly the same condition the rows draw their pips on. -->
    <div v-if="totalUnread > 0 || cleared !== null" class="shrink-0 px-2 pb-1">
      <p
        v-if="cleared !== null"
        class="px-2 py-1.5 text-[11px] text-ash"
        role="status"
      >
        <!-- Said out loud rather than left to the button vanishing. With no undo,
             a mis-click deserves evidence of what it just did. -->
        Cleared {{ cleared }} {{ cleared === 1 ? "conversation" : "conversations" }}.
      </p>
      <button
        v-else
        type="button"
        class="w-full flex items-center gap-2 px-2 py-1.5 rounded-md text-[11px] text-ash hover:text-parchment hover:bg-slate focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        @click="doMarkAllRead"
      >
        <CheckCheck :size="14" class="shrink-0" />
        <span class="truncate">Mark all read</span>
      </button>
    </div>

    <!-- The call sits directly above the credit, at the foot of the rail: one
         address for its controls no matter which view you wandered into. -->
    <SidebarCallStrip />

    <!-- Attribution outlives re-theming: whatever brand an operator paints over
         this instance, the platform credit and its source stay one click away.

         The build sits under it, dimmer and unlinked. It is here rather than
         behind an admin page so that "which version are you on?" is a question
         a member can answer from wherever they already are — the single most
         useful sentence in a bug report, and the one they cannot produce if the
         number is hidden. -->
    <div class="shrink-0 border-t-hairline px-4 py-2">
      <a
        href="https://github.com/Fabled-Sword/roundtable"
        target="_blank"
        rel="noopener noreferrer"
        class="block text-[11px] text-ash hover:text-vellum focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
      >
        Powered by <span class="font-medium">Fabled Roundtable</span>
      </a>
      <!-- Rendered only once config has actually arrived. "Not asked yet" and
           "asked, and this build cannot say" are different answers, and only the
           second one is `unknown` — flashing it during load would be the app
           reporting a fault it has not found. -->
      <p v-if="buildLine" class="mt-0.5 text-[10px] text-ash truncate">{{ buildLine }}</p>
    </div>

    <!-- Start a conversation: one person, or several with a name. A modal, not
         a panel in this column — see NewConversation. -->
    <NewConversation v-if="newDmOpen" @created="openRoom" @close="newDmOpen = false" />

    <!-- Context menu (right-click a conversation) -->
    <template v-if="menu">
      <div class="fixed inset-0 z-40" @click="menu = null" @contextmenu.prevent="menu = null"></div>
      <div
        class="fixed z-50 w-48 bg-iron border-hairline rounded-lg shadow-lg py-1 text-sm"
        :style="{ left: menu.x + 'px', top: menu.y + 'px' }"
      >
        <button
          type="button"
          class="w-full flex items-center gap-2 px-3 py-1.5 text-vellum hover:text-parchment hover:bg-slate focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          @click="doPin"
        >
          <Pin :size="14" /> {{ menu.room.pinned ? "Unpin" : "Pin" }}
        </button>
        <!-- The three settings inline rather than behind a submenu: this is the
             menu people open TO change notifications, and a flyout to reach the
             one useful control is a step for nothing. -->
        <p class="px-3 pt-2 pb-1 text-vellum text-[11px] font-medium uppercase tracking-wide">Notify me about</p>
        <button
          v-for="level in NOTIFY_LEVELS"
          :key="level.value"
          type="button"
          class="w-full flex items-center gap-2 px-3 py-1.5 hover:bg-slate focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          :class="menu.room.notify_level === level.value ? 'text-accent' : 'text-vellum hover:text-parchment'"
          :aria-pressed="menu.room.notify_level === level.value"
          @click="doNotifyLevel(level.value)"
        >
          <Check :size="14" :class="menu.room.notify_level === level.value ? '' : 'opacity-0'" />
          <span class="truncate">{{ level.label }}</span>
        </button>
        <!-- A way out, when there is one to offer. An everyone-room has none —
             the notify levels above ARE the control — so the divider goes too
             rather than trailing a rule under nothing. -->
        <div v-if="canLeave(menu.room) || menu.room.group_id" class="my-1 border-t border-pewter"></div>
        <button
          v-if="canLeave(menu.room)"
          type="button"
          class="w-full flex items-center gap-2 px-3 py-1.5 text-vellum hover:text-error hover:bg-slate focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          @click="doLeave"
        >
          <LogOut :size="14" /> Leave
        </button>
        <!-- A space's channel can't be left on its own — the space is the
             membership. Points at where leaving actually happens rather than
             refusing here: the space's page is where somebody can see what
             they'd be giving up before they do it. -->
        <RouterLink
          v-else-if="menu.room.group_id"
          :to="`/groups/${menu.room.group_id}`"
          class="w-full flex items-center gap-2 px-3 py-1.5 text-vellum hover:text-parchment hover:bg-slate focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          @click="menu = null"
        >
          <LogOut :size="14" />
          <span class="truncate">Leave {{ menu.room.group_name ?? "space" }}…</span>
        </RouterLink>
      </div>
    </template>
  </nav>
</template>

<script setup lang="ts">
import { computed, inject, onBeforeUnmount, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { Check, CheckCheck, ChevronRight, Headphones, LogOut, Pencil, Pin, Sparkles } from "lucide-vue-next";
import type { ChatRoom } from "../api/chat";
import { CHAT_KEY, type ChatApi } from "../composables/useChat";
import { useFitText } from "../composables/useFitText";
import { NOTIFY_LEVELS, isSilenced, type NotifyLevel } from "../utils/notifyLevel";
import { canLeave } from "../utils/roomLeave";
import { useConfigStore } from "../stores/config";
import { buildLine as renderBuildLine } from "../utils/buildLine";
import { isCallActive } from "../stores/voiceCall";
import { mediaUrl } from "../utils/media";
import RoundtableMark from "./RoundtableMark.vue";
import SidebarCallStrip from "./SidebarCallStrip.vue";
import SidebarRoomRow from "./SidebarRoomRow.vue";
import NewConversation from "./NewConversation.vue";

// Emitted whenever a destination is chosen, so the mobile drawer can close.
const emit = defineEmits<{ navigate: [] }>();

// The community's name, set to whatever room the rail leaves it. Capped at 28px
// so it stays the rail's heading rather than becoming a billboard next to a
// 40px mark.
const brandBox = ref<HTMLElement | null>(null);
const brandText = ref<HTMLElement | null>(null);
useFitText(brandBox, brandText, { min: 12, max: 28 });

// Falls back to the shipped name only while the config is in flight — the
// column is NOT NULL server-side, so this is a first-paint value, not a default.
const configStore = useConfigStore();
const siteName = computed(() => configStore.config?.site_name || "Roundtable");
// What this instance is running, for the foot of the rail. The three-state
// handling (not loaded / cannot say / named) lives in the util so its edges can
// be pinned — see utils/buildLine.ts.
const buildLine = computed(() => renderBuildLine(configStore.config));

const route = useRoute();
const router = useRouter();
// The one app-wide chat instance, provided by AppShell.
const chat = inject(CHAT_KEY) as ChatApi;
const {
  people,
  places,
  activeRoomId,
  newDmOpen,
  roomTitle,
  preview,
  setPinned,
  setNotifyLevel,
  leaveRoom,
  totalUnread,
  markAllRead,
} = chat;

const isHome = computed(() => route.path === "/");

// How many conversations the last clear quieted — held just long enough to be
// read, then gone. Null means "not showing", which is not the same as 0: nothing
// unread to begin with is why the button was hidden in the first place.
const cleared = ref<number | null>(null);
let clearedTimer: ReturnType<typeof setTimeout> | undefined;

async function doMarkAllRead() {
  const n = await markAllRead();
  cleared.value = n;
  clearTimeout(clearedTimer);
  clearedTimer = setTimeout(() => (cleared.value = null), 3000);
}

onBeforeUnmount(() => clearTimeout(clearedTimer));

// --- People and places ------------------------------------------------------
// The rail carries two kinds of thing and draws a different row for each. A DM
// is a PERSON: a face, a name, and the last thing they said. A channel is a
// PLACE: a name, and the space it belongs to. They also want opposite orders,
// which is why they do not come from one sorted list (see useChat).
//
// Membership is of the SPACE, so joining one drops every channel it holds into
// this rail at once. Flat, that made a four-channel space read as four
// unrelated conversations; grouped, the space is the unit you scan.

// The community's own channels — the ones belonging to no space. Until now
// these sat loose among the DMs, which made them the only grouping in the app
// with no heading of its own. The heading is the community's name.
const communityChannels = computed(() => places.value.filter((r) => !r.group_id));
const isEmpty = computed(
  () => !people.value.length && !communityChannels.value.length && !spaces.value.length,
);

interface Space {
  id: string;
  name: string;
  // Its picture, or — when it has none — the letter the rail draws instead.
  avatarPath: string | null;
  initial: string;
  rooms: ChatRoom[];
  unread: number;
  mentions: number;
  // Whether a call is live in any channel inside. Presence, not a count: the
  // heading's job is "there is something in here", and how many people are in
  // which channel is one click away.
  live: boolean;
}

const spaces = computed<Space[]>(() => {
  const out: Space[] = [];
  const byId = new Map<string, Space>();
  // Built by walking `places`, so the channels inside a space arrive already in
  // their fixed order. The SPACES are then sorted by name below, for the same
  // reason the channels are: a space that reorders itself when somebody speaks
  // is a space you have to read the rail to find. What is happening inside one
  // is carried by the pip and the count on its heading, which is what those are
  // for — position does not have to say it too.
  for (const room of places.value) {
    if (!room.group_id) continue;
    let space = byId.get(room.group_id);
    if (!space) {
      const name = room.group_name ?? "Space";
      space = {
        id: room.group_id,
        name,
        avatarPath: room.group_avatar_path,
        initial: name.charAt(0).toUpperCase(),
        rooms: [],
        unread: 0,
        mentions: 0,
        live: false,
      };
      byId.set(room.group_id, space);
      out.push(space);
    }
    space.rooms.push(room);
    // A shut space must not hide a live call any more than it hides an unread
    // message — and unlike unread, a call stops being true if you wait. Muting
    // does NOT suppress it: mute is about being interrupted, and a mark you only
    // see when you look at the rail interrupts nobody.
    if (isCallActive(room.id)) space.live = true;
    // A muted channel doesn't count toward its space's marker. Mute means "stop
    // telling me about this", and a badge on the heading is telling you about
    // it — one level removed, which is exactly how a mute leaks.
    if (!isSilenced(room) && room.id !== activeRoomId.value) {
      space.unread += room.unread_count;
      space.mentions += room.mention_count;
    }
  }
  return out.sort((a, b) => a.name.localeCompare(b.name, undefined, { sensitivity: "base" }));
});

// Collapsed rather than expanded is what's stored, so a space someone joins
// tomorrow arrives open. Hiding channels a person has never seen would make the
// feature that reveals them the thing they have to discover first.
const COLLAPSE_KEY = "rt.sidebar.collapsed-spaces";
const collapsed = ref<Set<string>>(new Set(readCollapsed()));

function readCollapsed(): string[] {
  try {
    const raw = JSON.parse(localStorage.getItem(COLLAPSE_KEY) ?? "[]");
    return Array.isArray(raw) ? raw.filter((x): x is string => typeof x === "string") : [];
  } catch {
    // A corrupted preference is not worth a broken rail.
    return [];
  }
}

function isOpen(spaceId: string) {
  return !collapsed.value.has(spaceId);
}

function toggle(spaceId: string) {
  const next = new Set(collapsed.value);
  if (!next.delete(spaceId)) next.add(spaceId);
  collapsed.value = next;
  try {
    localStorage.setItem(COLLAPSE_KEY, JSON.stringify([...next]));
  } catch {
    // Private-mode storage refusal: the rail still works, it just forgets.
  }
}

// Opening a channel opens its space. Reaching a channel from search, a mention
// or a link and finding the rail still shut around it hides where you are.
watch(activeRoomId, (id) => {
  const room = id ? chat.roomById(id) : null;
  if (room?.group_id && collapsed.value.has(room.group_id)) toggle(room.group_id);
});

// A conversation that was just created is one somebody means to use now.
async function openRoom(room: ChatRoom) {
  newDmOpen.value = false;
  emit("navigate");
  await router.push(`/rooms/${room.id}`);
}

const menu = ref<{ room: ChatRoom; x: number; y: number } | null>(null);
function openMenu(room: ChatRoom, e: MouseEvent) {
  menu.value = { room, x: Math.min(e.clientX, window.innerWidth - 170), y: e.clientY };
}
async function doPin() {
  if (menu.value) await setPinned(menu.value.room.id, !menu.value.room.pinned);
  menu.value = null;
}
async function doNotifyLevel(level: NotifyLevel) {
  if (menu.value) await setNotifyLevel(menu.value.room.id, level);
  menu.value = null;
}
async function doLeave() {
  const room = menu.value?.room;
  menu.value = null;
  if (!room) return;
  if (!window.confirm(`Leave ${roomTitle(room)}?`)) return;
  await leaveRoom(room.id);
  // Leaving the room you're reading strands the main column — fall back home.
  if (route.path === `/rooms/${room.id}`) await router.push("/");
}
</script>

