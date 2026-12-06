<template>
  <!-- The one conversation surface: pinned (optional) + message timeline +
       typing + edit field + reply banner + composer. Used by both the full-page
       the open room, driven by the app-wide shared chat instance. -->
  <div
    class="relative flex flex-col flex-1 min-h-0"
    @dragenter="onDragEnter"
    @dragover.prevent
    @dragleave="onDragLeave"
    @drop.prevent="onDrop"
  >
    <!-- Drop a file ANYWHERE in the conversation, not onto the one-line box at
         the bottom of it. The composer could already take a dropped picture,
         which meant the feature existed and was the size of a text field —
         findable only by somebody who already knew.

         pointer-events-none, or the overlay would become the drop target the
         moment it appeared and swallow the drop that summoned it. -->
    <div
      v-if="dragging"
      class="absolute inset-0 z-30 pointer-events-none flex items-center justify-center rounded-lg border-2 border-dashed border-accent bg-obsidian/70"
      aria-hidden="true"
    >
      <p class="text-parchment text-sm font-medium">Drop to attach</p>
    </div>

    <div
      v-if="showPinned && pinned.length"
      class="border-b-hairline bg-iron/60 px-3 py-1.5 max-h-24 overflow-y-auto shrink-0"
    >
      <p class="text-vellum text-[11px] font-medium uppercase tracking-wide mb-1 flex items-center gap-1">
        <Pin :size="10" /> Pinned
      </p>
      <ul class="space-y-1">
        <li v-for="pm in pinned" :key="pm.id">
          <button
            type="button"
            class="w-full text-left text-xs flex gap-1 min-w-0 hover:opacity-80 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
            @click="jumpTo(pm.id)"
          >
            <span class="text-accent shrink-0">{{ pm.author?.display_name ?? "unknown" }}:</span>
            <span class="text-vellum truncate min-w-0">{{ stripHtml(pm.body_html) }}</span>
          </button>
        </li>
      </ul>
    </div>

    <!-- Wraps the scroller so the return pill can float over it. The scroller
         keeps its own sizing; this only supplies the positioning context. -->
    <div class="relative flex-1 min-h-0 flex flex-col">
      <div
        ref="scroller"
        class="flex-1 overflow-y-auto py-2 min-h-0"
        @scroll.passive="onScroll"
        @click="focusFromBlank"
      >
        <div v-if="hasMore" class="text-center">
          <button type="button" class="text-ash text-xs hover:text-vellum py-2" @click="loadOlder">Load earlier</button>
        </div>
        <template v-for="(m, i) in messages" :key="m.id">
          <!-- A break in time, said out loud. Drawn before the message that
               opens the new stretch, so the reader meets the marker on the way
               in rather than discovering it under the last thing they read. -->
          <div
            v-if="needsDivider(messages[i - 1] ?? null, m)"
            class="flex items-center gap-2 px-3 py-2"
            role="separator"
          >
            <span class="h-px flex-1 bg-pewter"></span>
            <span class="text-vellum text-[11px] font-medium uppercase tracking-wide shrink-0">{{ dividerLabel(m.created_at) }}</span>
            <span class="h-px flex-1 bg-pewter"></span>
          </div>
          <!-- Where you left off. Anchored to the boundary captured when the room
               opened, so it stays put while you read rather than sliding down
               ahead of every message that arrives. -->
          <div
            v-if="m.id === chat.firstUnread.value"
            :id="unreadDomId"
            class="flex items-center gap-2 px-3 py-1"
            role="separator"
            aria-label="New messages"
          >
            <span class="h-px flex-1 bg-accent/60"></span>
            <span class="text-accent text-[10px] uppercase tracking-wide">New</span>
            <span class="h-px flex-1 bg-accent/60"></span>
          </div>
          <!-- A long silence on the same day, shown as room rather than a
               rule (utils/messageGroups isPause). -->
          <div v-if="isPause(messages[i - 1] ?? null, m)" class="h-6" aria-hidden="true"></div>
          <ChatMessage
            :id="`${domId(m.id)}`"
            :message="m"
            :grouped="isGrouped(i)"
            :autoplay="autoplays(i, messages.length, reducedMotion)"
            :self-id="chat.selfId.value"
            :is-admin="chat.isAdmin.value"
            :can-pin="canModerate"
            @edit="chat.startEdit"
            @delete="chat.onDelete"
            @admin-delete="chat.onAdminDelete"
            @promote="onPromote"
            @forward="forwardFor = $event"
            @reply="startReply"
            @pin="togglePin"
            @jump="jumpTo"
          />
          <p
            v-if="showSeen && m.id === chat.lastOwnMessageId.value && chat.seenLabel.value"
            class="px-3 pb-1 text-ash text-[11px] text-right"
          >
            {{ chat.seenLabel.value }}
          </p>
        </template>
        <p v-if="typingLabel" class="px-3 py-1 text-ash text-xs italic">{{ typingLabel }}</p>
      </div>

      <!-- The way back. A jump moves you somewhere you didn't scroll to, and
           without this the only route home is to scroll until the conversation
           looks familiar again — which in a busy room it never quite does. -->
      <button
        v-if="returnTo"
        type="button"
        class="absolute bottom-3 left-1/2 -translate-x-1/2 flex items-center gap-1.5 rounded-full bg-iron border-hairline shadow-lg px-3 py-1.5 text-xs text-vellum hover:text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        @click="goBack"
      >
        <CornerDownRight :size="12" class="shrink-0 rotate-180" />
        Back to where you were
      </button>
      <!-- The way down. This room deliberately stops following the conversation
           once you scroll back — otherwise the first thing anyone says drags you
           off the unread line — and the cost of that is a reader with no way
           home and no idea anything arrived. The count is what has landed since
           you left the tail, not what is unread: opening the room marked it
           read, and what is waiting for you is the rail's question.

           Yields to the return chip, which is a promise about a trip you chose
           to take; two of these in one corner is how a corner gets ugly. -->
      <button
        v-if="!atTail && !returnTo && !jumpNote"
        type="button"
        class="absolute bottom-3 left-1/2 -translate-x-1/2 flex items-center gap-1.5 rounded-full bg-iron border-hairline shadow-lg px-3 py-1.5 text-xs text-vellum hover:text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        :aria-label="missedLabel"
        @click="goToLatest"
      >
        <ChevronDown :size="12" class="shrink-0" />
        {{ missedLabel }}
      </button>
      <!-- Said out loud rather than by doing nothing: the jump is bounded, and a
           silent no-op reads as a broken button. -->
      <p
        v-if="jumpNote"
        class="absolute bottom-3 left-1/2 -translate-x-1/2 rounded-full bg-iron border-hairline shadow-lg px-3 py-1.5 text-xs text-ash"
        role="status"
      >
        {{ jumpNote }}
      </p>
    </div>

    <!-- Replying to somebody. Not shown while editing: an edit answers nobody,
         and a reply banner over it would be describing a different message. -->
    <div
      v-if="replyingTo && !editingHere"
      class="px-3 py-1.5 border-t-hairline flex items-center gap-2 bg-slate/30 text-xs"
    >
      <CornerUpLeft :size="12" class="text-ash shrink-0" />
      <span class="text-ash shrink-0">Replying to {{ replyingTo.author?.display_name ?? "unknown" }}:</span>
      <span class="text-vellum truncate min-w-0">{{ replyPreview }}</span>
      <button
        type="button"
        class="ml-auto shrink-0 text-ash hover:text-vellum focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
        aria-label="Cancel reply"
        @click="replyingTo = null"
      >
        <X :size="12" />
      </button>
    </div>
    <!-- Asking is a mode, not a field: a poll replaces the composer while
         you build it, because half a poll and half a message is neither. -->
    <PollComposer
      v-if="askingPoll"
      ref="pollComposerRef"
      @cancel="askingPoll = false"
      @send="onSendPoll"
    />
    <!-- One composer, two jobs. What writes a message and what rewrites it
         have to understand the same things: a plain text box for editing would
         quietly drop the message's mentions, pictures and attachments. -->
    <ChatComposer
      v-else
      ref="composerRef"
      :room-id="roomId"
      :editing="editingHere"
      :can-edit-last="!!lastOwnHere"
      @send="onSendWithReply"
      @save-edit="chat.saveEdit"
      @cancel-edit="chat.editing.value = null"
      @edit-last="onEditLast"
      @ask-poll="askingPoll = true"
      @keydown.capture="chat.pingTyping(roomId)"
    />

    <PinScheduleDialog
      v-if="pinDialogFor"
      noun="message"
      :submitting="pinSubmitting"
      @confirm="confirmPin"
      @close="pinDialogFor = null"
    />

    <!-- Naming this stretch of conversation so it gets a durable home in the
         stream. The message clicked is a pivot into its session, not a bound. -->
    <PromoteDialog
      v-if="promoteFor"
      :room-id="roomId"
      :message="promoteFor"
      @promoted="onPromoted"
      @close="promoteFor = null"
    />

    <!-- Relaying somebody's words into another conversation. Unlike a promotion
         this does NOT take you there: forwarding is usually done in passing, and
         yanking the reader out of the room they were reading would cost more
         than the trip is worth. The line below is the receipt instead. -->
    <ForwardDialog
      v-if="forwardFor"
      :message="forwardFor"
      @sent="onForwarded"
      @close="forwardFor = null"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, inject, nextTick, ref, watch } from "vue";
