<template>
  <!-- The answer to "a Discord moves too fast and I don't have the time or
       desire to catch up." Not a top-N of what's already in the stream below —
       these are conversations that are NOT in the stream, because nobody has
       named them yet. Short by design: a catch-up list you have to scroll has
       stopped solving the problem it exists for. -->
  <section v-if="visible.length || highlights.length || loading" aria-labelledby="missed-heading">
    <div class="flex items-center gap-2 mb-2">
      <h2 id="missed-heading" class="text-parchment font-display text-sm flex items-center gap-1.5">
        <Sparkles :size="14" class="text-accent" /> While you were away
      </h2>
      <span v-if="count" class="text-ash text-xs">{{ count }}</span>
      <button
        v-if="count"
        type="button"
        class="ml-auto text-ash text-xs hover:text-vellum focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
        :aria-expanded="open"
        @click="open = !open"
      >
        {{ open ? "Hide" : "Show" }}
      </button>
    </div>

    <p v-if="loading" class="text-ash text-sm">Looking for what you missed…</p>
    <p v-else-if="error" class="text-error text-sm" role="alert">
      Couldn’t work out what you missed.
      <button
        type="button"
        class="underline hover:text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
        @click="load"
      >Try again</button>
    </p>
    <div v-else-if="open" class="space-y-2">
      <!-- Vouched-for posts lead. A person with responsibility for the place it
           came from decided this was worth your time; the engine's picks below
           are guesses by comparison. -->
      <HighlightCard
        v-for="h in highlights"
        :key="h.id"
        :highlight="h"
        @dismiss="dropHighlight"
      />
      <BurstCard
        v-for="b in visible"
        :key="b.id"
        :burst="b"
        @dismiss="dismissBurst"
        @promoted="emit('promoted', $event)"
      />
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { Sparkles } from "lucide-vue-next";
import { burstsApi, type Burst } from "../api/bursts";
import { highlightsApi, type Highlight } from "../api/highlights";
import type { Post } from "../api/posts";
import BurstCard from "./BurstCard.vue";
import HighlightCard from "./HighlightCard.vue";
import { dismissBurst, dismissedBursts } from "../stores/missedDismissed";

const emit = defineEmits<{ promoted: [post: Post] }>();

const items = ref<Burst[]>([]);
const highlights = ref<Highlight[]>([]);
const loading = ref(true);
const error = ref(false);
const open = ref(true);

// Shared with the in-room nudge, so waving a conversation off in one place
// clears it from the other too.
const visible = computed(() => items.value.filter((b) => !dismissedBursts.value.includes(b.id)));
const count = computed(() => visible.value.length + highlights.value.length);

function dropHighlight(id: string) {
  highlights.value = highlights.value.filter((h) => h.id !== id);
}

async function load() {
  loading.value = true;
  error.value = false;
  try {
    // Both halves of the surface, in parallel — a slow burst query shouldn't
    // hold back a highlight someone deliberately put here.
    const [bursts, vouched] = await Promise.all([
      burstsApi.missed(),
      highlightsApi.list(),
    ]);
    items.value = bursts.data.items;
    highlights.value = vouched.data.items;
  } catch {
    error.value = true;
  } finally {
    loading.value = false;
  }
}

onMounted(load);
</script>
