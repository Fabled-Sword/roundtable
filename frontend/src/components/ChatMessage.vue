<template>
  <div v-if="message.blocked" class="flex gap-2 px-3 py-1">
    <!-- Someone this member blocked. A row rather than a gap, so the replies
         around it still read as a conversation — and a row with no name, no
         picture and no words, because "Blocked message" over their face would
         deliver the person several times a screen. No hover actions either:
         there is nothing here to reply to, react to or report.

         The comment sits INSIDE the element deliberately. Before it, this
         component becomes multi-root, and Vue cannot auto-inherit fallthrough
         attributes onto a fragment — which would drop the `id` ChatConversation
         passes, and that id is what jump-to-message and the unread anchor
         scroll to. -->
    <div class="w-8 shrink-0"></div>
    <p class="text-ash text-xs italic self-center">Blocked message</p>
  </div>

  <div
    v-else
    class="group relative flex gap-2 px-3 hover:bg-slate/30"
    :class="grouped ? 'py-0.5' : 'py-1'"
  >
    <!-- The gutter holds its width whether or not it holds a face, so a run of
         messages keeps one straight left edge instead of stepping in and out.
         It holds a face, or, beside a message that continues a run, that
         message's time when you point at it. -->
    <AnchoredPopover
      v-if="!grouped"
      v-model:open="personOpen"
      class="shrink-0"
      panel-class="mt-1 left-0 w-52 rounded-md border border-pewter bg-iron shadow-lg text-sm"
    >
      <!-- The face is a button: the route from a conversation to the person
           in it (PersonMenu). -->
      <template #trigger>
        <button
          type="button"
          class="block rounded-full focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          :aria-label="`Actions for ${message.author?.display_name ?? 'this member'}`"
          aria-haspopup="menu"
          :aria-expanded="personOpen"
          :disabled="!message.author"
          @click="personOpen = !personOpen"
        >
          <UserAvatar
            box="w-8 h-8"
            text="text-xs"
            :name="message.author?.display_name"
            :avatar-path="message.author?.avatar_path"
            :online="presence.isOnline(message.author?.id)"
            dot-size="sm"
          />
        </button>
      </template>
      <PersonMenu
        v-if="message.author"
        :user="message.author"
        :message-id="message.id"
        @close="personOpen = false"
        @report="personOpen = false; reportOpen = true"
      />
    </AnchoredPopover>
    <div v-else class="w-8 shrink-0 flex justify-end pt-0.5">
      <!-- Hover only: the run's header already says when it started, and a
           time on every line of a run is the clutter this avoids. -->
      <time
        :datetime="message.created_at"
        :title="fullTime"
        class="text-ash text-[10px] leading-5 tabular-nums whitespace-nowrap opacity-0 group-hover:opacity-100 transition-opacity"
      >{{ clockTime }}</time>
    </div>
    <div class="min-w-0 flex-1">
      <div v-if="!grouped" class="text-sm leading-tight">
        <!-- Vellum, not parchment: in the same ink as the words, a message
             reads as one undifferentiated block. The body keeps the primary ink
             because the body is what you came to read; the name is a label
             over it. -->
        <span class="text-vellum font-semibold">{{ message.author?.display_name ?? "unknown" }}</span>
        <RoleBadge :user-id="message.author?.id" class="ml-1" />
        <!-- When, beside who. The full date is on hover; the transcript's date
             lines say which day. -->
        <time
          :datetime="message.created_at"
          :title="fullTime"
          class="ml-1.5 text-ash text-xs tabular-nums"
        >{{ clockTime }}</time>
        <button
          v-if="message.edited"
          type="button"
          class="text-ash hover:text-vellum hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
          @click="historyOpen = true"
        > · edited</button>
        <Pin v-if="message.pinned" :size="11" class="inline align-middle ml-1 text-accent fill-accent" :title="pinTitle" />
        <CalendarClock
          v-else-if="message.pin_pending && canPin"
          :size="11"
          class="inline align-middle ml-1 text-ash"
          title="Pin scheduled"
        />
      </div>
      <!-- The words, tabbed in under the name. The name is the parent and
           the messages are its children — the same nesting the channel rail
           uses for a space and its channels. It holds for a grouped message
           too, so a run stays one column under one name. -->
      <div class="pl-4">
        <!-- The message this one answers. Click OPENS it rather than leaving for
             it: on a phone especially, a jump costs you your place, and most of
             the time the question is only "what were they replying to" — which a
             quote you can read in full answers without going anywhere. Leaving is
             still offered, one step further in, and leaves a way back. -->
        <div v-if="message.reply_to" class="mt-0.5 mb-1 border-l-2 border-pewter pl-2">
          <button
            type="button"
            class="flex items-start gap-1 min-w-0 max-w-full text-left text-xs text-ash hover:text-vellum focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded-sm"
            :aria-expanded="quoteOpen"
            :title="quoteOpen ? 'Collapse' : 'Show the whole message'"
            @click="quoteOpen = !quoteOpen"
          >
            <CornerUpLeft :size="12" class="shrink-0 mt-0.5" />
            <span class="min-w-0" :class="quoteOpen ? 'whitespace-pre-wrap break-words' : 'truncate'">
              <span class="text-vellum">{{ message.reply_to.author?.display_name ?? "unknown" }}</span>
              <span :class="message.reply_to.deleted ? 'italic' : ''"> · {{ message.reply_to.excerpt }}</span>
            </span>
          </button>
          <button
            v-if="quoteOpen"
            type="button"
            class="mt-1 flex items-center gap-1 text-[11px] text-ash hover:text-accent focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded-sm"
            @click="emit('jump', message.reply_to.id)"
          >
            <CornerDownRight :size="11" class="shrink-0" />
            Go to message
          </button>
        </div>
        <RemovedNotice
          v-if="message.removed"
          :removed-by="message.removed_by"
          :removed-at="message.removed_at"
          :can-restore="canReview"
          :can-review="canReview"
          class="mt-0.5"
          @history="historyOpen = true"
          @restore="restore"
        >
          <EmojiHtml
            class="text-ash text-[15px] leading-normal break-words"
            :html="message.body_html ?? ''"
            :own="isOwn"
            :autoplay="autoplay"
          />
        </RemovedNotice>
        <EmojiHtml
          v-else
          class="text-parchment text-[15px] leading-normal break-words"
          :html="message.body_html"
          :own="isOwn"
          :autoplay="autoplay"
        />

        <!-- A poll asked here. It folds itself away once you've answered — the
             ask is what needed to be unmissable, not your own answer. Closed
             polls stay open on screen: that's the result, which is the point of
             having asked. `you_voted` is derived from your vote, so retracting
             one un-folds this without any stored dismissal to go stale. -->
        <template v-if="message.poll">
          <button
            v-if="folded"
            type="button"
            class="mt-2 flex items-center gap-1.5 text-ash text-xs hover:text-vellum focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
            @click="pollExpanded = true"
          >
            <ChevronDown :size="12" />
            You answered · {{ message.poll.total_voters }}
            {{ message.poll.total_voters === 1 ? "vote" : "votes" }} so far
          </button>
          <PollCard
            v-else
            :poll="message.poll"
            :can-close="isOwn"
            :title-seed="pollTitleSeed"
            @updated="onPollUpdated"
          />
        </template>

        <!-- Gather this message's replies under it. They stay in the timeline
             either way; this only offers the other way of reading them. -->
        <button
          v-if="!onPost && !message.removed && message.reply_count > 0"
          type="button"
          class="mt-1 flex items-center gap-1 text-accent text-xs hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
          :aria-expanded="repliesOpen"
          @click="repliesOpen = !repliesOpen"
        >
          <Reply :size="12" />
          {{ message.reply_count }} {{ message.reply_count === 1 ? "reply" : "replies" }}
        </button>
        <ReplyThread
          v-if="repliesOpen"
          :message-id="message.id"
          @jump="emit('jump', $event)"
        />
        <!-- This message is part of a post in the stream. Replies to that post
             are kept on it, not in this channel, so this is the way there. -->
        <div v-if="!message.removed && message.promoted_in?.length" class="mt-1 flex flex-wrap gap-1.5">
          <router-link
            v-for="p in message.promoted_in"
            :key="p.post_id"
            :to="`/posts/${p.post_id}`"
            class="inline-flex items-center gap-1 text-ash text-xs hover:text-vellum hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
          >
            <ArrowUpRight :size="12" />
            Promoted<template v-if="p.reply_count"> · {{ p.reply_count }} {{ p.reply_count === 1 ? "reply" : "replies" }}</template>
          </router-link>
        </div>

        <!-- Existing reactions — always visible, click to toggle. -->
        <div v-if="!message.removed && reactions.length" class="mt-1 flex flex-wrap items-center gap-1">
          <ReactionChip
            v-for="r in reactions"
            :key="r.emoji"
            :reaction="r"
            :reactors="reactors"
            :busy="busy"
            :own="isOwn"
            @toggle="react"
          />
        </div>
      </div>
    </div>

    <!-- Hover action toolbar (Discord-style), overlapping the top edge. Stays
         open while a popover is showing even if the cursor leaves the row. -->
    <div
      v-if="!message.removed"
      class="absolute -top-3 right-2 z-10 items-center gap-0.5 rounded-lg border border-pewter bg-iron shadow-md px-1 py-0.5"
      :class="popoverOpen ? 'flex' : 'hidden group-hover:flex group-focus-within:flex'"
    >
      <ReactionQuickPick v-model:open="pickerOpen" :disabled="busy" opens="down" @pick="react">
        <GoldStarButton
          compact
          :own="isOwn"
          :you="starredByYou"
          :busy="busy"
          @give="react(GOLD_STAR)"
        />
      </ReactionQuickPick>

      <span class="w-px h-4 bg-pewter mx-0.5" aria-hidden="true"></span>

      <button
        type="button"
        class="p-1 rounded text-ash hover:text-vellum hover:bg-slate focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        aria-label="Reply"
        title="Reply"
        @click="emit('reply', message)"
      >
        <Reply :size="16" />
      </button>
      <button
        v-if="isOwn"
        type="button"
        class="p-1 rounded text-ash hover:text-vellum hover:bg-slate focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        aria-label="Edit"
        title="Edit"
        @click="emit('edit', message)"
      >
        <Pencil :size="16" />
      </button>
      <button
        v-if="canPin"
        type="button"
        class="p-1 rounded text-ash hover:text-vellum hover:bg-slate focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        :aria-label="pinnedish ? 'Unpin' : 'Pin'"
        :title="pinnedish ? 'Unpin' : 'Pin'"
        @click="emit('pin', message)"
      >
        <component :is="pinnedish ? PinOff : Pin" :size="16" />
      </button>

      <!-- Less-common actions live in the kebab. -->
      <KebabMenu v-model:open="menuOpen" width="w-40">
        <MenuItem
          v-if="!isOwn"
          @click="menuOpen = false; reportOpen = true"
        >
          Report
        </MenuItem>
        <!-- A reply on a post is already in the stream, and is not something
             to carry into another conversation. -->
        <MenuItem v-if="!onPost" @click="act('forward')">
          Forward…
        </MenuItem>
        <MenuItem v-if="!onPost" @click="act('promote')">
          Promote to the stream
        </MenuItem>
        <MenuItem
          v-if="isOwn"
          danger
          @click="act('delete')"
        >
          Delete
        </MenuItem>
        <MenuItem
          v-else-if="isAdmin"
          danger
          @click="act('admin-delete')"
        >
          Remove (admin)
        </MenuItem>
      </KebabMenu>
    </div>

    <EditHistoryDialog v-if="historyOpen" target-type="message" :target-id="message.id" @close="historyOpen = false" />
    <ReportDialog v-if="reportOpen" target-type="message" :target-id="message.id" @close="reportOpen = false" />
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { ArrowUpRight, CalendarClock, ChevronDown, CornerDownRight, CornerUpLeft, Pencil, Pin, PinOff, Reply } from "lucide-vue-next";
import { postsApi, type Poll } from "../api/posts";
import { historyApi } from "../api/history";
import { type ChatMessage } from "../api/chat";
import { stripHtml } from "../utils/html";
import { recordReactionUse } from "../utils/reactionQuick";
import MenuItem from "./MenuItem.vue";
import KebabMenu from "./KebabMenu.vue";
import EmojiHtml from "./EmojiHtml.vue";
import PollCard from "./PollCard.vue";
import ReplyThread from "./ReplyThread.vue";
import EditHistoryDialog from "./EditHistoryDialog.vue";
import GoldStarButton from "./GoldStarButton.vue";
import { useGoldStarsStore } from "../stores/goldStars";
import { GOLD_STAR, isGoldStar } from "../utils/goldStar";
import { useReactors } from "../composables/useReactors";
import UserAvatar from "./UserAvatar.vue";
import PersonMenu from "./PersonMenu.vue";
import RemovedNotice from "./RemovedNotice.vue";
import ReportDialog from "./ReportDialog.vue";
import RoleBadge from "./RoleBadge.vue";
import { usePresenceStore } from "../stores/presence";
import AnchoredPopover from "./AnchoredPopover.vue";
import ReactionChip from "./ReactionChip.vue";
import ReactionQuickPick from "./ReactionQuickPick.vue";

