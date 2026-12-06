<template>
  <!-- Huddle in-call bar: shown under a channel header when a call is live in
       that channel. Lists participants (speaking ring + mute glyph) and, for the
       member who's in it, mute + leave; otherwise a Join button. -->
  <div v-if="active" class="border-b-hairline bg-accent/5">
  <div class="flex items-center gap-2 px-3 py-2">
    <!-- Inside the room, "In call" is context enough. Mounted globally (the
         shell hands a roomName), it names the room and is the way back to it —
         the whole point of a bar that follows you is never hunting for the call. -->
    <router-link
      v-if="roomName"
      :to="`/rooms/${roomId}`"
      class="flex items-center gap-1.5 text-accent text-xs font-medium shrink-0 hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
    >
      <Headphones :size="14" /> In call · <span class="truncate max-w-[10rem]">{{ roomName }}</span>
    </router-link>
    <span v-else class="flex items-center gap-1.5 text-accent text-xs font-medium shrink-0">
      <Headphones :size="14" /> In call
    </span>
    <div class="flex items-center gap-1 flex-1 min-w-0 overflow-x-auto no-scrollbar">
      <!-- Each remote participant is a button opening a popover about that person
           (message, profile) and about their audio (volume, connection,
           moderation); the self chip is non-interactive. -->
      <component
        :is="p.isSelf ? 'span' : 'button'"
        v-for="p in participants"
        :key="p.id"
        :type="actionable(p) ? 'button' : undefined"
        class="flex items-center gap-1 shrink-0 rounded-full bg-iron border-hairline pl-0.5 pr-2 py-0.5"
        :class="actionable(p) ? 'cursor-pointer hover:border-accent/60 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent' : ''"
        :title="actionable(p) ? `${p.name} — message, profile & call controls` : p.name"
        @click="actionable(p) ? openMenu(p, $event) : undefined"
      >
        <UserAvatar
          box="w-5 h-5"
          text="text-[10px]"
          :name="p.name"
          :avatar-path="p.avatarPath"
          :ring="p.speaking ? 'ring-2 ring-accent' : ''"
        />
        <span class="text-vellum text-[11px] truncate max-w-[5rem]">{{ p.name }}</span>
        <MicOff v-if="p.muted" :size="11" class="text-ash shrink-0" />
        <template v-if="!p.isSelf">
          <SignalHigh v-if="connLevel(p.id) === 'good'" :size="11" class="shrink-0 text-emerald-400" />
          <SignalMedium v-else-if="connLevel(p.id) === 'fair'" :size="11" class="shrink-0 text-amber-400" />
          <SignalLow v-else-if="connLevel(p.id) === 'poor'" :size="11" class="shrink-0 text-error" />
        </template>
      </component>
    </div>

    <!-- Who fired the clip that's sounding right now. The sound arrives with a
         name on it — an anonymous airhorn is a moderation problem. aria-live so
         a screen reader hears the attribution, not just the noise. -->
    <div aria-live="polite" class="flex items-center gap-1 shrink-0">
      <span
        v-for="np in nowPlayingHere"
        :key="np.key"
        class="flex items-center gap-1 rounded-full bg-accent/15 text-accent-fg text-[11px] px-2 py-0.5"
      >
        <Volume2 :size="11" class="shrink-0" />
        <span class="truncate max-w-[10rem]">{{ np.by ?? "Someone" }} — {{ np.label }}</span>
      </span>
    </div>

    <VoiceParticipantMenu
      v-if="menuPeer && anchorRect"
      :participant="menuPeer"
      :room-id="roomId"
      :can-moderate="canModerate"
      :in-call="joined"
      :anchor="anchorRect"
      @close="closeMenu"
    >
      <!-- Only for somebody in the call: measuring a connection you do not have
           reports "Measuring…" for as long as anyone is willing to watch it. -->
      <template v-if="joined" #connection>
        <div class="border-t border-pewter pt-2 text-xs space-y-0.5">
          <p class="flex justify-between">
            <span class="text-vellum">Connection</span>
            <span :class="menuQuality ? qClass(menuQuality.level) : 'text-ash'">
              {{ menuQuality ? qualityLabel(menuQuality.level) : "Measuring…" }}
            </span>
          </p>
          <template v-if="menuQuality">
            <p class="flex justify-between text-ash">
              <span>Latency</span>
              <span class="tabular-nums">{{ menuQuality.rttMs != null ? Math.round(menuQuality.rttMs) + " ms" : "—" }}</span>
            </p>
            <p class="flex justify-between text-ash">
              <span>Packet loss</span>
              <span class="tabular-nums">{{ menuQuality.lossPct.toFixed(1) }}%</span>
            </p>
            <p v-if="menuQuality.jitterMs != null" class="flex justify-between text-ash">
              <span>Jitter</span>
              <span class="tabular-nums">{{ Math.round(menuQuality.jitterMs) }} ms</span>
            </p>
          </template>
        </div>
      </template>
    </VoiceParticipantMenu>
    <template v-if="joined">
      <span
        v-if="pttMode"
        class="shrink-0 text-ash text-[11px] hidden sm:inline"
        :title="`Push-to-talk: hold ${pttKeyText} to transmit`"
      >
        Hold <kbd class="font-mono text-vellum">{{ pttKeyText }}</kbd>
      </span>
      <VoiceSettingsPanel />
      <button
        type="button"
        class="rounded-md p-1.5 text-vellum hover:bg-slate/60 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        :aria-label="board ? 'Hide soundboard' : 'Show soundboard'"
        :aria-expanded="board"
        @click="board = !board"
      >
        <Music :size="16" />
      </button>
      <button
        v-if="videoAllowed"
        type="button"
        class="shrink-0 p-1 rounded focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        :class="cameraOn ? 'text-accent' : 'text-vellum hover:text-parchment'"
        :aria-pressed="cameraOn"
        :title="cameraOn ? 'Turn camera off' : 'Turn camera on'"
        @click="onCamera"
      >
        <Video v-if="cameraOn" :size="15" />
        <VideoOff v-else :size="15" />
      </button>
      <!-- Sharing is one-at-a-time per room, so the button says which of the
           three states you are in rather than pretending it is a toggle. -->
      <button
        v-if="shareAllowed"
        type="button"
        class="shrink-0 p-1 rounded focus:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-40 disabled:cursor-not-allowed"
        :class="sharingHere ? 'text-accent' : 'text-vellum hover:text-parchment'"
        :disabled="shareBusy || (shareOwner !== null && !sharingHere)"
        :title="shareTitle"
        @click="onShare"
      >
        <ScreenShare :size="15" />
      </button>
      <button
        type="button"
        class="shrink-0 p-1 rounded text-vellum hover:text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        :title="muted ? 'Unmute' : 'Mute'"
        @click="toggleMute"
      >
        <MicOff v-if="muted" :size="15" />
        <Mic v-else :size="15" />
      </button>
      <button
        type="button"
        class="shrink-0 flex items-center gap-1 rounded-full bg-error/15 text-error-fg text-xs px-2 py-1 hover:bg-error/25 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        @click="leaveCall"
      >
        <PhoneOff :size="13" /> Leave
      </button>
    </template>
    <button
      v-else
      type="button"
      class="shrink-0 flex items-center gap-1 rounded-full bg-accent text-oncolor text-xs px-2.5 py-1 hover:brightness-110 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
      @click="join"
    >
      <Headphones :size="13" /> Join
    </button>
  </div>
    <CallVideoGrid v-if="joined" :participants="participants" />

    <!-- Somebody else is sharing. Opt-IN, because in a peer-to-peer call their
         connection carries a separate copy for every person watching — this is
         the one place in the app where looking at something costs someone else
         something. -->
    <div
      v-if="joined && shareOwner && !sharingHere"
      class="flex items-center gap-2 px-3 pb-2 text-xs"
    >
      <span class="text-vellum truncate">{{ sharerName }} is sharing their screen</span>
      <button
        type="button"
        class="shrink-0 rounded-full px-2 py-0.5 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        :class="watching ? 'bg-slate text-vellum' : 'bg-accent text-oncolor'"
        @click="watchShare(!watching)"
      >
        {{ watching ? "Stop watching" : "Watch" }}
      </button>
      <span v-if="shareRefusal()" class="text-ash truncate" role="status">
        {{ shareRefusal() }}
      </span>
    </div>

    <!-- The presenter's own view of who is watching. Each viewer is an upload
         off their connection, so removing one is theirs to do — not a
         moderator's. -->
    <div v-if="joined && sharingHere && watchers.length" class="flex flex-wrap items-center gap-2 px-3 pb-2 text-xs">
      <span class="text-vellum">Watching:</span>
      <span
        v-for="id in watchers"
        :key="id"
        class="inline-flex items-center gap-1 rounded-full bg-slate px-2 py-0.5 text-parchment"
      >
        {{ nameOf(id) }}
        <button
          type="button"
          class="text-ash hover:text-error focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
          :aria-label="`Stop sharing with ${nameOf(id)}`"
          @click="dropViewer(id)"
        >
          <X :size="11" />
        </button>
      </span>
    </div>

    <!-- Under the strip, not in it: a grid of buttons inside a one-line bar
         would push the conversation down for everyone who never opens one. -->
    <div v-if="joined && board" class="px-3 pb-2">
      <SoundboardPanel :room-id="roomId" />
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue";
import {
  Headphones, Mic, MicOff, Music, PhoneOff, ScreenShare, SignalHigh, SignalLow,
  SignalMedium, Video, VideoOff, Volume2, X,
} from "lucide-vue-next";
import CallVideoGrid from "./CallVideoGrid.vue";
import UserAvatar from "./UserAvatar.vue";
import SoundboardPanel from "./SoundboardPanel.vue";
import VoiceSettingsPanel from "./VoiceSettingsPanel.vue";
import VoiceParticipantMenu from "./VoiceParticipantMenu.vue";
import { voicePrefs, keyLabel } from "../stores/voicePrefs";
import { soundboard } from "../stores/soundboard";
import { useSessionStore } from "../stores/session";
import { useConfigStore } from "../stores/config";
import {
  callParticipants,
  connectionOf,
  inCall,
  isCallActive,
  isCameraOn,
  isMuted,
  isWatchingShare,
  joinCall,
  leaveCall,
  setCamera,
  dropViewer,
  shareOwnerId,
  shareRefusal,
  shareWatcherIds,
  startShare,
  stopShare,
  toggleMute,
  watchShare,
  type CallParticipant,
  type QualityLevel,
} from "../stores/voiceCall";