import { ChevronDown, CornerDownRight, CornerUpLeft, Pin, X } from "lucide-vue-next";
import type { ChatMessage as Msg, ChatRoom } from "../api/chat";
import type { PinWindow } from "../api/pins";
import type { PollDraft } from "../api/chat";
import type { TipTapDoc } from "../api/posts";
import { CHAT_KEY, type ChatApi } from "../composables/useChat";
import { dragHasFiles } from "../utils/imagePaste";
import { stripHtml } from "../utils/html";
import { countAfter, jumpToMessage, messageDomId } from "../utils/messageJump";
import { lastOwnMessage } from "../utils/ownMessage";
import { continuesGroup, dividerLabel, isPause, needsDivider } from "../utils/messageGroups";
import { autoplays } from "../utils/autoplayWindow";
import { useMediaQuery } from "../composables/useMediaQuery";
import ForwardDialog from "./ForwardDialog.vue";
import PromoteDialog from "./PromoteDialog.vue";
import PollComposer from "./PollComposer.vue";
import ChatComposer from "./ChatComposer.vue";
import ChatMessage from "./ChatMessage.vue";
import PinScheduleDialog from "./PinScheduleDialog.vue";
import { useRouter } from "vue-router";

const props = withDefaults(
  defineProps<{ roomId: string; showPinned?: boolean; showSeen?: boolean; idPrefix?: string }>(),
  { showPinned: false, showSeen: false, idPrefix: "msg" },
);

