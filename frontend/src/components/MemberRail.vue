<template>
  <!-- The community roster with live presence. The column, its width and its
       visibility belong to ShellRail — this is the content that fills what's
       left under the tools and destinations. -->
  <section class="flex flex-1 min-h-0 flex-col" aria-label="Members">
    <!-- Your own row moved to ShellIdentity at the top of the rail: it has to
         survive a room, and so, now, does everything else here. -->

    <!-- Members card: scrolls internally so Trending stays pinned below.
         It only claims the leftover height when it has members to put there —
         an empty roster stretched to the full column was a bordered box of
         nothing, which is the loudest "unfinished" signal a layout can send. -->
    <div
      class="flex flex-col overflow-hidden"
      :class="hasMembers ? 'flex-1 min-h-0' : 'shrink-0'"
    >
      <div class="flex-1 overflow-y-auto py-1 no-scrollbar">
        <p v-if="loadError" class="px-3 py-2 text-ash text-xs">Couldn’t load members.</p>
        <p v-if="dmError" class="px-3 py-2 text-error text-xs" role="alert">{{ dmError }}</p>

        <!-- ── With a room open: two sections, both live ────────────────────
             A room SORTS this list rather than replacing it, so the community
             stays visible where people actually are: who's here, then
             everybody else. -->
        <template v-if="sectioned && !alone">
          <p class="px-3 pt-2 pb-1 text-vellum text-[11px] font-medium uppercase tracking-wide">
            In this room — {{ inRoom.length }}
          </p>
          <p v-if="inRoom.length === 0" class="px-3 pb-2 text-ash text-xs">
            Just you in here so far.
          </p>
          <template v-else>
            <p v-if="inRoomOnline.length === 0" class="px-3 pb-2 text-ash text-xs">
              Nobody else is here right now.
            </p>
            <ul v-else>
              <RosterRow
                v-for="u in inRoomOnline"
                :key="u.id"
                :user="u"
                :online="true"
                :now="now"
                @message="startDm"
              />
            </ul>
            <!-- A 200-person channel is 200 rows in a 280px column if you let
                 it be. Offline is the part nobody is scanning for. -->
            <template v-if="inRoomOffline.length">
              <ul v-if="showRoomOffline">
                <RosterRow
                  v-for="u in inRoomOffline"
                  :key="u.id"
                  :user="u"
                  :online="false"
                  :now="now"
                  @message="startDm"
                />
              </ul>
              <button
                type="button"
                class="w-full text-left px-3 py-1.5 text-ash text-[11px] hover:text-vellum focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
                :aria-expanded="showRoomOffline"
                @click="showRoomOffline = !showRoomOffline"
              >
                {{ showRoomOffline ? "Hide offline" : `and ${inRoomOffline.length} offline` }}
              </button>
            </template>
          </template>

          <p class="px-3 pt-3 pb-1 text-vellum text-[11px] font-medium uppercase tracking-wide">
            Elsewhere — {{ elsewhere.length }}
          </p>
          <p v-if="elsewhere.length === 0" class="px-3 pb-2 text-ash text-xs">
            Everyone's in this room.
          </p>
          <template v-else>
            <ul v-if="elsewhereOnline.length">
              <RosterRow
                v-for="u in elsewhereOnline"
                :key="u.id"
                :user="u"
                :online="true"
                :now="now"
                @message="startDm"
              />
            </ul>
            <template v-if="elsewhereOffline.length">
              <ul v-if="showElsewhereOffline">
                <RosterRow
                  v-for="u in elsewhereOffline"
                  :key="u.id"
                  :user="u"
                  :online="false"
                  :now="now"
                  @message="startDm"
                />
              </ul>
              <button
                type="button"
                class="w-full text-left px-3 py-1.5 text-ash text-[11px] hover:text-vellum focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
                :aria-expanded="showElsewhereOffline"
                @click="showElsewhereOffline = !showElsewhereOffline"
              >
                {{ showElsewhereOffline ? "Hide offline" : `and ${elsewhereOffline.length} offline` }}
              </button>
            </template>
          </template>
        </template>

        <!-- ── No room open: the community, split by presence ─────────────── -->
        <template v-else>
          <p class="px-3 pt-2 pb-1 text-vellum text-[11px] font-medium uppercase tracking-wide">
            Online — {{ onlineUsers.length }}
          </p>
          <p v-if="onlineUsers.length === 0" class="px-3 pb-2 text-ash text-xs">
            Just you for now — invite someone over.
          </p>
          <ul>
            <RosterRow
              v-for="u in onlineUsers"
              :key="u.id"
              :user="u"
              :online="true"
              :now="now"
              @message="startDm"
            />
          </ul>

          <template v-if="offlineUsers.length">
            <p class="px-3 pt-3 pb-1 text-vellum text-[11px] font-medium uppercase tracking-wide">
              Offline — {{ offlineUsers.length }}
            </p>
            <ul>
              <RosterRow
                v-for="u in offlineUsers"
                :key="u.id"
                :user="u"
                :online="false"
                :now="now"
                @message="startDm"
              />
            </ul>
          </template>
        </template>
      </div>
    </div>

    <!-- Trending hashtags — most-used recently; click to filter the feed. -->
    <div v-if="trending.length" class="shrink-0 p-3 border-t border-pewter/40">
      <p class="text-vellum text-[11px] font-medium uppercase tracking-wide mb-1.5">Trending</p>
      <div class="flex flex-wrap gap-1.5">
        <router-link
          v-for="t in trending"
          :key="t.label"
          :to="`/?tag=${encodeURIComponent(t.label)}`"
          class="inline-block rounded-full bg-secondary/10 px-2 py-0.5 text-secondary-fg text-xs hover:bg-secondary/20 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          :title="`${t.count} ${t.count === 1 ? 'post' : 'posts'}`"
        >#{{ t.label }}</router-link>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
