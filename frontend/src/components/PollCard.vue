<template>
  <div class="mt-3 rounded-lg border border-pewter bg-obsidian/40 p-3 space-y-2">
    <ul class="space-y-1.5">
      <li v-for="o in poll.options" :key="o.id">
        <button
          type="button"
          class="relative w-full text-left rounded-md border overflow-hidden focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          :class="[
            poll.is_closed ? 'cursor-default border-pewter' : 'hover:border-accent',
            o.voted ? 'border-accent' : 'border-pewter',
          ]"
          :disabled="voting || poll.is_closed"
          @click="choose(o)"
        >
          <span class="absolute inset-y-0 left-0 bg-accent/15" :style="{ width: pct(o) + '%' }"></span>
          <span class="relative flex items-center justify-between gap-2 px-3 py-1.5 text-sm">
            <span class="flex items-center gap-1.5 min-w-0">
              <Check v-if="o.voted" :size="14" class="text-accent shrink-0" />
              <!-- On a scheduling poll the DATE is the label; any text the
                   author added rides along as flavour. -->
              <span class="text-parchment truncate">{{ label(o) }}</span>
              <span v-if="o.starts_at && o.text" class="text-ash text-xs truncate">{{ o.text }}</span>
            </span>
            <span class="text-ash text-xs shrink-0 tabular-nums">{{ o.votes }}</span>
          </span>
        </button>
      </li>
    </ul>
    <div class="flex items-center justify-between gap-2 text-ash text-xs">
      <span>
        {{ poll.total_voters }} {{ poll.total_voters === 1 ? "vote" : "votes" }}
        <span v-if="poll.multiple_choice"> · pick several</span>
        <span v-if="poll.is_closed" class="text-vellum"> · closed</span>
      </span>
      <span class="flex items-center gap-2 shrink-0">
        <!-- The outcome, once it exists: the decision led somewhere, and the
             card says where instead of leaving people to go find it. -->
        <router-link
          v-if="poll.event_id"
          :to="`/events/${poll.event_id}`"
          class="flex items-center gap-1 text-accent hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
        >
          <CalendarCheck :size="13" /> On the calendar
        </router-link>
        <!-- Deciding a date and having a date shouldn't be two chores. Offered
             only once the poll is closed — promoting a live poll would freeze a
             result people are still changing. -->
        <button
          v-else-if="canClose && poll.is_scheduling && poll.is_closed"
          type="button"
          class="flex items-center gap-1 text-accent hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
          @click="promoting = true"
        >
          <CalendarPlus :size="13" /> Add to calendar
        </button>
        <button
          v-if="canClose && !poll.is_closed"
          type="button"
          class="text-vellum hover:text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
          @click="closePoll"
        >
          Close poll
        </button>
      </span>
    </div>

    <PollToEventDialog
      v-if="promoting"
      :poll="poll"
      :title-seed="titleSeed"
      @close="promoting = false"
      @promoted="onPromoted"
    />
  </div>
</template>

<script setup lang="ts">
import { ref } from "vue";
import { CalendarCheck, CalendarPlus, Check } from "lucide-vue-next";
import type { EventSummary } from "../api/events";
import { pollsApi } from "../api/polls";
import type { Poll, PollOption } from "../api/posts";
import PollToEventDialog from "./PollToEventDialog.vue";
import { eventDayLabel } from "../utils/eventTime";

// titleSeed: the post's text, used to pre-fill the event title — the question
// ("when should we do game night?") is usually most of the answer.
const props = defineProps<{ poll: Poll; canClose?: boolean; titleSeed?: string }>();
const emit = defineEmits<{ updated: [poll: Poll] }>();

const voting = ref(false);
const promoting = ref(false);

// A dated option shows its date as the label; a plain one shows its text.
function label(o: PollOption): string {
  if (!o.starts_at) return o.text;
  const day = eventDayLabel(o.starts_at, o.all_day);
  if (o.all_day) return day;
  const time = new Date(o.starts_at).toLocaleTimeString(undefined, {
    hour: "numeric",
    minute: "2-digit",
  });
  return `${day}, ${time}`;
}

function onPromoted(payload: { poll: Poll; event: EventSummary }) {
  emit("updated", payload.poll);
}

// Bar fills relative to the current leader so the spread reads at a glance.
function pct(o: PollOption): number {
  const max = Math.max(1, ...props.poll.options.map((x) => x.votes));
  return Math.round((o.votes / max) * 100);
}

async function choose(o: PollOption) {
  if (props.poll.is_closed || voting.value) return;
  let next: string[];
  if (props.poll.multiple_choice) {
    const cur = new Set(props.poll.options.filter((x) => x.voted).map((x) => x.id));
    if (cur.has(o.id)) cur.delete(o.id);
    else cur.add(o.id);
    next = [...cur];
  } else {
    // Single choice: clicking your current pick again clears it.
    next = o.voted ? [] : [o.id];
  }
  voting.value = true;
  try {
    const res = await pollsApi.vote(props.poll.id, next);
    emit("updated", res.data);
  } catch {
    // leave the prior state in place
  } finally {
    voting.value = false;
  }
}

async function closePoll() {
  try {
    const res = await pollsApi.close(props.poll.id);
    emit("updated", res.data);
  } catch {
    // ignore
  }
}
</script>