const emit = defineEmits<{ sent: [] }>();

const chat = inject(CHAT_KEY) as ChatApi;
const router = useRouter();

// The message a promotion is being composed around (null = dialog closed).
const promoteFor = ref<Msg | null>(null);
function onPromote(m: Msg) {
  promoteFor.value = m;
}

// The message being forwarded, or null. Kept beside promoteFor: both are "act on
// this message somewhere else", and both open a dialog rather than a menu.
const forwardFor = ref<Msg | null>(null);
// Forwarding does not navigate (see the dialog), so the only evidence it worked
// is this line — reusing the note the jump control already uses rather than
// inventing a second transient message in the same component.
function onForwarded(room: ChatRoom) {
  note(`Forwarded to ${chat.roomTitle(room)}.`);
}
// A promotion lands in the stream, not in this room — take the user to it so the
// result of what they just did is visible rather than silently elsewhere.
function onPromoted() {
  router.push("/");
}

const thread = computed(() => chat.threadOf(props.roomId));
const messages = computed(() => thread.value?.messages ?? []);
// Asked once for the whole transcript rather than per message, and reactive:
// a reader who turns the OS setting on mid-session stops the next repaint
// from starting anything new. Already-playing pictures keep going — see the
// autoplay watch in EmojiHtml for why stopping them would be the ruder move.
const reducedMotion = useMediaQuery("(prefers-reduced-motion: reduce)");

