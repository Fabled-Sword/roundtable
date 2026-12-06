<template>
  <!-- A room's pins, shared links and settings.
       The room's members are in the roster (MemberRail), sectioned beside the
       rest of the community. This is the room's own half: things you DO to a
       room rather than people you can see in it, none of which needs to be
       resident. RoomView opens it as a slide-over from the channel header, at
       every width. -->
  <section
    v-if="room"
    class="flex flex-1 min-h-0 flex-col bg-iron border-hairline rounded-md overflow-y-auto no-scrollbar"
    aria-label="Conversation info"
  >
    <div class="p-3 border-b-hairline flex items-start gap-2">
      <div class="min-w-0 flex-1">
        <h3 class="text-parchment font-medium truncate">{{ roomTitle(room) }}</h3>
        <p class="text-ash text-xs mt-0.5">
          {{ room.kind === "dm" ? "Direct message" : `${room.members.length} members` }}
        </p>
      </div>
      <button
        v-if="dismissible"
        type="button"
        class="shrink-0 text-ash hover:text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
        title="Close room info"
        @click="emit('close')"
      >
        <X :size="16" />
      </button>
    </div>

    <div v-if="pinnedMessages.length" class="p-3 border-b-hairline">
      <p class="text-vellum text-[11px] font-medium uppercase tracking-wide mb-2 flex items-center gap-1">
        <Pin :size="10" /> Pinned
      </p>
      <ul class="space-y-1.5">
        <li v-for="pm in pinnedMessages" :key="pm.id">
          <button
            type="button"
            class="w-full text-left text-xs min-w-0 hover:opacity-80 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
            @click="jumpToMessage(rid, pm.id)"
          >
            <span class="text-accent">{{ pm.author?.display_name ?? "unknown" }}:</span>
            <span class="text-vellum"> {{ stripHtml(pm.body_html) }}</span>
          </button>
        </li>
      </ul>
    </div>

    <div v-if="links.length" class="p-3 border-b-hairline">
      <p class="text-vellum text-[11px] font-medium uppercase tracking-wide mb-2">Shared links</p>
      <ul class="space-y-1.5">
        <li v-for="(l, i) in links" :key="i">
          <a
            :href="l.href"
            target="_blank"
            rel="noopener noreferrer"
            class="block text-accent text-xs truncate hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
            :title="l.href"
          >
            {{ l.text }}
          </a>
        </li>
      </ul>
    </div>

    <!-- With no pins and no links, everything above this line is absent and the
         panel would open on its settings with no explanation of what else it is
         for. Say what would be here. -->
    <p v-if="!pinnedMessages.length && !links.length" class="p-3 border-b-hairline text-ash text-xs">
      Nothing pinned yet, and no links shared. Pin a message from its menu and it turns up here.
    </p>

    <div class="mt-auto p-3 border-t-hairline flex flex-col gap-1.5">
      <!-- Three settings, spelled out. This panel has the room for the hint
           each one needs; the rail's context menu carries the same three
           labels without them. -->
      <p class="text-vellum text-[11px] font-medium uppercase tracking-wide">Notify me about</p>
      <button
        v-for="level in NOTIFY_LEVELS"
        :key="level.value"
        type="button"
        class="flex items-start gap-2 text-left rounded px-1 py-0.5 hover:bg-slate focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        :class="room.notify_level === level.value ? 'text-accent' : 'text-vellum hover:text-parchment'"
        :aria-pressed="room.notify_level === level.value"
        @click="chooseLevel(level.value)"
      >
        <Check :size="14" class="mt-0.5 shrink-0" :class="room.notify_level === level.value ? '' : 'opacity-0'" />
        <span class="min-w-0">
          <span class="block text-xs">{{ level.label }}</span>
          <span class="block text-ash text-[11px]">{{ level.hint }}</span>
        </span>
      </button>
      <button
        v-if="canLeave(room)"
        type="button"
        class="flex items-center gap-2 text-left text-vellum text-xs hover:text-error focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
        @click="leave"
      >
        <LogOut :size="14" /> Leave conversation
      </button>
      <!-- A space's channel is not a thing you belong to on its own. This panel
           has the room to say WHY the button people expect isn't here, which
           the rail's context menu doesn't — so it says it, and then points at
           the door that does exist. -->
      <template v-else-if="room.group_id">
        <p class="text-ash text-[11px]">
          This channel comes with {{ room.group_name ?? "its space" }}. Leaving the space
          leaves all of its channels.
        </p>
        <RouterLink
          :to="`/groups/${room.group_id}`"
          class="flex items-center gap-2 text-left text-vellum text-xs hover:text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
        >
          <LogOut :size="14" />
          <span class="truncate">Leave {{ room.group_name ?? "space" }}…</span>
        </RouterLink>
      </template>
      <!-- An everyone-room: nothing to reach for, so say so instead of leaving
           a gap where everybody expects a Leave button. Nobody
           should have to click Leave to discover a room can't be left. -->
      <p v-else class="text-ash text-[11px]">
        Every member is in this channel, so there's no leaving it. The levels above decide
        how loud it is.
      </p>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, inject, ref, watch } from "vue";
import { useRouter } from "vue-router";
import { Check, LogOut, Pin, X } from "lucide-vue-next";
import { chatApi, type RoomLink } from "../api/chat";
import { CHAT_KEY, type ChatApi } from "../composables/useChat";
import { stripHtml } from "../utils/html";
import { jumpToMessage } from "../utils/messageJump";
import { NOTIFY_LEVELS, type NotifyLevel } from "../utils/notifyLevel";
import { canLeave } from "../utils/roomLeave";

// `roomId` is nullable because callers hand it straight through from the route:
// no room open, no panel. `dismissible` draws the close affordance — this is
// only ever opened as a slide-over now, so it is always passed, but the prop
// stays because a panel that cannot be closed is a different component.
const props = defineProps<{ roomId?: string | null; dismissible?: boolean }>();
const emit = defineEmits<{ close: [] }>();

const router = useRouter();
const chat = inject(CHAT_KEY) as ChatApi;
const { rooms, pinnedMessages, roomTitle, setNotifyLevel, leaveRoom, sendTick } = chat;

// One definite string for the template to hand to the jump helper, so nothing
// downstream has to re-prove that a room is open.
const rid = computed(() => props.roomId ?? "");
const room = computed(() => (rid.value ? rooms.value.find((r) => r.id === rid.value) ?? null : null));

// Links shared in the room — server-side across the whole history, deduped.
const links = ref<RoomLink[]>([]);
async function loadLinks(id: string) {
  if (!id) {
    links.value = [];
    return;
  }
  try {
    const res = await chatApi.links(id);
    links.value = res.data.items;
  } catch {
    links.value = [];
  }
}
// Reload on room change, and when this client sends — posting a link and not
// seeing it in the list is the one case where staleness is obvious.
watch([rid, sendTick], () => loadLinks(rid.value), { immediate: true });

async function chooseLevel(level: NotifyLevel) {
  if (room.value) await setNotifyLevel(room.value.id, level);
}
async function leave() {
  const r = room.value;
  if (!r) return;
  if (!window.confirm(`Leave ${roomTitle(r)}?`)) return;
  await leaveRoom(r.id);
  await router.push("/");
}
</script>