const presence = usePresenceStore();

const props = defineProps<{
  message: ChatMessage;
  selfId: string | null;
  isAdmin?: boolean;
  canPin?: boolean;
  /** This message continues the run above it — same person, moments later. The
   *  decision is ChatConversation's (see utils/messageGroups.ts); the row only
   *  obeys it, by dropping the header and holding the body's column. */
  grouped?: boolean;
  /** This message is new enough that its animations may start themselves. Also
   *  ChatConversation's decision (see utils/autoplayWindow.ts) and for the same
   *  reason: it depends on where this row sits among the others, which a row
   *  cannot see. Passed straight through to the body. */
  autoplay?: boolean;
  /** A reply on a post rather than a message in a channel: the channel's own
   *  actions (forward, promote, gather its replies) don't apply. */
  onPost?: boolean;
}>();
const emit = defineEmits<{
  edit: [m: ChatMessage];
  delete: [m: ChatMessage];
  promote: [m: ChatMessage];
  forward: [m: ChatMessage];
  reply: [m: ChatMessage];
  pin: [m: ChatMessage];
  jump: [id: string];
  "admin-delete": [m: ChatMessage];
}>();
const isAdmin = computed(() => props.isAdmin === true);
/** The wall-clock time this was said, in the reader's own zone — and now the
 *  only time on a message row, headered or not. Absolute, not relative: "3m
 *  ago" repeated down a run says less than the times themselves, and the DATE
 *  is the divider's job. */