/**
 * Whether message [i] hangs under the name above it.
 *
 * The rule itself is in utils/messageGroups.ts, shared with the phone. The one
 * thing decided HERE is the unread boundary: the "New" separator draws a line
 * across the transcript, and a group must not span it — otherwise the messages
 * below the line arrive with no name on them, which is the half of the run a
 * returning reader is actually here to read.
 */
function isGrouped(i: number): boolean {
  const m = messages.value[i];
  if (!m || m.id === chat.firstUnread.value) return false;
  return continuesGroup(messages.value[i - 1] ?? null, m);
}
const pinned = computed(() => thread.value?.pinned ?? []);
const hasMore = computed(() => thread.value?.cursor != null);
const canModerate = computed(() => chat.canModerateRoom(chat.roomById(props.roomId)));
const typingLabel = computed(() => chat.typingLabelFor(props.roomId));
// The message being rewritten, but only when it belongs to THIS room — the
// component is reused across rooms, and an edit begun in one must not seed the
// composer of another.
const editingHere = computed(() =>
  chat.editing.value?.room_id === props.roomId ? chat.editing.value : null,
);
// What ↑ would open, asked of THIS room rather than the active one — same
// reason as editingHere: the component is reused, and the shortcut must not
// reach into a room the reader isn't looking at.
const lastOwnHere = computed(() => lastOwnMessage(messages.value, chat.selfId.value));

/**
 * ↑ from an empty composer: rewrite the last thing you said.
 *
 * The flash matters more than it looks. After a run of messages the composer
 * fills with text and says "Editing your message", which answers WHAT but not
 * WHICH — and picking the wrong one is only discovered after saving.
 */
function onEditLast() {
  const m = chat.editLastOwn(props.roomId);
  if (m) jumpToMessage(props.roomId, m.id, props.idPrefix);
}

const scroller = ref<HTMLElement | null>(null);
const composerRef = ref<{
  focus: () => void;
  acceptFiles: (files: File[]) => Promise<void>;
} | null>(null);

/**
 * Whether a file is being dragged over the conversation.
 *
 * A COUNTER behind the boolean, because dragenter and dragleave fire for every
 * element the pointer crosses on the way in — a plain flag flickers off the
 * instant the drag passes over a message and back on when it leaves it.
 */
const dragDepth = ref(0);
const dragging = computed(() => dragDepth.value > 0);

function onDragEnter(e: DragEvent) {
  // Only for FILES. Dragging selected text inside the page is a drag too, and
  // lighting up "Drop to attach" over it would be a promise we cannot keep.
  if (!dragHasFiles(e.dataTransfer)) return;
  dragDepth.value += 1;
}

function onDragLeave() {
  if (dragDepth.value > 0) dragDepth.value -= 1;
}

async function onDrop(e: DragEvent) {
  dragDepth.value = 0;
  const files = Array.from(e.dataTransfer?.files ?? []);
  // Null while the poll composer stands in for the message one — a poll has
  // nowhere to put a file, so the drop is simply not accepted.
  if (files.length) await composerRef.value?.acceptFiles(files);
}
const replyingTo = ref<Msg | null>(null);
const replyPreview = computed(() => stripHtml(replyingTo.value?.body_html ?? ""));

