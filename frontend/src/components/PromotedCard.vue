<template>
  <!-- Messages of a channel, chosen and given a durable home in the stream.
       The promoted messages are a LENS on the room, not a copy: an edit in the
       room shows here, and reactions target the anchor message. Replies belong
       to the post: they are kept here and never show in the channel. -->
  <article class="bg-iron border-hairline rounded-lg p-4">
    <!-- Provenance: which channel this landed from. -->
    <div class="flex items-center gap-2 mb-3 text-xs flex-wrap">
      <!-- Origin chip: filters the stream to this channel. The channel itself
           is one more click, via "Open" — filtering is the commoner intent. -->
      <router-link
        :to="`/?room=${encodeURIComponent(promo.room_id)}`"
        class="flex items-center gap-1 text-accent-fg bg-accent/10 rounded-full px-2 py-0.5 hover:bg-accent/20 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        :title="`Show only threads from ${promo.room_label}`"
      >
        <Hash :size="12" />{{ promo.room_label }}
      </router-link>
      <!-- Not a member of the source room: provenance still shows, but it isn't
           a door they can walk through. -->
      <router-link
        v-if="promo.can_open"
        :to="`/rooms/${promo.room_id}`"
        class="text-ash hover:text-vellum focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
      >Open</router-link>
      <span class="text-ash">·</span>
      <span class="text-vellum">
        {{ promo.participants }} {{ promo.participants === 1 ? "person" : "people" }}
      </span>
      <span class="text-ash">·</span>
      <span class="text-vellum">
        {{ promo.message_count }} {{ promo.message_count === 1 ? "message" : "messages" }}
      </span>
      <span class="ml-auto text-ash">{{ relativeTime(post.created_at) }}</span>
    </div>

    <!-- Title. A promotion's body IS its title — the substance is the transcript.
         So the title is also the only thing its author can edit here; a wrong
         message is corrected in the room, where it was said. -->
    <div v-if="renaming" class="mb-1">
      <label :for="`retitle-${post.id}`" class="sr-only">Title</label>
      <input
        :id="`retitle-${post.id}`"
        ref="titleInput"
        v-model="draftTitle"
        type="text"
        :maxlength="TITLE_MAX"
        :disabled="saving"
        class="w-full px-3 py-2 rounded-md bg-obsidian border-hairline text-parchment font-display text-lg placeholder-ash focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        @keydown.enter.prevent="saveTitle"
        @keydown.esc="cancelRename"
      />
      <p v-if="titleError" class="text-error text-xs mt-1" role="alert">{{ titleError }}</p>
      <p class="flex gap-2 mt-2">
        <BaseButton :disabled="!canSaveTitle" @click="saveTitle">
          {{ saving ? "Saving…" : "Save" }}
        </BaseButton>
        <BaseButton variant="ghost" :disabled="saving" @click="cancelRename">Cancel</BaseButton>
      </p>
    </div>
    <!-- Shown only when it says something the conversation doesn't. A title
         nobody wrote is the opening line cut short, and printing it above that
         same line in full says it twice. -->
    <h3
      v-else-if="titleAddsSomething"
      class="text-parchment font-display text-lg leading-snug mb-1"
    >
      <EmojiHtml :html="post.body_html" class="min-w-0" />
    </h3>
    <p class="text-ash text-xs mb-3 flex items-center gap-1.5">
      <span>
        Promoted by
        <router-link
          v-if="post.author"
          :to="`/u/${post.author.handle}`"
          class="text-vellum hover:text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
        >{{ post.author.display_name }}</router-link>
        <span v-else>someone</span>
      </span>
      <template v-if="isOwn && !renaming">
        <span aria-hidden="true">·</span>
        <button
          type="button"
          class="flex items-center gap-1 hover:text-vellum focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
          @click="startRename"
        >
          <Pencil :size="12" />{{ titleAddsSomething ? "Rename" : "Add a title" }}
        </button>
      </template>
    </p>

    <p v-if="post.tags.length" class="flex flex-wrap gap-1.5 mb-3">
      <router-link
        v-for="t in post.tags"
        :key="t"
        :to="`/?tag=${encodeURIComponent(t)}`"
        class="text-secondary text-xs bg-slate rounded-full px-2 py-0.5 hover:text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
      >#{{ t }}</router-link>
    </p>

    <!-- The exchange itself. -->
    <!-- Straight on the card, as a chat transcript reads: no frame inside the
         frame, and spacing rather than rules between messages. -->
    <div v-if="shown.length" class="space-y-3">
      <TranscriptLine v-for="m in shown" :key="m.id" :message="m" />
    </div>
    <p v-else class="text-ash text-sm">This conversation is no longer available.</p>

    <button
      v-if="promo.preview.length > COLLAPSED"
      type="button"
      class="mt-3 ml-11 text-accent-fg text-xs hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
      @click="expanded = !expanded"
    >
      {{ expanded ? "Show less" : `Show all ${promo.preview.length} shown` }}
    </button>

    <!-- Reactions land on the anchor message, so reacting here is identical to
         reacting in the channel — one place, no divergence. -->
    <div v-if="promo.anchor" class="mt-3 flex items-center gap-2">
      <ReactionBar
        class="flex-1 min-w-0"
        target-type="message"
        :target-id="promo.anchor.id"
        :model-value="anchorReactions"
        :own="promo.anchor.author?.id === session.user?.id"
        @update:model-value="anchorReactions = $event"
      />
      <!-- The reply box opens when you ask for it, so a page of cards is not a
           page of empty inputs. The post's own page has a composer of its own. -->
      <button
        v-if="promo.can_reply && !detail && !replying"
        type="button"
        class="shrink-0 flex items-center gap-1.5 px-2 py-1 rounded-md text-vellum text-sm hover:text-parchment hover:bg-slate focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        @click="openReply"
      >
        <Reply :size="15" />Reply
      </button>
    </div>

    <!-- The newest replies, so a card shows that people are answering and
         what they say. Every reply is on the post's own page. -->
    <div v-if="!detail && promo.reply_count" class="mt-3 pt-3 border-t-hairline space-y-3">
      <router-link
        v-if="promo.reply_count > promo.replies.length"
        :to="`/posts/${post.id}`"
        class="block text-accent-fg text-xs hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
      >
        All {{ promo.reply_count }} replies
      </router-link>
      <p v-else class="text-ash text-xs">
        {{ promo.reply_count }} {{ promo.reply_count === 1 ? "reply" : "replies" }}
      </p>
      <TranscriptLine v-for="m in promo.replies" :key="m.id" :message="m" />
    </div>

    <form v-if="replying && promo.can_reply && !detail" class="mt-3 flex gap-2" @submit.prevent="send">
      <input
        ref="replyInput"
        v-model="reply"
        type="text"
        placeholder="Reply…"
        aria-label="Reply to this post"
        class="flex-1 px-3 py-2 rounded-md bg-obsidian border-hairline text-parchment text-sm placeholder-ash focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        @keydown.esc="closeReply"
      />
      <BaseButton type="submit" :disabled="!reply.trim() || sending">
        {{ sending ? "Sending…" : "Send" }}
      </BaseButton>
      <BaseButton variant="ghost" :disabled="sending" @click="closeReply">Cancel</BaseButton>
    </form>
    <p v-if="sendError" class="text-error text-xs mt-1" role="alert">{{ sendError }}</p>
  </article>
