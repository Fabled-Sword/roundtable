<template>
  <!-- The replies to a post, oldest first, under the messages it promoted.
       They live here and nowhere else: each is a message of the room the post
       came from, but the channel never shows it. Rows are the channel's own
       message row, so reacting, editing and deleting work as they do there. -->
  <section class="mt-4" aria-labelledby="post-replies-heading">
    <h2 id="post-replies-heading" class="text-vellum text-xs uppercase tracking-wide mb-2">
      {{ promo.reply_count }} {{ promo.reply_count === 1 ? "reply" : "replies" }}
    </h2>

    <p v-if="loading" class="text-ash text-sm">Loading replies…</p>
    <p v-else-if="error" class="text-error text-sm" role="alert">
      Couldn’t load the replies.
      <button
        type="button"
        class="underline hover:text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
        @click="load()"
      >Try again</button>
    </p>
    <p v-else-if="!items.length" class="text-ash text-sm">
      No replies yet.<template v-if="promo.can_reply"> Say something below.</template>
    </p>

    <div v-else class="bg-iron border-hairline rounded-lg py-1">
      <div v-for="m in items" :id="`reply-${m.id}`" :key="m.id">
        <ChatMessage
          :message="m"
          :self-id="session.user?.id ?? null"
          :is-admin="session.can('moderate_content')"
          on-post
          @edit="editing = $event"
          @delete="remove"
          @admin-delete="adminRemove"
          @reply="startReply"
          @jump="jumpTo"
        />
      </div>
      <p v-if="cursor" class="px-3 py-2">
        <button
          type="button"
          class="text-accent-fg text-xs hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
          :disabled="loadingMore"
          @click="loadMore"
        >
          {{ loadingMore ? "Loading…" : "Show more replies" }}
        </button>
      </p>
    </div>

    <template v-if="promo.can_reply">
      <!-- Answering a particular reply, or one of the promoted messages. -->
      <div
        v-if="replyingTo && !editing"
        class="mt-3 px-3 py-1.5 rounded-t-md flex items-center gap-2 bg-slate/30 text-xs"
      >
        <CornerUpLeft :size="12" class="text-ash shrink-0" />
        <span class="text-ash shrink-0">Replying to {{ replyingTo.author?.display_name ?? "unknown" }}:</span>
        <span class="text-vellum truncate min-w-0">{{ stripHtml(replyingTo.body_html ?? "") }}</span>
        <button
          type="button"
          class="ml-auto shrink-0 text-ash hover:text-vellum focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
          aria-label="Cancel reply"
          @click="replyingTo = null"
        >
          <X :size="12" />
        </button>
      </div>
      <div :class="replyingTo && !editing ? '' : 'mt-3'" class="bg-iron border-hairline rounded-md">
        <ChatComposer
          ref="composerRef"
          :room-id="promo.room_id"
          :draft-key="`post:${post.id}`"
          :editing="editing"
          no-poll
          @send="send"
          @save-edit="saveEdit"
          @cancel-edit="editing = null"
        />
      </div>
      <p v-if="sendError" class="text-error text-xs mt-1" role="alert">{{ sendError }}</p>
    </template>
    <p v-else class="mt-3 text-ash text-xs">
      Members of #{{ promo.room_label }} can reply here.
    </p>
  </section>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from "vue";
import { useRoute } from "vue-router";
import { CornerUpLeft, X } from "lucide-vue-next";
import { chatApi, type ChatMessage as Msg } from "../api/chat";
import { adminApi } from "../api/admin";
import { postsApi, type Post, type TipTapDoc } from "../api/posts";
import { useRealtime, type RealtimeEvent } from "../composables/useRealtime";
import { useSessionStore } from "../stores/session";
import { useBlocksStore } from "../stores/blocks";
import { maskBlocked } from "../utils/blockedMessage";
import { applyReactionFrame } from "../utils/reactions";
import { stripHtml } from "../utils/html";
import ChatMessage from "./ChatMessage.vue";
import ChatComposer from "./ChatComposer.vue";

const props = defineProps<{ post: Post }>();
const session = useSessionStore();
const blocks = useBlocksStore();
const route = useRoute();

// Only promoted posts have replies, and this is only rendered for one.
const promo = computed(() => props.post.promotion!);