// Ids and the scroll itself live in utils/messageJump — the room info panel asks
// for the same jump from the shell rail, which cannot reach this component.
function domId(messageId: string): string {
  return messageDomId(props.roomId, messageId, props.idPrefix);
}

async function scrollToBottom() {
  await nextTick();
  if (scroller.value) scroller.value.scrollTop = scroller.value.scrollHeight;
}

// The unread line is not a message, so it needs an id of its own to scroll to.
const unreadDomId = computed(() => `unread-${props.roomId}`);

/**
 * Open where reading stopped, or at the tail when nothing was missed.
 *
 * Landing at the bottom of forty unread messages is the behaviour this
 * replaces: the count in the rail said there was something to catch up on and
 * then the room dropped you past all of it.
 */
async function scrollToStart() {
  await nextTick();
  const line = chat.firstUnread.value ? document.getElementById(unreadDomId.value) : null;
  if (line) {
    line.scrollIntoView({ block: "start" });
    return;
  }
  await scrollToBottom();
}
function focus() {
  composerRef.value?.focus();
}

// What a click on the transcript must NOT be taken from: anything that does
// something when clicked, or that you can type into.
const ACTIVE_TARGET =
  "a, button, input, textarea, select, label, summary, img, video, audio, [contenteditable], [role=button], [tabindex]";

/**
 * A click on the transcript's blank space puts the cursor in the composer.
 * The composer is one line at the foot of a tall
 * column, and it was the only place a click would land you in it — in an
 * empty room, the whole screen above it did nothing at all.
 *
 * Left alone: a click on anything that acts or takes input, the end of a
 * drag that selected text (focusing would throw the selection away before it
 * could be copied), and a touch. On a phone, focusing raises the keyboard
 * over the transcript, and a tap on a message is usually someone reading.
 */
function focusFromBlank(e: MouseEvent) {
  if ((e as PointerEvent).pointerType === "touch") return;
  if ((e.target as Element | null)?.closest(ACTIVE_TARGET)) return;
  const selection = window.getSelection();
  if (selection && !selection.isCollapsed) return;
  focus();
}
async function loadOlder() {
  await chat.loadOlderIn(props.roomId);
}
async function startReply(m: Msg) {
  replyingTo.value = m;
  await nextTick();
  composerRef.value?.focus();
}
const askingPoll = ref(false);
const pollComposerRef = ref<InstanceType<typeof PollComposer> | null>(null);

async function onSendPoll(payload: { doc: TipTapDoc; poll: PollDraft }) {
  try {
    await chat.sendIn(props.roomId, payload.doc, null, payload.poll);
    askingPoll.value = false;
    await scrollToBottom();
    emit("sent");
  } catch {
    // Hand the composer back rather than dropping what they typed.
    pollComposerRef.value?.fail("Couldn't ask that. Try again.");
  }
}

async function onSendWithReply(doc: TipTapDoc) {
  const replyToId = replyingTo.value?.id ?? null;
  replyingTo.value = null;
  await chat.sendIn(props.roomId, doc, replyToId);
  await scrollToBottom();
  emit("sent");
}
// Where a jump came FROM, so it can be undone, and what to say when one can't
// be made at all.
const returnTo = ref<string | null>(null);
const jumpNote = ref<string | null>(null);
let noteTimer: ReturnType<typeof setTimeout> | null = null;

function note(text: string) {
  jumpNote.value = text;
  if (noteTimer) clearTimeout(noteTimer);
  noteTimer = setTimeout(() => (jumpNote.value = null), 4000);
}

/**
 * The message nearest the top of the viewport — the return address.
 *
 * A message id rather than a scroll offset, because getting to an older message
 * PREPENDS to the timeline, which moves every offset recorded before it. The
 * message people were looking at is the thing that stayed still.
 */