const clockTime = computed(() =>
  new Date(props.message.created_at).toLocaleTimeString(undefined, {
    hour: "numeric",
    minute: "2-digit",
  }),
);
// The exact moment, with its date, for the time's tooltip.
const fullTime = computed(() =>
  new Date(props.message.created_at).toLocaleString(undefined, {
    dateStyle: "full",
    timeStyle: "short",
  }),
);
// A pin scheduled for later (pin_pending) is still "pinned" for the toggle, so the
// button offers Unpin rather than re-opening the scheduling dialog.
const pinnedish = computed(() => props.message.pinned || props.message.pin_pending);
const pinTitle = computed(() =>
  props.message.pin_expires_at
    ? `Pinned · expires ${new Date(props.message.pin_expires_at).toLocaleString()}`
    : "Pinned",
);
const isOwn = computed(() => props.message.author?.id === props.selfId);
// A removed message is a tombstone for everyone (a silent hole would read as
// "nothing was ever here"); its body is reviewable — collapsed — only by the
// author and moderators. The server redacts the body for anyone else, so
// canReview gates affordances, not secrecy.
const canReview = computed(() => isOwn.value || isAdmin.value);

// With gold stars switched off, a 🌟 already given stays in the table but not
// on screen — the owner turned the feature off, not just the button.
const goldStars = useGoldStarsStore();
const reactions = computed(() =>
  props.message.reactions.filter((r) => goldStars.enabled || !isGoldStar(r.emoji)),
);
const starredByYou = computed(() => reactions.value.some((r) => isGoldStar(r.emoji) && r.you));
// Who is behind each chip, fetched when somebody points at one. Reset whenever
// the counts move, because a cached list of names is a claim about a set that
// has just stopped being true.
const reactors = useReactors("message", () => props.message.id);
watch(reactions, () => reactors.reset(), { deep: true });
const repliesOpen = ref(false);