// `canModerate` is supplied by the parent (it knows this room's role): a site
// admin or this room's admin. Server enforces the same rule, so passing it wrong
// only mis-renders buttons — it can't grant the power. `roomName` marks the bar
// as mounted outside its room (the shell) and doubles as the link back.
const props = defineProps<{ roomId: string; canModerate?: boolean; roomName?: string }>();
const session = useSessionStore();
const config = useConfigStore();

// Only surfaces when voice is enabled site-wide (admin toggle) AND a call is live.
const active = computed(() => config.config?.voice_enabled === true && isCallActive(props.roomId));
const participants = computed(() => callParticipants(props.roomId));

/**
 * Whether pressing this face would do anything. Every remote one does.
 *
 * The menu carries Message and View profile, which work from anywhere, so the
 * face always opens. What is INSIDE is gated: volume on `inCall`, because it
 * acts on a peer connection that only exists once you have joined, and kick
 * and force-mute on the capability.
 */
function actionable(p: { isSelf: boolean }): boolean {
  return !p.isSelf;
}

// Both ride the voice call, and the server has already ANDed them with
// voice_enabled — a camera button on a call that cannot happen is a button
// that lies.
const videoAllowed = computed(() => config.config?.video_enabled === true);
const shareAllowed = computed(() => config.config?.screenshare_enabled === true);
const cameraOn = computed(() => isCameraOn());
const shareOwner = computed(() => shareOwnerId());
const sharingHere = computed(() => shareOwner.value === session.user?.id);
const watching = computed(() => isWatchingShare());
const shareBusy = ref(false);
const watchers = computed(() => shareWatcherIds());

