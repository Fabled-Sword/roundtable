<template>
  <section class="space-y-4">
    <div class="space-y-1">
      <h2 class="text-parchment text-sm font-medium">Insights</h2>
      <p class="text-ash text-xs">
        Whether this community is alive, and whether conversations are actually being kept.
      </p>
    </div>

    <!-- Filters in one row above what they filter, so the window a number
         belongs to is readable without scrolling back up to find it. -->
    <div class="flex flex-wrap items-center gap-1.5">
      <button
        v-for="w in WINDOWS"
        :key="w"
        type="button"
        class="shrink-0 rounded-full border px-2.5 py-1 text-xs focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        :class="
          days === w ? 'border-accent bg-accent/20 text-parchment' : 'border-pewter text-vellum hover:text-parchment'
        "
        :aria-pressed="days === w"
        @click="select(w)"
      >
        {{ w }} days
      </button>
    </div>

    <p v-if="error" class="text-error text-xs">{{ error }}</p>
    <p v-else-if="!data" class="text-ash text-xs">Counting…</p>

    <template v-else>
      <!-- ── Is anyone here ── -->
      <dl class="grid gap-3 sm:grid-cols-3">
        <div v-for="tile in tiles" :key="tile.label" class="rounded-md border border-pewter bg-iron p-3 space-y-1">
          <dt class="text-ash text-xs">{{ tile.label }}</dt>
          <dd class="text-parchment text-2xl tabular-nums">{{ tile.value.toLocaleString() }}</dd>
          <!-- The comparison is spelled out in words and an arrow rather than
               painted. A drop in messages is not a fault, and the status colours
               are reserved for things that ARE — colouring an ordinary number
               red tells an owner to feel something the data has not earned. -->
          <p class="text-ash text-[11px]">
            <span aria-hidden="true">{{ arrow(tile.delta) }}</span>
            {{ describeDelta(tile.delta) }} vs the previous {{ data.window_days }} days
          </p>
          <p v-if="tile.note" class="text-ash text-[11px]">{{ tile.note }}</p>
        </div>
      </dl>

      <!-- ── Is the idea working ── -->
      <div class="rounded-md border border-pewter bg-iron p-3 space-y-2">
        <h3 class="text-parchment text-sm font-medium">Conversations kept</h3>
        <p class="text-ash text-xs">
          Promoting is the only way a conversation reaches the stream, so this is the one number that
          says whether the thing this place does differently is being used — not just whether people
          are talking.
        </p>

        <!-- Nothing found is NOT nothing kept, and a 0% would say the wrong one
             of those. The engine has to run before this can mean anything. -->
        <p v-if="data.promotions.bursts === 0" class="text-vellum text-sm">
          No lively stretches found yet in this window.
          <span class="text-ash">
            The engine looks every few hours, so a quiet spell or a young instance both read like this.
          </span>
        </p>

        <template v-else>
          <p class="text-parchment text-sm">
            <span class="tabular-nums">{{ data.promotions.promoted.toLocaleString() }}</span>
            of
            <span class="tabular-nums">{{ data.promotions.bursts.toLocaleString() }}</span>
            {{ data.promotions.bursts === 1 ? "lively stretch was" : "lively stretches were" }} kept
            <span class="text-ash tabular-nums">({{ keptPercent }}%)</span>
          </p>
          <div class="h-1.5 rounded-full bg-slate overflow-hidden">
            <div class="h-full rounded-full bg-accent" :style="{ width: `${Math.min(100, keptPercent)}%` }"></div>
          </div>
        </template>
      </div>

      <!-- ── Who is slipping away ── -->
      <div class="rounded-md border border-pewter bg-iron p-3 space-y-3">
        <div class="space-y-1">
          <h3 class="text-parchment text-sm font-medium">Who has gone quiet</h3>
          <p class="text-ash text-xs">
            Members who have stopped showing up, and how long ago. This is absence only — nothing here
            ranks anyone by what they post. Members are told you can see when they were last here.
          </p>
        </div>

        <p v-if="!data.drifting.members.length" class="text-vellum text-sm">
          Nobody has drifted off.
          <span class="text-ash">Counted from {{ data.drifting.quiet_after_days }} days away.</span>
        </p>

        <ul v-else class="space-y-2">
          <li
            v-for="m in data.drifting.members"
            :key="m.id"
            class="flex items-baseline justify-between gap-3 border-hairline rounded p-2"
          >
            <span class="min-w-0">
              <span class="text-parchment text-sm">{{ m.display_name }}</span>
              <span class="text-ash text-xs"> @{{ m.handle }}</span>
            </span>
            <span class="shrink-0 text-right">
              <span class="text-vellum text-sm tabular-nums">{{ m.days_away }} days</span>
              <!-- The streak they lost, when there was one. A regular who
                   stopped is a different message from someone who was never
                   here much, and the difference is the whole reason to look. -->
              <span v-if="m.streak_lost" class="block text-ash text-[11px] tabular-nums">
                {{ m.streak_lost }}-day streak ended
              </span>
            </span>
          </li>
        </ul>

        <p v-if="data.drifting.never_seen" class="text-ash text-xs">
          {{ data.drifting.never_seen }}
          {{ data.drifting.never_seen === 1 ? "account was" : "accounts were" }} made and never used — usually
          an invite that did not land.
        </p>
      </div>

      <!-- ── Rooms nobody is keeping up with ── -->
      <div v-if="data.drifting.rooms.length" class="rounded-md border border-pewter bg-iron p-3 space-y-2">
        <div class="space-y-1">
          <h3 class="text-parchment text-sm font-medium">Channels going unread</h3>
          <p class="text-ash text-xs">
            A channel nobody opens is a different problem from a member who left, and it has a different
            fix.
          </p>
        </div>
        <ul class="space-y-2">
          <li
            v-for="r in data.drifting.rooms"
            :key="r.id"
            class="flex items-baseline justify-between gap-3 border-hairline rounded p-2"
          >
            <span class="text-parchment text-sm min-w-0 truncate">#{{ r.name }}</span>
            <span class="shrink-0 text-right">
              <span v-if="r.behind" class="text-vellum text-sm tabular-nums">
                {{ r.behind }} of {{ r.members }} behind
              </span>
              <span v-else class="text-vellum text-sm">nobody has posted</span>
              <span v-if="r.silent_days !== null" class="block text-ash text-[11px] tabular-nums">
                quiet {{ r.silent_days }} days
              </span>
            </span>
          </li>
        </ul>
      </div>

      <p class="text-ash text-[11px]">
        Counted {{ generatedAt }}. Figures are cached for up to a minute.
      </p>
    </template>
  </section>
