<template>
  <!-- Teleported to body and fixed-positioned from the clicked chip's rect: the
       call bar's chip row is an overflow scroller, which would otherwise clip an
       in-flow popover. -->
  <teleport to="body">
    <div class="fixed inset-0 z-40" @click="emit('close')"></div>
    <div
      role="menu"
      :aria-label="`${participant.name} controls`"
      class="fixed z-50 w-60 bg-iron border border-pewter rounded-lg shadow-lg p-3 text-sm space-y-3"
      :style="style"
      @keydown.escape="emit('close')"
    >
      <div class="flex items-center gap-2">
        <UserAvatar
          box="w-6 h-6"
          text="text-[11px]"
          :name="participant.name"
          :avatar-path="participant.avatarPath"
        />
        <div class="min-w-0">
          <p class="text-parchment font-medium truncate">{{ participant.name }}</p>
          <p v-if="participant.handle" class="text-ash text-xs truncate">@{{ participant.handle }}</p>
        </div>
      </div>

      <!-- How loudly THIS device plays that person, which only means anything
           once there is a peer connection carrying them. Somebody who has not
           joined sees who is in the call and nothing more;
           a slider that moved nothing would be worse than absent. -->
      <label v-if="inCall" class="block space-y-1">
        <span class="flex items-center justify-between text-vellum text-xs">
          <span>Volume</span>
          <span class="text-ash tabular-nums">{{ volumePct }}%</span>
        </span>
        <input
          type="range"
          min="0"
          max="150"
          step="5"
          :value="volumePct"
          class="w-full accent-accent focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
          :aria-label="`Volume for ${participant.name}`"
          @input="onVolume"
        />
      </label>

      <!-- Connection detail is filled in by the connection-quality step (4/4). -->
      <slot name="connection" />

      <!-- The PERSON, not their audio. A call is the third place you see
           somebody's face (after the transcript and the member rail) and was the
           last one with no route to them. Above the moderation row on purpose:
           these are what any member can do, and the destructive pair stays last
           where a slip is least likely to land on it. -->
      <div class="flex items-center gap-2 pt-1 border-t border-pewter">
        <button
          type="button"
          role="menuitem"
          class="flex items-center gap-1 rounded px-2 py-1 text-xs text-vellum hover:text-parchment hover:bg-slate focus:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-50"
          :disabled="opening"
          @click="message"
        >
          <MessageSquare :size="13" /> {{ opening ? "Opening…" : "Message" }}
        </button>
        <button
          type="button"
          role="menuitem"
          class="flex items-center gap-1 rounded px-2 py-1 text-xs text-vellum hover:text-parchment hover:bg-slate focus:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-50"
          :disabled="!participant.handle"
          :title="participant.handle ? undefined : 'Still finding out who this is'"
          @click="viewProfile"
        >
          <User :size="13" /> Profile
        </button>
      </div>
      <p v-if="error" class="text-error text-xs" role="alert">{{ error }}</p>

      <div v-if="canModerate" class="flex items-center gap-2 pt-1 border-t border-pewter">
        <button
          type="button"
          class="flex items-center gap-1 rounded px-2 py-1 text-xs text-vellum hover:text-parchment hover:bg-slate focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          @click="onForceMute"
        >
          <VolumeX :size="13" /> Mute
        </button>
        <button
          type="button"
          class="flex items-center gap-1 rounded px-2 py-1 text-xs text-error-fg hover:bg-error/15 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          @click="onKick"
        >
          <UserX :size="13" /> Remove
        </button>
      </div>
    </div>
  </teleport>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { useRouter } from "vue-router";
import { useOpenDm } from "../composables/useOpenDm";
import { MessageSquare, User, UserX, VolumeX } from "lucide-vue-next";
import UserAvatar from "./UserAvatar.vue";
import type { CallParticipant } from "../stores/voiceCall";
import { kickParticipant, forceMuteParticipant, setPeerOutputVolume } from "../stores/voiceCall";
import { getPeerVolume } from "../stores/voicePrefs";

const props = defineProps<{
  participant: CallParticipant;
  roomId: string;
  canModerate: boolean;
  /** Whether the viewer is in this call. Gates everything that acts on audio;
   *  moderation is server-side and works either way. */
  inCall: boolean;
  anchor: DOMRect;
}>();
const emit = defineEmits<{ close: [] }>();

const router = useRouter();
const { openDm, opening, error } = useOpenDm();

const volumePct = computed(() => Math.round(getPeerVolume(props.participant.id) * 100));

// Fixed-position the menu just below the chip, clamped into the viewport so it
// never spills off the right edge or the bottom.
const style = computed(() => {
  const MENU_W = 240;
  const left = Math.max(8, Math.min(props.anchor.left, window.innerWidth - MENU_W - 8));
  const top = Math.min(props.anchor.bottom + 6, window.innerHeight - 8);
  return { left: `${left}px`, top: `${top}px` };
});

// Find-or-create, shared with the person menu, the member rail and the profile
// — the server hands back the existing two-person room when there is one, so
// calling somebody twice never leaves a second empty thread behind.
function message() {
  return openDm(props.participant.id, () => emit("close"));
}

function viewProfile() {
  if (!props.participant.handle) return;
  emit("close");
  router.push(`/u/${props.participant.handle}`);
}

function onVolume(e: Event) {
  setPeerOutputVolume(props.participant.id, Number((e.target as HTMLInputElement).value) / 100);
}
function onForceMute() {
  forceMuteParticipant(props.roomId, props.participant.id);
  emit("close");
}
function onKick() {
  kickParticipant(props.roomId, props.participant.id);
  emit("close");
}
</script>