function nameOf(id: string): string {
  return participants.value.find((p) => p.id === id)?.name ?? "Someone";
}
const sharerName = computed(
  () => participants.value.find((p) => p.id === shareOwner.value)?.name ?? "Someone",
);
const shareTitle = computed(() => {
  if (sharingHere.value) return "Stop sharing your screen";
  if (shareOwner.value) return `${sharerName.value} is already sharing`;
  return "Share your screen";
});

async function onCamera() {
  await setCamera(!cameraOn.value);
}

/**
 * Start or stop sharing.
 *
 * The still-or-moving question is asked HERE rather than guessed, because the
 * two want opposite trades — a spreadsheet wants resolution and few frames, a
 * game wants the reverse — and only the person sharing knows which they have.
 * A confirm() is a blunt instrument, but it is one tap on the way to a browser
 * picker that is about to appear anyway, and the wrong answer is a share that
 * looks like a slideshow.
 */
async function onShare() {
  if (shareBusy.value) return;
  if (sharingHere.value) {
    await stopShare();
    return;
  }
  const moving = window.confirm(
    "Is this mostly moving picture — a game or a video?\n\n" +
      "OK: smooth motion at a lower resolution.\n" +
      "Cancel: sharp text and detail, fewer frames per second.",
  );
  shareBusy.value = true;
  try {
    await startShare(moving ? "motion" : "detail");
  } finally {
    shareBusy.value = false;
  }
}
const joined = computed(() => inCall(props.roomId));
const muted = computed(() => isMuted());
const canModerate = computed(() => props.canModerate === true);
const pttMode = computed(() => voicePrefs.inputMode === "ptt");
const pttKeyText = computed(() => keyLabel(voicePrefs.pttKey));
// Clips sounding in THIS room's call (playback itself is gated to in-call
// connections, so a chip here always accompanies actual audio).
const nowPlayingHere = computed(() =>
  soundboard.nowPlaying.filter((n) => n.room_id === props.roomId),
);

