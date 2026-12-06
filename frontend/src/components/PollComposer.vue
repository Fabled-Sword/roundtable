<template>
  <!-- Asking a question in a channel. Options plus a closing time, because a
       poll pins itself and a pin with no clock squats forever — the expiry is
       what lets it retire on its own. -->
  <div class="border-t-hairline p-3 bg-obsidian/40 space-y-3">
    <div class="flex items-center justify-between gap-2">
      <h3 class="text-parchment text-sm font-medium">Ask the channel</h3>
      <button
        type="button"
        class="text-ash hover:text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
        aria-label="Cancel poll"
        @click="emit('cancel')"
      >
        <X :size="16" />
      </button>
    </div>

    <div>
      <label :for="`poll-q-${uid}`" class="block text-vellum text-xs uppercase tracking-wide mb-1">
        Question
      </label>
      <input
        :id="`poll-q-${uid}`"
        ref="questionInput"
        v-model="question"
        type="text"
        maxlength="280"
        placeholder="What are we deciding?"
        class="w-full px-3 py-2 rounded-md bg-obsidian border-hairline text-parchment text-sm placeholder-ash focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
      />
    </div>

    <div>
      <div class="flex items-center justify-between gap-2 mb-1">
        <span class="text-vellum text-xs uppercase tracking-wide">
          {{ dated ? "Which day?" : "Options" }}
        </span>
        <!-- A poll about dates can end on the calendar; a poll about anything
             else can't. Choosing here is what makes that possible later. -->
        <label class="flex items-center gap-1.5 text-vellum text-xs">
          <input v-model="dated" type="checkbox" class="accent-accent" /> Pick a date
        </label>
      </div>
      <ul v-if="dated" class="space-y-1.5">
        <li v-for="(_, i) in dateOptions" :key="i" class="flex flex-wrap items-center gap-2">
          <input
            v-model="dateOptions[i].date"
            type="date"
            :aria-label="`Option ${i + 1} date`"
            class="px-3 py-1.5 rounded-md bg-obsidian border-hairline text-parchment text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          />
          <input
            v-if="!allDay"
            v-model="dateOptions[i].time"
            type="time"
            :aria-label="`Option ${i + 1} time`"
            class="px-3 py-1.5 rounded-md bg-obsidian border-hairline text-parchment text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          />
          <input
            v-model="dateOptions[i].text"
            type="text"
            :maxlength="OPTION_MAX"
            placeholder="Note (optional)"
            :aria-label="`Option ${i + 1} note`"
            class="flex-1 min-w-[8rem] px-3 py-1.5 rounded-md bg-obsidian border-hairline text-parchment text-sm placeholder-ash focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          />
          <button
            v-if="dateOptions.length > MIN_OPTIONS"
            type="button"
            class="shrink-0 p-1 rounded text-ash hover:text-error focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            :aria-label="`Remove option ${i + 1}`"
            @click="dateOptions.splice(i, 1)"
          >
            <X :size="14" />
          </button>
        </li>
      </ul>
      <ul v-else class="space-y-1.5">
        <li v-for="(_, i) in options" :key="i" class="flex items-center gap-2">
          <input
            v-model="options[i]"
            type="text"
            :maxlength="OPTION_MAX"
            :placeholder="`Option ${i + 1}`"
            :aria-label="`Option ${i + 1}`"
            class="flex-1 px-3 py-1.5 rounded-md bg-obsidian border-hairline text-parchment text-sm placeholder-ash focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          />
          <button
            v-if="options.length > MIN_OPTIONS"
            type="button"
            class="shrink-0 p-1 rounded text-ash hover:text-error focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            :aria-label="`Remove option ${i + 1}`"
            @click="options.splice(i, 1)"
          >
            <X :size="14" />
          </button>
        </li>
      </ul>
      <button
        v-if="optionCount < MAX_OPTIONS"
        type="button"
        class="mt-1.5 text-accent text-xs hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
        @click="addOption"
      >
        + Add option
      </button>
    </div>

    <div class="flex flex-wrap items-end gap-3">
      <div>
        <label :for="`poll-close-${uid}`" class="block text-vellum text-xs uppercase tracking-wide mb-1">
          Closes
        </label>
        <select
          :id="`poll-close-${uid}`"
          v-model.number="closesInHours"
          class="px-3 py-1.5 rounded-md bg-obsidian border-hairline text-parchment text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        >
          <option v-for="c in CLOSE_CHOICES" :key="c.hours" :value="c.hours">{{ c.label }}</option>
        </select>
      </div>
      <label v-if="dated" class="flex items-center gap-2 text-vellum text-sm pb-1.5">
        <input v-model="allDay" type="checkbox" class="accent-accent" />
        All day
      </label>
      <label class="flex items-center gap-2 text-vellum text-sm pb-1.5">
        <input v-model="multipleChoice" type="checkbox" class="accent-accent" />
        Allow more than one answer
      </label>
    </div>

    <p v-if="error" class="text-error text-xs" role="alert">{{ error }}</p>

    <!-- What happens next, said plainly: a poll behaves unlike anything else in
         the channel, and finding that out afterwards is worse than being told. -->
    <p class="text-ash text-xs">
      Pinned to the channel until you answer it, then again while the result is up.
      <template v-if="dated">Once it closes, you can turn the winning date into an event.</template>
    </p>

    <div class="flex justify-end gap-2">
      <BaseButton variant="ghost" @click="emit('cancel')">Cancel</BaseButton>
      <BaseButton :disabled="!canSend" @click="send">
        {{ sending ? "Asking…" : "Ask" }}
      </BaseButton>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from "vue";