/**
 * Who's here — one roster, on every route.
 *
 * It stays inside a room: people are in a room most of the time, so a roster
 * that stood down there would hide the community most of the time.
 *
 * A room SORTS this list rather than replacing it: in this room, then
 * elsewhere. Every row stays a link and keeps its Message action either way.
 */
import { computed, inject, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useOpenDm } from "../composables/useOpenDm";
import { presenceApi, type RosterUser } from "../api/presence";
import { tagsApi, type TagSuggestion } from "../api/tags";
import { CHAT_KEY, type ChatApi } from "../composables/useChat";
import { useSessionStore } from "../stores/session";
import { usePresenceStore } from "../stores/presence";
import { useRealtime, type RealtimeEvent } from "../composables/useRealtime";
import { lastSeenMs } from "../utils/presence";
import RosterRow from "./RosterRow.vue";

// Set means a conversation is open, and the roster sections instead of listing
// flat. Handed down from ShellRail, which reads it from the route.
const props = defineProps<{ roomId?: string | null }>();

const session = useSessionStore();
const presence = usePresenceStore();
// The rail's Message action reports its failures: a refusal that says nothing
// looks exactly like a dead button.
const { openDm, error: dmError } = useOpenDm();
const realtime = useRealtime();
// Nullable: this rail is only ever mounted inside AppShell, which provides the
// chat instance — but injecting with a default keeps a roster that can't find
// one rendering the community rather than throwing.
const chat = inject<ChatApi | null>(CHAT_KEY, null);

const roster = ref<RosterUser[]>([]);
const loadError = ref(false);
// Ticks so the relative "Away Xm / Last seen" labels re-render as time passes.
const now = ref(Date.now());

const showRoomOffline = ref(false);
const showElsewhereOffline = ref(false);

const selfId = computed(() => session.user?.id ?? null);
const others = computed(() => roster.value.filter((u) => u.id !== selfId.value));

/**
 * The open room's members, as ids.
 *
 * Ids only, deliberately. The rows are drawn from the ROSTER — which carries a
 * handle, a status and a last-seen — so a room member and a community member
 * are the same row with the same links. The room's own `members` array has no
 * handle, so rows drawn from it could not link anywhere.
 */
const roomMemberIds = computed<Set<string> | null>(() => {
  const id = props.roomId;
  if (!id || !chat) return null;
  const room = chat.rooms.value.find((r) => r.id === id);
  return room ? new Set(room.members.map((m) => m.id)) : null;
});