// Per-participant controls popover. Anchor to the clicked chip's rect; toggle
// off if the same chip is clicked again.
const menuPeerId = ref<string | null>(null);
// Read LIVE rather than frozen at the click: mute, speaking and the @handle all
// move while the popover is open, and the handle in particular arrives with the
// server roster, which can land after the mesh already knew the person's name.
const menuPeer = computed(
  () => participants.value.find((p) => p.id === menuPeerId.value) ?? null,
);
// Collapsed by default: the call bar is a strip, and a grid of buttons living
// in it permanently would push the conversation down for everyone who never
// uses one.
const board = ref(false);
const anchorRect = ref<DOMRect | null>(null);

function openMenu(p: CallParticipant, e: MouseEvent) {
  if (menuPeerId.value === p.id) {
    closeMenu();
    return;
  }
  anchorRect.value = (e.currentTarget as HTMLElement).getBoundingClientRect();
  menuPeerId.value = p.id;
}
function closeMenu() {
  menuPeerId.value = null;
  anchorRect.value = null;
}

// Close the popover if its participant leaves the call (or is kicked).
watch(participants, (list) => {
  if (menuPeerId.value && !list.some((p) => p.id === menuPeerId.value)) closeMenu();
});

// Connection quality — at-a-glance signal icon on the chip, detail in the menu.
function connLevel(id: string): QualityLevel | undefined {
  return connectionOf(id)?.level;
}
const menuQuality = computed(() =>
  menuPeer.value ? connectionOf(menuPeer.value.id) : undefined,
);
function qClass(level: QualityLevel): string {
  return level === "good" ? "text-emerald-400" : level === "fair" ? "text-amber-400" : "text-error";
}
function qualityLabel(level: QualityLevel): string {
  return level === "good" ? "Good" : level === "fair" ? "Fair" : "Poor";
}

function join() {
  if (!session.user) return;
  joinCall(props.roomId, {
    id: session.user.id,
    name: session.user.display_name,
    avatarPath: session.user.avatar_path,
  });
}
</script>