import { X } from "lucide-vue-next";
import BaseButton from "./BaseButton.vue";
import type { PollDateOption, PollDraft } from "../api/chat";
import { textToDoc, type TipTapDoc } from "../api/posts";
import { combineToIso, dateToUtcIso } from "../utils/eventTime";

// Mirrors polls/service.py — the server rejects anything outside these, so
// enforcing them here is about not offering an action that will bounce.
const MIN_OPTIONS = 2;
const MAX_OPTIONS = 10;
const OPTION_MAX = 100;

const CLOSE_CHOICES = [
  { hours: 1, label: "In an hour" },
  { hours: 6, label: "In 6 hours" },
  { hours: 24, label: "Tomorrow" },
  { hours: 72, label: "In 3 days" },
  { hours: 168, label: "In a week" },
];

const emit = defineEmits<{
  cancel: [];
  send: [payload: { doc: TipTapDoc; poll: PollDraft }];
}>();

const uid = Math.random().toString(36).slice(2, 8);
const question = ref("");
const options = ref<string[]>(["", ""]);
const closesInHours = ref(24);
const multipleChoice = ref(false);
const sending = ref(false);
const error = ref("");
const questionInput = ref<HTMLInputElement | null>(null);

// A scheduling poll: the options are candidate dates, which is what lets the
// winner become a calendar event once the poll has closed.
const dated = ref(false);
const allDay = ref(false);
const DEFAULT_TIME = "19:00";
const dateOptions = ref<{ date: string; time: string; text: string }[]>([
  { date: "", time: DEFAULT_TIME, text: "" },
  { date: "", time: DEFAULT_TIME, text: "" },
]);

const optionCount = computed(() => (dated.value ? dateOptions.value : options.value).length);

function addOption() {
  if (optionCount.value >= MAX_OPTIONS) return;
  if (dated.value) {
    // Candidate dates for one thing are usually at the same hour, so the new
    // row starts at the last row's time.
    const last = dateOptions.value[dateOptions.value.length - 1];
    dateOptions.value.push({ date: "", time: last?.time || DEFAULT_TIME, text: "" });
  } else {
    options.value.push("");
  }
}

const filled = computed(() => options.value.map((o) => o.trim()).filter(Boolean));
// An all-day option is a calendar date with no timezone; a timed one is an
// instant in the asker's own timezone.
const filledDates = computed<PollDateOption[]>(() =>
  dateOptions.value
    .filter((o) => o.date && (allDay.value || o.time))
    .map((o) => ({
      text: o.text.trim(),
      starts_at: allDay.value ? dateToUtcIso(o.date) : combineToIso(o.date, o.time),
      all_day: allDay.value,
    })),
);
const ready = computed(() => (dated.value ? filledDates.value : filled.value).length >= MIN_OPTIONS);
const canSend = computed(() => question.value.trim().length > 0 && ready.value && !sending.value);

onMounted(async () => {
  await nextTick();
  questionInput.value?.focus();
});

function send() {
  if (!canSend.value) return;
  error.value = "";
  sending.value = true;
  // The question is the message body — a poll is a message that happens to
  // carry options, not a separate kind of thing in the channel.
  emit("send", {
    doc: textToDoc(question.value.trim()),
    poll: {
      options: dated.value ? filledDates.value : filled.value,
      closes_at: new Date(Date.now() + closesInHours.value * 3600_000).toISOString(),
      multiple_choice: multipleChoice.value,
    },
  });
}

/** Let the parent hand back control when the send fails. */
defineExpose({
  fail(message: string) {
    error.value = message;
    sending.value = false;
  },
});
</script>