</template>

<script setup lang="ts">
import { computed, nextTick, ref } from "vue";
import { Hash, Pencil, Reply } from "lucide-vue-next";
import { promotionsApi } from "../api/promotions";
import { chatApi } from "../api/chat";
import { textToDoc, type Post, type ReactionSummary } from "../api/posts";
import { useSessionStore } from "../stores/session";
import BaseButton from "./BaseButton.vue";
import EmojiHtml from "./EmojiHtml.vue";
import ReactionBar from "./ReactionBar.vue";
import TranscriptLine from "./TranscriptLine.vue";
import { stripHtml } from "../utils/html";
import { relativeTime } from "../utils/time";

// How much of the exchange shows before asking. Enough to read the shape of it
// without a single promotion swallowing the stream.
const COLLAPSED = 4;
// Mirrors the server's TITLE_MAX (promotions/routes.py).
const TITLE_MAX = 140;
// Mirrors the server's CARD_REPLIES: how many of the newest replies a card shows.
const CARD_REPLIES = 3;

// detail: the post's own page, where PostReplies shows every reply and has the
// composer, so the card leaves both out.
const props = defineProps<{ post: Post; detail?: boolean }>();
const session = useSessionStore();

// Every post is a promotion, so this is always present.
const promo = computed(() => props.post.promotion!);

