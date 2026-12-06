<template>
  <!-- One message as a promoted card reads it: who, when, what it answers and
       what it said. No actions of its own; the card's are for the whole post. -->
  <div class="flex gap-3">
    <UserAvatar
      box="w-8 h-8 shrink-0"
      text="text-xs"
      :name="message.author?.display_name"
      :avatar-path="message.author?.avatar_path ?? null"
    />
    <div class="min-w-0 flex-1">
      <p class="text-sm leading-tight">
        <span class="text-parchment font-semibold">{{ message.author?.display_name ?? "unknown" }}</span>
        <span class="text-ash text-xs ml-1.5">{{ relativeTime(message.created_at) }}</span>
      </p>
      <!-- An answer, not just the next thing said. The quoted line is what
           makes a promoted stretch read as a conversation rather than a list:
           most of what a promotion collects is replies. -->
      <p
        v-if="message.reply_to"
        class="mt-1 mb-1 flex items-center gap-1 min-w-0 border-l-2 border-pewter pl-2 text-xs text-ash"
      >
        <CornerUpLeft :size="11" class="shrink-0" />
        <span class="min-w-0 truncate">
          <span class="text-vellum">{{ message.reply_to.author?.display_name ?? "unknown" }}</span>
          <span :class="message.reply_to.deleted ? 'italic' : ''"> · {{ message.reply_to.excerpt }}</span>
        </span>
      </p>
      <div class="text-parchment text-[15px] leading-relaxed break-words mt-0.5">
        <EmojiHtml :html="message.body_html" />
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { CornerUpLeft } from "lucide-vue-next";
import type { ChatMessage } from "../api/chat";
import EmojiHtml from "./EmojiHtml.vue";
import UserAvatar from "./UserAvatar.vue";
import { relativeTime } from "../utils/time";

defineProps<{ message: ChatMessage }>();
</script>
