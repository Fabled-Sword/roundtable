<template>
  <!-- A message's replies, gathered under what they answer.
       A LENS, not a container: every row here is still sitting in the room's
       timeline where it was said, and clicking one takes you to it. That's why
       these rows carry no action bar of their own — one message with two sets
       of buttons is two copies that can disagree about their own reactions. -->
  <div class="mt-1.5 border-l-2 border-pewter pl-2.5 space-y-1.5">
    <p v-if="loading" class="text-ash text-xs">Loading replies…</p>
    <p v-else-if="error" class="text-error text-xs" role="alert">
      Couldn’t load the replies.
      <button
        type="button"
        class="underline hover:text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
        @click="load"
      >Try again</button>
    </p>
    <p v-else-if="!replies.length" class="text-ash text-xs">
      Those replies have since been deleted.
    </p>
    <button
      v-for="r in replies"
      :key="r.id"
      type="button"
      class="block w-full text-left rounded px-1.5 py-1 hover:bg-slate focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
      title="Go to this reply in the conversation"
      @click="emit('jump', r.id)"
    >
      <span class="flex items-baseline gap-1.5 flex-wrap">
        <span class="text-parchment text-xs font-medium">
          {{ r.author?.display_name ?? "unknown" }}
        </span>
        <time class="text-ash text-[11px]" :datetime="r.created_at">
          {{ relativeTime(r.created_at) }}
        </time>
        <!-- A reply that itself drew replies: say so, but don't nest. The
             deeper one is a first-class message in the timeline, so nothing is
             hidden by refusing to recurse — and a chat stream that also nests
             is unreadable on a phone. -->
        <span v-if="r.reply_count > 0" class="text-ash text-[11px]">
          · {{ r.reply_count }} {{ r.reply_count === 1 ? "reply" : "replies" }}
        </span>
      </span>
      <EmojiHtml
        class="text-vellum text-xs leading-snug break-words"
        :html="r.body_html ?? ''"
      />
    </button>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from "vue";
import { chatApi, type ChatMessage } from "../api/chat";
import EmojiHtml from "./EmojiHtml.vue";
import { relativeTime } from "../utils/time";

const props = defineProps<{ messageId: string }>();
const emit = defineEmits<{ jump: [id: string] }>();

const replies = ref<ChatMessage[]>([]);
const loading = ref(true);
const error = ref(false);

async function load() {
  loading.value = true;
  error.value = false;
  try {
    const res = await chatApi.replies(props.messageId);
    replies.value = res.data.items;
  } catch {
    error.value = true;
  } finally {
    loading.value = false;
  }
}

onMounted(load);
</script>