const expanded = ref(false);
const shown = computed(() =>
  expanded.value ? promo.value.preview : promo.value.preview.slice(0, COLLAPSED),
);

const anchorReactions = ref<ReactionSummary[]>([...(promo.value.anchor?.reactions ?? [])]);

// Whether the title says anything the transcript doesn't. One nobody edited is
// the opening line cut at 60 characters with an ellipsis (PromoteDialog), so it
// is the start of a message shown right below it.
// Compared loosely, because the two pass through the renderer separately and
// come back typeset differently: a message's I'm can be the title's I’m.
const titleAddsSomething = computed(() => {
  const title = comparable(stripHtml(props.post.body_html)).replace(/(…|\.\.\.)$/, "").trimEnd();
  if (!title) return false;
  return !promo.value.preview.some((m) => comparable(stripHtml(m.body_html)).startsWith(title));
});

function comparable(text: string): string {
  return text
    .replace(/[‘’‚‛′]/g, "'")
    .replace(/[“”„‟″]/g, '"')
    .replace(/[‐‑‒–—]/g, "-")
    .replace(/\s+/g, " ")
    .trim()
    .toLowerCase();
}

// Retitling. The body_html round-trips through the server so the rendered title
// (emoji, escaping) stays whatever the renderer makes of it, rather than this
// card guessing.
const isOwn = computed(() => !!props.post.author && props.post.author.id === session.user?.id);
const renaming = ref(false);
const draftTitle = ref("");
const saving = ref(false);
const titleError = ref("");
const titleInput = ref<HTMLInputElement | null>(null);
const canSaveTitle = computed(() => draftTitle.value.trim().length > 0 && !saving.value);

async function startRename() {
  draftTitle.value = stripHtml(props.post.body_html).trim();
  renaming.value = true;
  titleError.value = "";
  await nextTick();
  titleInput.value?.focus();
  titleInput.value?.select();
}

function cancelRename() {
  renaming.value = false;
  titleError.value = "";
}

async function saveTitle() {
  if (!canSaveTitle.value) return;
  saving.value = true;
  titleError.value = "";
  try {
    const res = await promotionsApi.retitle(props.post.id, draftTitle.value.trim());
    props.post.body_html = res.data.body_html;
    props.post.body_json = res.data.body_json;
    props.post.edited = res.data.edited;
    props.post.tags = res.data.tags;
    renaming.value = false;
  } catch {
    titleError.value = "Couldn’t save that. Try again.";
  } finally {
    saving.value = false;
  }
}

const reply = ref("");
const replying = ref(false);
const replyInput = ref<HTMLInputElement | null>(null);
const sending = ref(false);

async function openReply() {
  replying.value = true;
  await nextTick();
  replyInput.value?.focus();
}

function closeReply() {
  replying.value = false;
  reply.value = "";
  sendError.value = "";
}
const sendError = ref("");

async function send() {
  const text = reply.value.trim();
  if (!text || sending.value) return;
  sending.value = true;
  sendError.value = "";
  try {
    const res = await chatApi.replyOnPost(promo.value.room_id, props.post.id, textToDoc(text));
    reply.value = "";
    replying.value = false;
    // Shown at once, as the newest of the card's replies.
    promo.value.replies = [...promo.value.replies, res.data].slice(-CARD_REPLIES);
    promo.value.reply_count += 1;
  } catch {
    sendError.value = "Couldn’t send that. Try again.";
  } finally {
    sending.value = false;
  }
}
</script>