function topVisibleMessageId(): string | null {
  const el = scroller.value;
  if (!el) return null;
  const top = el.getBoundingClientRect().top;
  for (const m of messages.value) {
    const node = document.getElementById(domId(m.id));
    if (node && node.getBoundingClientRect().bottom > top) return m.id;
  }
  return null;
}

/**
 * Scroll to a message, loading it first if it isn't here yet.
 *
 * [offerReturn] is false when the jump IS the arrival — opening a room from a
 * notification lands you at the named message, and "back to where you were"
 * would point at wherever the room happened to render, which is nowhere you
 * chose to be.
 */
async function jumpTo(messageId: string, offerReturn = true) {
  const from = offerReturn ? topVisibleMessageId() : null;
  const here = await chat.ensureLoaded(props.roomId, messageId);
  if (!here) {
    note("That message is further back than a jump reaches.");
    return;
  }
  await nextTick();
  jumpToMessage(props.roomId, messageId, props.idPrefix);
  // Not offered when you were already looking at it — a way back to where you
  // still are is a button that does nothing.
  returnTo.value = from && from !== messageId ? from : null;
}

function goBack() {
  const id = returnTo.value;
  returnTo.value = null;
  if (id) jumpToMessage(props.roomId, id, props.idPrefix);
}

const pinDialogFor = ref<Msg | null>(null);
const pinSubmitting = ref(false);
async function togglePin(m: Msg) {
  if (m.pinned || m.pin_pending) await chat.pinMessage(m, false);
  else pinDialogFor.value = m;
}
async function confirmPin(win: PinWindow) {
  if (!pinDialogFor.value) return;
  pinSubmitting.value = true;
  try {
    await chat.pinMessage(pinDialogFor.value, true, win);
    pinDialogFor.value = null;
  } finally {
    pinSubmitting.value = false;
  }
}

// Stick to the latest as this room's timeline grows; reset the reply target when
// the bound room changes (RoomView reuses one instance across room switches).
// Follow new arrivals only when the reader is already at the tail. Two reasons
// it can't just always scroll: it would yank you off the unread line the moment
// anyone said anything, and it has always yanked you out of history you were
// deliberately scrolled back through.
const STICK_PX = 120;
function nearBottom(): boolean {
  const el = scroller.value;
  if (!el) return true;
  return el.scrollHeight - el.scrollTop - el.clientHeight < STICK_PX;
}
watch(() => messages.value.length, () => {
  if (nearBottom()) scrollToBottom();
});

// Whether the reader is at the end of the conversation, and — when they are not
// — which message the end WAS when they left it.
const atTail = ref(true);
const tailAnchor = ref<string | null>(null);

/** How many messages have arrived since the reader scrolled away. */
const missed = computed(() => countAfter(messages.value, tailAnchor.value));
const missedLabel = computed(() => {
  if (missed.value === 0) return "Jump to latest";
  return missed.value === 1 ? "1 new message" : `${missed.value} new messages`;
});

function onScroll() {
  const tail = nearBottom();
  if (tail === atTail.value) return;
  atTail.value = tail;
  // Leaving the tail fixes the horizon the count is measured from; arriving
  // clears it, so coming back and scrolling off again starts from here.
  tailAnchor.value = tail ? null : (messages.value[messages.value.length - 1]?.id ?? null);
}

function goToLatest() {
  atTail.value = true;
  tailAnchor.value = null;
  scrollToBottom();
}

watch(() => props.roomId, () => {
  replyingTo.value = null;
  // A return address into a room you have left is a button to nowhere.
  returnTo.value = null;
  jumpNote.value = null;
  // The next room opens where ITS reading stopped, which is a tail of its own.
  atTail.value = true;
  tailAnchor.value = null;
});

defineExpose({ focus, scrollToBottom, scrollToStart, jumpTo });
</script>