const items = ref<Msg[]>([]);
const cursor = ref<string | null>(null);
const loading = ref(true);
const loadingMore = ref(false);
const error = ref(false);
const editing = ref<Msg | null>(null);
const replyingTo = ref<Msg | null>(null);
const sendError = ref("");
const composerRef = ref<InstanceType<typeof ChatComposer> | null>(null);

async function load() {
  loading.value = true;
  error.value = false;
  try {
    const res = await postsApi.replies(props.post.id);
    items.value = res.data.items;
    cursor.value = res.data.next_cursor;
  } catch {
    error.value = true;
  } finally {
    loading.value = false;
  }
}

async function loadMore() {
  if (!cursor.value || loadingMore.value) return;
  loadingMore.value = true;
  try {
    const res = await postsApi.replies(props.post.id, cursor.value);
    for (const m of res.data.items) upsert(m);
    cursor.value = res.data.next_cursor;
  } finally {
    loadingMore.value = false;
  }
}

// In place by id, else at the end: replies arrive oldest first, and a new one
// is the newest. Both the send's answer and its realtime frame land here, so
// whichever comes second only repaints.
function upsert(m: Msg) {
  const i = items.value.findIndex((x) => x.id === m.id);
  if (i >= 0) items.value[i] = m;
  else items.value = [...items.value, m];
}

function drop(id: string) {
  items.value = items.value.filter((m) => m.id !== id);
}

async function send(doc: TipTapDoc) {
  sendError.value = "";
  const quoting = replyingTo.value;
  replyingTo.value = null;
  try {
    const res = await chatApi.replyOnPost(promo.value.room_id, props.post.id, doc, quoting?.id);
    const isNew = !items.value.some((m) => m.id === res.data.id);
    upsert(res.data);
    if (isNew) promo.value.reply_count += 1;
  } catch {
    sendError.value = "Couldn’t send that. Try again.";
  }
}

async function saveEdit(doc: TipTapDoc) {
  const target = editing.value;
  if (!target) return;
  const res = await chatApi.edit(target.id, doc);
  upsert(res.data);
  editing.value = null;
}

async function remove(m: Msg) {
  if (!window.confirm("Delete this reply?")) return;
  await chatApi.remove(m.id);
  drop(m.id);
}

async function adminRemove(m: Msg) {
  if (!window.confirm("Remove this reply for everyone? This cannot be undone.")) return;
  await adminApi.deleteMessage(m.id);
  drop(m.id);
}

async function startReply(m: Msg) {
  replyingTo.value = m;
  editing.value = null;
  await nextTick();
  composerRef.value?.focus();
}

function jumpTo(id: string) {
  document.getElementById(`reply-${id}`)?.scrollIntoView({ behavior: "smooth", block: "center" });
}

// Live: replies by others, their edits and deletions, and reactions. Only
// members of the source room receive these frames; anyone else reading the
// post sees new replies on their next visit.
const realtime = useRealtime();
let unsub: (() => void) | undefined;

function onFrame(ev: RealtimeEvent) {
  if (ev.type === "post_reply" && ev.post_id === props.post.id) {
    const isNew = !items.value.some((m) => m.id === ev.message.id);
    // Rest of the list is already filtered by the server; a live frame reaches
    // the whole room, so a blocked author is masked here.
    upsert(blocks.isBlocked(ev.message.author?.id) ? maskBlocked(ev.message) : ev.message);
    if (ev.reply_count !== undefined) promo.value.reply_count = ev.reply_count;
    else if (isNew) promo.value.reply_count += 1;
  } else if (ev.type === "post_reply_deleted" && ev.post_id === props.post.id) {
    drop(ev.message_id);
    promo.value.reply_count = ev.reply_count;
  } else if (ev.type === "message_deleted") {
    drop(ev.message_id);
  } else if (ev.type === "reaction" && ev.target_type === "message") {
    const i = items.value.findIndex((m) => m.id === ev.target_id);
    if (i >= 0) {
      const m = items.value[i];
      items.value[i] = { ...m, reactions: applyReactionFrame(m.reactions, ev, session.user?.id ?? null) };
    }
  }
}

onMounted(async () => {
  unsub = realtime.subscribe(onFrame);
  await load();
  // A notification about a reply links here with ?m=, the reply itself.
  const target = route.query.m;
  if (typeof target === "string") {
    await nextTick();
    jumpTo(target);
  }
});
onBeforeUnmount(() => unsub?.());
</script>