const sectioned = computed(() => roomMemberIds.value !== null);
// Nobody but you, in this room or anywhere else. The two sections would each
// say zero and then contradict each other ("Just you in here", "Everyone's in
// this room"), so the community's own one line says it instead.
const alone = computed(() => inRoom.value.length === 0 && elsewhere.value.length === 0);

// Online is sourced from the shared presence store (kept live app-wide), so the
// rail reorders the instant someone connects/drops — not only on the next fetch.
const byName = (a: RosterUser, b: RosterUser) => a.display_name.localeCompare(b.display_name);
const byLastSeen = (a: RosterUser, b: RosterUser) => lastSeenMs(b) - lastSeenMs(a);

const onlineUsers = computed(() => others.value.filter((u) => presence.isOnline(u.id)).sort(byName));
const offlineUsers = computed(() =>
  others.value.filter((u) => !presence.isOnline(u.id)).sort(byLastSeen),
);

const inRoom = computed(() =>
  roomMemberIds.value ? others.value.filter((u) => roomMemberIds.value?.has(u.id)) : [],
);
const elsewhere = computed(() =>
  roomMemberIds.value ? others.value.filter((u) => !roomMemberIds.value?.has(u.id)) : [],
);

const inRoomOnline = computed(() => inRoom.value.filter((u) => presence.isOnline(u.id)).sort(byName));
const inRoomOffline = computed(() =>
  inRoom.value.filter((u) => !presence.isOnline(u.id)).sort(byLastSeen),
);
const elsewhereOnline = computed(() =>
  elsewhere.value.filter((u) => presence.isOnline(u.id)).sort(byName),
);
const elsewhereOffline = computed(() =>
  elsewhere.value.filter((u) => !presence.isOnline(u.id)).sort(byLastSeen),
);

// Whether the roster has anyone in it besides you — decides if the card earns
// the column's leftover height or hugs its one line of copy.
const hasMembers = computed(() => others.value.length > 0);

// A new room is a new question. Carrying "show offline" across would mean
// arriving in a 200-person channel with 200 rows already unrolled.
watch(
  () => props.roomId,
  () => {
    showRoomOffline.value = false;
    showElsewhereOffline.value = false;
  },
);

async function loadRoster() {
  try {
    const res = await presenceApi.roster();
    roster.value = res.data.users;
    loadError.value = false;
  } catch {
    loadError.value = true;
  }
}

// Start (or open) a DM with a member and jump to it — the hover action on a
// row. Shared with the person menu, the voice roster and the profile, which is
// how this one stopped swallowing its failures silently: `dmError` renders.
function startDm(userId: string) {
  return openDm(userId);
}

// Status changes ride the shared realtime socket — update the matching row at
// once (others' rows; our own is already updated optimistically on save).
function onRealtime(ev: RealtimeEvent) {
  if (ev.type === "status") {
    const u = roster.value.find((x) => x.id === ev.user_id);
    if (u) u.status_text = ev.status_text;
    if (ev.user_id === selfId.value && session.user) session.user.status_text = ev.status_text;
  }
}

// Trending hashtags for the discovery block.
const trending = ref<TagSuggestion[]>([]);
async function loadTrending() {
  try {
    const res = await tagsApi.trending();
    trending.value = res.data.items;
  } catch {
    trending.value = [];
  }
}

let rosterTimer: ReturnType<typeof setInterval> | undefined;
let tickTimer: ReturnType<typeof setInterval> | undefined;
let unsubscribe: (() => void) | undefined;
onMounted(() => {
  loadRoster();
  loadTrending();
  // Refetch ages out the offline window + picks up new members / last_seen.
  rosterTimer = setInterval(() => {
    loadRoster();
    loadTrending();
  }, 60000);
  tickTimer = setInterval(() => (now.value = Date.now()), 30000);
  unsubscribe = realtime.subscribe(onRealtime);
});
onBeforeUnmount(() => {
  if (rosterTimer) clearInterval(rosterTimer);
  if (tickTimer) clearInterval(tickTimer);
  unsubscribe?.();
});
</script>