// Folded once you've answered an OPEN poll. A closed one stays open on screen —
// the result is why it was asked. `pollExpanded` is a local override so someone
// can look again without retracting their vote; it is view state, never sent.
const pollExpanded = ref(false);
const folded = computed(
  () => !!props.message.poll?.you_voted && !props.message.poll.is_closed && !pollExpanded.value,
);
// First line of the question, trimmed of a trailing "?" — "when should we do
// game night?" is a question, "Game night" is an event title. Carried over from
// PostCard, which seeded it the same way before polls moved into channels.
const pollTitleSeed = computed(() =>
  stripHtml(props.message.body_html ?? "").split("\n")[0].trim().replace(/\?+$/, "").slice(0, 140),
);

function onPollUpdated(poll: Poll) {
  // The timeline row is the shared reactive object — mutate in place so the
  // pinned rail and the message show the same counts.
  props.message.poll = poll;
}
const busy = ref(false);
const pickerOpen = ref(false);
const menuOpen = ref(false);
const historyOpen = ref(false);
const reportOpen = ref(false);
const personOpen = ref(false);
// Per-message, and deliberately not remembered across a re-render of the room:
// an expanded quote is an answer to a question you just asked, not a setting.
const quoteOpen = ref(false);
const popoverOpen = computed(() => pickerOpen.value || menuOpen.value);

async function react(emoji: string) {
  if (busy.value) return;
  busy.value = true;
  try {
    const res = await postsApi.toggleReaction("message", props.message.id, emoji);
    // message is the shared reactive row from the timeline list — mutate in place.
    props.message.reactions = res.data.reactions;
    goldStars.apply(res.data.gold_stars);
    recordReactionUse(emoji);
  } catch (e) {
    // Out of stars repaints the button with when the next comes back; anything
    // else is transient — leave the current state untouched.
    goldStars.applyError(e);
  } finally {
    busy.value = false;
  }
}

async function restore() {
  try {
    await historyApi.restore("message", props.message.id);
    props.message.removed = false;
  } catch {
    // transient — leave as-is
  }
}

function act(name: "promote" | "forward" | "delete" | "admin-delete") {
  menuOpen.value = false;
  if (name === "promote") emit("promote", props.message);
  else if (name === "forward") emit("forward", props.message);
  else if (name === "delete") emit("delete", props.message);
  else emit("admin-delete", props.message);
}

</script>
