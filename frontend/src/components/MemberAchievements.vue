<template>
  <section class="mt-4 bg-iron border border-pewter rounded-lg p-5">
    <h2 class="font-display text-lg text-parchment mb-3">Achievements</h2>

    <p v-if="loading" class="text-ash text-sm">Loading…</p>
    <p v-else-if="error" class="text-ash text-sm" role="alert">Couldn’t load achievements.</p>

    <template v-else-if="data">
      <!-- Level + progress toward the next (no raw score — not a ladder). -->
      <div class="flex items-center gap-3">
        <span
          class="inline-flex items-center justify-center w-10 h-10 rounded-full bg-slate text-parchment font-display text-lg shrink-0"
          :title="`Level ${data.level}`"
        >
          {{ data.level }}
        </span>
        <div class="min-w-0 flex-1">
          <p class="text-vellum text-xs">
            Level {{ data.level }}<span v-if="data.progress.at_max"> · max</span>
          </p>
          <div
            v-if="!data.progress.at_max"
            class="mt-1 h-1.5 rounded-full bg-obsidian overflow-hidden"
            role="progressbar"
            :aria-valuenow="data.progress.pct"
            aria-valuemin="0"
            aria-valuemax="100"
          >
            <div class="h-full bg-accent rounded-full" :style="{ width: data.progress.pct + '%' }"></div>
          </div>
        </div>
      </div>

      <!-- Streak. -->
      <p v-if="data.current_streak > 0" class="mt-3 text-sm text-vellum">
        🔥 {{ data.current_streak }}-day streak<span
          v-if="data.longest_streak > data.current_streak"
          class="text-ash"
        >
          · best {{ data.longest_streak }}</span
        >
      </p>

      <!-- Earned badges. -->
      <div class="mt-4">
        <div class="flex items-baseline justify-between gap-2">
          <p v-if="data.badges.length === 0" class="text-ash text-sm">No badges yet.</p>
          <p v-else-if="isSelf" class="text-ash text-xs">Pin up to 3 to show next to your name.</p>
        </div>
        <ul v-if="data.badges.length" class="flex flex-wrap gap-2 mt-1">
          <li
            v-for="b in data.badges"
            :key="b.id"
            class="inline-flex items-center gap-1.5 rounded-full pl-1.5 py-1 text-xs"
            :class="isSelf ? 'pr-1' : 'pr-2.5'"
            :style="{ backgroundColor: b.color + '22', color: b.color, border: `1px solid ${b.color}` }"
            :title="isTiered(b) ? `${tierTitle(b)} — ${b.description}` : b.description"
          >
            <span aria-hidden="true">{{ b.icon }}</span>
            <span class="font-medium text-parchment">{{ b.name }}</span>
            <span v-if="isTiered(b)" class="text-[10px] font-medium" :aria-label="tierTitle(b)">{{
              tierNumeral(b.tier)
            }}</span>
            <button
              v-if="isSelf"
              type="button"
              class="inline-flex items-center justify-center w-5 h-5 rounded-full focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              :class="pinned.includes(b.id) ? 'text-accent' : 'text-ash hover:text-vellum'"
              :disabled="!pinned.includes(b.id) && pinned.length >= 3"
              :title="pinTitle(b.id)"
              :aria-pressed="pinned.includes(b.id)"
              @click="togglePin(b.id)"
            >
              <Pin :size="13" />
            </button>
          </li>
        </ul>
        <p v-if="pinError" class="text-error text-xs mt-1" role="alert">{{ pinError }}</p>
      </div>

      <!-- Your own place on every track and what's next. Only ever on your
           own profile: these are your numbers, not something to compare. -->
      <div v-if="data.tracks?.length" class="mt-5">
        <h3 class="text-vellum text-xs uppercase tracking-wide mb-2">Your progress</h3>
        <ul class="space-y-3">
          <li v-for="t in data.tracks" :key="t.track" class="flex items-start gap-3">
            <span class="text-lg leading-none mt-0.5" aria-hidden="true">{{ t.icon }}</span>
            <div class="min-w-0 flex-1">
              <p class="text-sm text-parchment">
                {{ t.name }}
                <span class="text-ash text-xs">
                  · {{ t.tier ? `${t.tier_name} (${tierNumeral(t.tier)})` : "not started" }}
                </span>
              </p>
              <template v-if="t.next">
                <div
                  class="mt-1 h-1.5 rounded-full bg-obsidian overflow-hidden"
                  role="progressbar"
                  :aria-valuenow="t.pct"
                  aria-valuemin="0"
                  aria-valuemax="100"
                  :aria-label="`${t.name}: ${t.pct}% of the way to ${t.next.name}`"
                >
                  <div class="h-full rounded-full" :style="{ width: t.pct + '%', backgroundColor: t.color }"></div>
                </div>
                <p class="text-ash text-xs mt-1">
                  Next: {{ t.next.name }} at {{ formatCount(t.next.threshold) }} {{ t.unit }} · you're at
                  {{ formatCount(t.value) }}
                </p>
              </template>
              <p v-else class="text-ash text-xs mt-0.5">Top tier reached.</p>
            </div>
          </li>
        </ul>
      </div>
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { Pin } from "lucide-vue-next";
import { achievementsApi, type Achievements } from "../api/achievements";
import { badgesApi } from "../api/badges";
import { useBadgesStore } from "../stores/badges";
import { useSessionStore } from "../stores/session";
import { isTiered, tierNumeral, tierTitle } from "../utils/tiers";

const props = defineProps<{ userId: string | null | undefined }>();
const session = useSessionStore();
const badgesStore = useBadgesStore();

const data = ref<Achievements | null>(null);
const loading = ref(false);
const error = ref(false);
const pinned = ref<string[]>([]);
const pinError = ref("");

// Your own badges, and pinning is a thing you can do to them — unless you are
// suspended, when the pin is a write the server refuses. Offering a control
// that can only fail is worse than not offering it.
const isSelf = computed(
  () => !!props.userId && props.userId === session.user?.id && !session.isSuspended,
);

function formatCount(n: number): string {
  return Math.floor(n).toLocaleString();
}

function pinTitle(id: string): string {
  if (pinned.value.includes(id)) return "Unpin";
  return pinned.value.length >= 3 ? "You can pin at most 3" : "Pin next to your name";
}

async function togglePin(id: string) {
  const previous = pinned.value;
  if (previous.includes(id)) {
    pinned.value = previous.filter((x) => x !== id);
  } else {
    if (previous.length >= 3) return;
    pinned.value = [...previous, id];
  }
  pinError.value = "";
  try {
    const res = await badgesApi.setPins(pinned.value);
    pinned.value = res.data.pinned; // server is the source of truth (order/validity)
    await badgesStore.refresh(); // reflect immediately next to the name
  } catch {
    // Optimistic, so the pin answers at once; a refused save puts it back and
    // says so rather than showing a pin the server does not have.
    pinned.value = previous;
    pinError.value = "Couldn’t save that. Try again.";
  }
}

async function load(id: string) {
  loading.value = true;
  error.value = false;
  data.value = null;
  try {
    const res = await achievementsApi.get(id);
    data.value = res.data;
    pinned.value = [...res.data.pinned_badge_ids];
  } catch {
    error.value = true;
  } finally {
    loading.value = false;
  }
}

watch(
  () => props.userId,
  (id) => {
    if (id) load(id);
  },
  { immediate: true },
);
</script>
