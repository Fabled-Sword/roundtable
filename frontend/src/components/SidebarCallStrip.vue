<template>
  <!-- The live call, parked at the foot of the left rail so its controls have one
       permanent address instead of appearing wherever the last layout put them.
       Compact by necessity at this width: who you're with, mute, and leave. The
       room you're calling from renders the full bar (participants, soundboard,
       per-peer volume) — this is the away-from-it version, and the label walks
       you back. -->
  <div v-if="call" class="shrink-0 border-t-hairline bg-accent/5 px-2 py-2">
    <router-link
      :to="`/rooms/${call.id}`"
      class="flex items-center gap-1.5 min-w-0 text-accent text-xs font-medium hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
    >
      <Headphones :size="13" class="shrink-0" />
      <span class="truncate">{{ call.name }}</span>
    </router-link>
    <!-- Who you are with, not just how many. This is YOUR call, so the mesh
         already knows who is talking and the ring costs nothing — the honest
         place for it, unlike a roster shown to somebody outside the call, who
         has no audio from anyone and could never light one. -->
    <div v-if="call.faces.length" class="mt-1.5 flex items-center gap-1">
      <UserAvatar
        v-for="p in call.faces"
        :key="p.id"
        box="w-5 h-5"
        text="text-[9px]"
        :name="p.name"
        :avatar-path="p.avatarPath"
        :ring="p.speaking ? 'ring-2 ring-accent' : ''"
        :title="p.name"
      />
      <span v-if="call.more > 0" class="text-ash text-[10px] tabular-nums">+{{ call.more }}</span>
    </div>
    <div class="mt-1.5 flex items-center gap-1.5">
      <span class="text-ash text-[11px] flex-1 min-w-0 truncate">
        {{ call.count === 1 ? "Just you" : `${call.count} in call` }}
      </span>
      <button
        type="button"
        class="shrink-0 p-1 rounded text-vellum hover:text-parchment hover:bg-slate focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        :title="muted ? 'Unmute' : 'Mute'"
        :aria-label="muted ? 'Unmute' : 'Mute'"
        @click="toggleMute"
      >
        <MicOff v-if="muted" :size="14" />
        <Mic v-else :size="14" />
      </button>
      <button
        type="button"
        class="shrink-0 flex items-center gap-1 rounded-md bg-error/15 text-error-fg text-[11px] px-1.5 py-1 hover:bg-error/25 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        @click="leaveCall"
      >
        <PhoneOff :size="12" /> Leave
      </button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, inject } from "vue";
import { Headphones, Mic, MicOff, PhoneOff } from "lucide-vue-next";
import { CHAT_KEY, type ChatApi } from "../composables/useChat";
import UserAvatar from "./UserAvatar.vue";
import { activeCallRoomId, callParticipants, isMuted, leaveCall, toggleMute } from "../stores/voiceCall";

const chat = inject(CHAT_KEY) as ChatApi;

const muted = computed(() => isMuted());
// The rail is 15rem wide, so the faces are capped and the rest become a number.
// A row that wraps to three lines would push the controls off the bottom of the
// only place they have a permanent address.
const MAX_FACES = 5;

const call = computed(() => {
  const id = activeCallRoomId();
  if (!id) return null;
  const room = chat.rooms.value.find((r) => r.id === id);
  const people = callParticipants(id);
  return {
    id,
    name: room ? chat.roomTitle(room) : "Voice call",
    count: people.length,
    faces: people.slice(0, MAX_FACES),
    more: Math.max(0, people.length - MAX_FACES),
  };
});
</script>
