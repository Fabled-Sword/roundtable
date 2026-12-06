<template>
  <!-- The last step of deciding a date: turning the winning option into a real
       event so nobody has to re-enter it. Pre-filled from the poll, because the
       group already did the deciding — this should be a confirmation, not a
       second form. -->
  <BaseModal label="Put it on the calendar" size="md" @close="close">
    <template #header>
      <h2 class="font-display text-lg text-parchment">Put it on the calendar</h2>
    </template>

    <div class="flex-1 overflow-y-auto px-4 py-3 space-y-3">
      <!-- Which date, and why it's the one. The organiser can override: the
           vote is information, not a verdict. -->
      <div>
        <label for="promote-option" class="block text-vellum text-xs uppercase tracking-wide mb-1">
          Date
        </label>
        <select
          id="promote-option"
          v-model="optionId"
          class="w-full px-3 py-2 rounded-md bg-obsidian border-hairline text-parchment text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        >
          <option v-for="o in dated" :key="o.id" :value="o.id">
            {{ optionLabel(o) }} — {{ o.votes }} {{ o.votes === 1 ? "vote" : "votes" }}{{ o.id === winnerId ? " · most votes" : "" }}
          </option>
        </select>
      </div>

      <div>
        <label for="promote-title" class="block text-vellum text-xs uppercase tracking-wide mb-1">
          Title
        </label>
        <input
          id="promote-title"
          ref="titleInput"
          v-model="title"
          type="text"
          :maxlength="TITLE_MAX"
          placeholder="What is it?"
          class="w-full px-3 py-2 rounded-md bg-obsidian border-hairline text-parchment text-sm placeholder-ash focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          @keydown.enter.prevent="submit"
        />
      </div>

      <!-- An all-day option is a calendar date, so a duration would be
           meaningless — the field goes away rather than sitting there inert. -->
      <div v-if="!selectedAllDay">
        <label for="promote-duration" class="block text-vellum text-xs uppercase tracking-wide mb-1">
          How long
        </label>
        <select
          id="promote-duration"
          v-model.number="duration"
          class="w-full px-3 py-2 rounded-md bg-obsidian border-hairline text-parchment text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        >
          <option v-for="d in DURATIONS" :key="d.minutes" :value="d.minutes">{{ d.label }}</option>
        </select>
      </div>

      <div>
        <label for="promote-location" class="block text-vellum text-xs uppercase tracking-wide mb-1">
          Where <span class="text-ash normal-case">(optional)</span>
        </label>
        <input
          id="promote-location"
          v-model="location"
          type="text"
          maxlength="200"
          class="w-full px-3 py-2 rounded-md bg-obsidian border-hairline text-parchment text-sm placeholder-ash focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        />
      </div>

      <p v-if="error" class="text-error text-sm" role="alert">{{ error }}</p>
    </div>

    <div class="px-4 py-3 border-t-hairline flex justify-end gap-2">
      <BaseButton variant="ghost" type="button" @click="close">Cancel</BaseButton>
      <BaseButton type="button" :disabled="!canSubmit" @click="submit">
        {{ saving ? "Adding…" : "Add to calendar" }}
      </BaseButton>
    </div>
  </BaseModal>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from "vue";
import { pollsApi } from "../api/polls";
import type { EventSummary } from "../api/events";
import type { Poll, PollOption } from "../api/posts";
import BaseButton from "./BaseButton.vue";
import { eventDayLabel } from "../utils/eventTime";
import BaseModal from "./BaseModal.vue";

// Same ceiling the events endpoint enforces.
const TITLE_MAX = 140;
const DURATIONS = [
  { minutes: 30, label: "30 minutes" },
  { minutes: 60, label: "1 hour" },
  { minutes: 90, label: "1½ hours" },
  { minutes: 120, label: "2 hours" },
  { minutes: 180, label: "3 hours" },
  { minutes: 240, label: "4 hours" },
  { minutes: 480, label: "All evening" },
];

const props = defineProps<{ poll: Poll; titleSeed?: string }>();
const emit = defineEmits<{ close: []; promoted: [payload: { poll: Poll; event: EventSummary }] }>();

const dated = computed(() => props.poll.options.filter((o) => o.starts_at));

// Mirrors the server's rule (polls/service.pick_winner): most votes, ties to
// the earlier date. Shown as a hint and used as the default selection; the
// server decides for real if no option is sent.
const winnerId = computed(() => {
  let best: PollOption | null = null;
  for (const o of dated.value) {
    if (o.votes <= 0) continue;
    if (
      !best ||
      o.votes > best.votes ||
      (o.votes === best.votes && Date.parse(o.starts_at!) < Date.parse(best.starts_at!))
    ) {
      best = o;
    }
  }
  return best?.id ?? dated.value[0]?.id ?? "";
});

const optionId = ref(winnerId.value);
const title = ref((props.titleSeed ?? "").slice(0, TITLE_MAX));
const duration = ref(60);
const location = ref("");
const saving = ref(false);
const error = ref("");
const titleInput = ref<HTMLInputElement | null>(null);

const selected = computed(() => dated.value.find((o) => o.id === optionId.value) ?? null);
const selectedAllDay = computed(() => selected.value?.all_day === true);
const canSubmit = computed(() => !!title.value.trim() && !!optionId.value && !saving.value);

function optionLabel(o: PollOption): string {
  if (!o.starts_at) return o.text;
  const day = eventDayLabel(o.starts_at, o.all_day);
  if (o.all_day) return o.text ? `${day} — ${o.text}` : day;
  const time = new Date(o.starts_at).toLocaleTimeString(undefined, {
    hour: "numeric",
    minute: "2-digit",
  });
  return o.text ? `${day}, ${time} — ${o.text}` : `${day}, ${time}`;
}

function close() {
  emit("close");
}

onMounted(async () => {
  await nextTick();
  titleInput.value?.focus();
  titleInput.value?.select();
});

async function submit() {
  if (!canSubmit.value) return;
  saving.value = true;
  error.value = "";
  try {
    const res = await pollsApi.promote(props.poll.id, {
      title: title.value.trim(),
      option_id: optionId.value,
      duration_minutes: selectedAllDay.value ? 0 : duration.value,
      location: location.value.trim() || undefined,
    });
    emit("promoted", res.data);
    emit("close");
  } catch {
    error.value = "Couldn’t add that to the calendar. Try again.";
  } finally {
    saving.value = false;
  }
}
</script>
