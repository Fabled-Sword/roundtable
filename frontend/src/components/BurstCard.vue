<template>
  <!-- A conversation you missed. Not a post: nobody has named this yet, which
       is why the card leads with WHY it's here and ends with the two things you
       might want — read it, or give it a name so it stops being ephemeral. -->
  <article class="bg-iron/60 border-hairline rounded-lg p-3">
    <div class="flex items-center gap-2 mb-2 text-xs flex-wrap">
      <router-link
        :to="`/?room=${encodeURIComponent(burst.room_id)}`"
        class="flex items-center gap-1 text-accent-fg bg-accent/10 rounded-full px-2 py-0.5 hover:bg-accent/20 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        :title="`Show only threads from ${burst.room_label}`"
      >
        <Hash :size="12" />{{ burst.room_label }}
      </router-link>
      <span
        v-if="burst.live"
        class="flex items-center gap-1 text-accent"
        title="Still going right now"
      >
        <span class="w-1.5 h-1.5 rounded-full bg-accent animate-pulse"></span> Live
      </span>
      <span class="ml-auto text-ash">{{ relativeTime(burst.started_at) }}</span>
    </div>

    <!-- The honest reason this is on screen, in place of a headline. -->
    <p class="text-vellum text-xs mb-2">{{ burst.why }}</p>

    <!-- The anchor carries the gist; the rest is context under it. -->
    <div v-if="burst.anchor" class="bg-obsidian border-hairline rounded-lg divide-y divide-pewter/40">
      <div
        v-for="m in shown"
        :key="m.id"
        class="px-3 py-2 flex gap-2"
        :class="m.id === burst.anchor_message_id ? 'bg-accent/5' : ''"
      >
        <UserAvatar
          box="w-6 h-6 shrink-0"
          text="text-[10px]"
          :name="m.author?.display_name"
          :avatar-path="m.author?.avatar_path ?? null"
        />
        <div class="min-w-0 flex-1">
          <p class="text-vellum text-[11px]">{{ m.author?.display_name ?? "unknown" }}</p>
          <div class="text-parchment text-sm break-words"><EmojiHtml :html="m.body_html" /></div>
        </div>
      </div>
    </div>
    <p v-else class="text-ash text-sm">This conversation is no longer available.</p>

    <div class="mt-2 flex items-center gap-3 text-xs">
      <router-link
        v-if="burst.can_open"
        :to="`/rooms/${burst.room_id}`"
        class="text-accent hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
      >Read it</router-link>
      <!-- Promotion stays a human act: the engine nominates, a person titles. -->
      <button
        v-if="burst.can_open && burst.anchor"
        type="button"
        class="flex items-center gap-1 text-vellum hover:text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
        @click="promoting = true"
      >
        <BookmarkPlus :size="13" /> Promote it
      </button>
      <button
        type="button"
        class="ml-auto text-ash hover:text-vellum focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
        title="Hide this from your catch-up"
        @click="emit('dismiss', burst.id)"
      >
        Not interested
      </button>
    </div>

    <PromoteDialog
      v-if="promoting && burst.anchor"
      :room-id="burst.room_id"
      :message="burst.anchor"
      @close="promoting = false"
      @promoted="onPromoted"
    />
  </article>
</template>

<script setup lang="ts">
import { computed, ref } from "vue";
import { BookmarkPlus, Hash } from "lucide-vue-next";
import type { Burst } from "../api/bursts";
import type { Post } from "../api/posts";
import PromoteDialog from "./PromoteDialog.vue";
import EmojiHtml from "./EmojiHtml.vue";
import UserAvatar from "./UserAvatar.vue";
import { relativeTime } from "../utils/time";

const props = defineProps<{ burst: Burst }>();
const emit = defineEmits<{ dismiss: [id: string]; promoted: [post: Post] }>();

const promoting = ref(false);

// Lead with the anchor — it's the line that made this a conversation — then
// whatever preview context fits without the card taking over the screen.
const shown = computed(() => {
  const anchor = props.burst.anchor;
  if (!anchor) return props.burst.preview;
  const rest = props.burst.preview.filter((m) => m.id !== anchor.id);
  return [anchor, ...rest].slice(0, 3);
});

function onPromoted(post: Post) {
  // Promoted, it has a name: it is a thread now, not something you missed.
  emit("promoted", post);
  emit("dismiss", props.burst.id);
}
</script>
