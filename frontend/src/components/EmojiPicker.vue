<template>
  <div class="w-64 bg-iron border border-pewter rounded-lg shadow-lg p-2" @click.stop>
    <input
      ref="input"
      v-model="query"
      type="search"
      placeholder="Search emoji…"
      class="w-full mb-2 px-2 py-1 rounded bg-obsidian border border-pewter text-parchment text-sm placeholder-ash focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
    />
    <div class="max-h-56 overflow-y-auto">
      <template v-if="!query && recents.length">
        <p class="text-vellum text-[11px] font-medium uppercase tracking-wide px-1 mb-1">Recent</p>
        <div class="grid grid-cols-7 gap-1 mb-2">
          <button
            v-for="(t, i) in recents"
            :key="`r${i}`"
            type="button"
            class="p-1 rounded hover:bg-slate text-lg leading-none flex items-center justify-center focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            @click="pick(t)"
          >
            <ReactionToken :emoji="t" size="md" />
          </button>
        </div>
      </template>

      <template v-if="customResults.length">
        <p class="text-vellum text-[11px] font-medium uppercase tracking-wide px-1 mb-1">Custom</p>
        <div class="grid grid-cols-7 gap-1 mb-2">
          <button
            v-for="e in customResults"
            :key="e.id"
            type="button"
            class="p-1 rounded hover:bg-slate focus:outline-none focus-visible:ring-2 focus-visible:ring-accent flex items-center justify-center"
            :title="e.shortcode"
            @click="pick(`:${e.shortcode}:`)"
          >
            <img :src="e.url" :alt="e.shortcode" class="w-5 h-5 object-contain" />
          </button>
        </div>
      </template>

      <p v-if="query && unicodeResults.length === 0 && customResults.length === 0" class="text-ash text-xs px-1 py-2">
        No emoji found.
      </p>
      <p v-if="!query" class="text-vellum text-[11px] font-medium uppercase tracking-wide px-1 mb-1">Common</p>
      <div class="grid grid-cols-7 gap-1">
        <button
          v-for="(e, i) in unicodeResults"
          :key="i"
          type="button"
          class="p-1 rounded hover:bg-slate text-lg leading-none focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          :title="e.n"
          @click="pick(e.e)"
        >
          {{ e.e }}
        </button>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { COMMON_EMOJI, searchEmoji, type UnicodeEmoji } from "../utils/emojiData";
import { recentTokens, recordReactionUse } from "../utils/reactionQuick";
import { useEmojiStore } from "../stores/emoji";
import ReactionToken from "./ReactionToken.vue";

const emit = defineEmits<{ select: [token: string] }>();
const store = useEmojiStore();
const query = ref("");
const input = ref<HTMLInputElement | null>(null);

// Recently-picked tokens (unicode glyphs or :shortcode:), newest first — the
// SAME list the quick reaction row reads, so finding an unusual emoji here
// makes it easier to reach next time. See utils/reactionQuick.ts.
const recents = ref<string[]>([]);

const customResults = computed(() => {
  const q = query.value.trim().toLowerCase();
  if (!q) return store.custom;
  return store.custom.filter((e) => e.shortcode.includes(q) || e.name.toLowerCase().includes(q));
});
const unicodeResults = computed<UnicodeEmoji[]>(() => {
  const q = query.value.trim();
  if (!q) return COMMON_EMOJI.map((e) => ({ e, n: "" }));
  return searchEmoji(q);
});

function pick(token: string) {
  recordReactionUse(token);
  recents.value = recentTokens();
  emit("select", token);
}
onMounted(() => {
  recents.value = recentTokens();
  store.ensureLoaded().then(() => input.value?.focus());
});
</script>