</template>

<script setup lang="ts">
/**
 * The owner's instrument. Every figure below existed in the database and none of it was
 * reachable without a psql prompt.
 *
 * Deliberately tiles and one proportion bar, with no time series. The
 * communities this product is for are small, and a sparkline over four people
 * is a picture of noise that reads as insight. A number with a direction beside
 * it answers the question ("is this going up") at the size these instances
 * actually are; when one grows enough for a trend line to mean something, that
 * is a change worth making on purpose.
 *
 * The drift panel is the only part that names anybody, and it is bounded on
 * purpose: it shows ABSENCE — who has not been seen, and for how long — and
 * never a ranking of who contributes most. `pulse_score` is documented as never
 * being shown as a number, and an owner screen that sorts people by output is a
 * scoreboard nobody asked to be on. Absence is the useful half anyway: you
 * message someone you miss.
 *
 * Members are told this exists — the welcome disclosure says the community's
 * admins can see when they were last here.
 */
import { computed, onMounted, ref } from "vue";
import { adminApi, type CommunityInsights } from "../api/admin";
import { apiDetail } from "../api/client";

// Mirrors _INSIGHT_WINDOWS in admin/routes.py: the server accepts these and
// silently falls back to its default for anything else, so an extra value here
// would render a window the numbers do not belong to.
const WINDOWS = [7, 30, 90] as const;

const data = ref<CommunityInsights | null>(null);
const error = ref("");
const days = ref<number>(30);

async function load() {
  error.value = "";
  try {
    data.value = (await adminApi.insights(days.value)).data;
  } catch (e) {
    error.value = apiDetail(e) ?? "Could not read the insights.";
  }
}

function select(w: number) {
  if (days.value === w) return;
  days.value = w;
  // Blank the old window's figures rather than leaving them under the new
  // label — a stale number wearing the wrong heading is worse than a spinner.
  data.value = null;
  void load();
}

const tiles = computed(() => {
  const d = data.value;
  if (!d) return [];
  return [
    {
      label: "Members who showed up",
      value: d.members.active,
      delta: d.members.active - d.members.active_prior,
      // Visiting is enough — `last_active_on` is written on a visit, not on a
      // post (streaks were repointed to presence deliberately). Saying
      // "took part" here would be the flattering reading and the false one.
      note: `of ${d.members.total.toLocaleString()} members — visiting counts, posting is not required`,
    },
    {
      label: "New members",
      value: d.members.joined,
      delta: d.members.joined - d.members.joined_prior,
      note: "",
    },
    {
      label: "Messages",
      value: d.messages.count,
      delta: d.messages.count - d.messages.count_prior,
      note: "",
    },
  ];
});

// A bare `<` inside a template interpolation is a parser hazard, so the glyph
// is chosen here rather than inline. Decorative: `describeDelta` beside it says
// the same thing in words, which is what a screen reader gets.
function arrow(delta: number): string {
  if (delta > 0) return "↑";
  if (delta < 0) return "↓";
  return "→";
}

// Absolute, never a percentage. Going from one to three is a +200% that means
// nothing at this size; "2 more" is the same fact without the false drama.
function describeDelta(delta: number): string {
  if (delta === 0) return "no change";
  const n = Math.abs(delta).toLocaleString();
  return delta > 0 ? `${n} more` : `${n} fewer`;
}

const keptPercent = computed(() => {
  const p = data.value?.promotions;
  if (!p || p.bursts === 0) return 0;
  return Math.round((p.promoted / p.bursts) * 100);
});

const generatedAt = computed(() =>
  data.value ? new Date(data.value.generated_at).toLocaleString() : ""
);

onMounted(load);
</script>
