<template>
  <!-- Create form + an upcoming-events agenda, grouped by day. Reused by the
       calendar page (community) and the group view (a group's events). -->
  <div class="space-y-3">
    <div class="flex items-center justify-between gap-3">
      <h2 v-if="label" class="text-vellum text-[11px] font-medium uppercase tracking-wide">{{ label }}</h2>
      <span v-else></span>
      <BaseButton v-if="!creating" variant="ghost" @click="creating = true">New event</BaseButton>
    </div>

    <form v-if="creating" class="bg-iron border border-pewter rounded-lg p-3 space-y-2" @submit.prevent="submitCreate">
      <BaseInput v-model="form.title" label="Title" :error="formError || undefined" required />

      <EventFormFields :form="form" />
      <RepeatFields :spec="repeat" />
      <div class="flex gap-2">
        <BaseButton type="submit" :disabled="busy || !canSubmit">
          {{ busy ? "Creating…" : "Create event" }}
        </BaseButton>
        <BaseButton type="button" variant="ghost" @click="creating = false">Cancel</BaseButton>
      </div>
    </form>

    <p v-if="loading" class="text-ash text-sm">Loading…</p>
    <p v-else-if="events.length === 0" class="text-ash text-sm">No upcoming events.</p>
    <div v-else class="space-y-3">
      <div v-for="[day, dayEvents] in grouped" :key="day">
        <p class="text-vellum text-xs font-medium mb-1">{{ day }}</p>
        <ul class="space-y-1.5">
          <li v-for="e in dayEvents" :key="`${e.id}:${e.occurrence_start ?? ''}`">
            <EventRow :event="e" />
          </li>
        </ul>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import { eventsApi, type EventSummary } from "../api/events";
import { blankEventForm, formDurationMinutes } from "../utils/eventForm";
import { addMinutesIso, combineToIso, dateToUtcIso, eventDayLabel } from "../utils/eventTime";
import { emptyRepeat, repeatPayload } from "../utils/recurrence";
import BaseButton from "./BaseButton.vue";
import BaseInput from "./BaseInput.vue";
import EventFormFields from "./EventFormFields.vue";
import RepeatFields from "./RepeatFields.vue";
import EventRow from "./EventRow.vue";

const props = defineProps<{ groupId?: string; label?: string }>();
const label = props.label ?? "Events";

const events = ref<EventSummary[]>([]);
const loading = ref(true);
const creating = ref(false);
const busy = ref(false);
const formError = ref("");

const form = reactive(blankEventForm());
const repeat = reactive(emptyRepeat());

const canSubmit = computed(
  () => !!form.title.trim() && !!form.startDate && (form.allDay || !!form.startTime),
);

const grouped = computed<[string, EventSummary[]][]>(() => {
  const map = new Map<string, EventSummary[]>();
  for (const e of events.value) {
    const key = eventDayLabel(e.starts_at, e.all_day);
    if (!map.has(key)) map.set(key, []);
    map.get(key)!.push(e);
  }
  return [...map.entries()];
});

async function load() {
  loading.value = true;
  try {
    const res = await eventsApi.list(props.groupId);
    events.value = res.data.items;
  } catch {
    events.value = [];
  } finally {
    loading.value = false;
  }
}

async function submitCreate() {
  if (busy.value || !canSubmit.value) return;
  busy.value = true;
  formError.value = "";
  try {
    let startsAt: string;
    let endsAt: string | undefined;
    if (form.allDay) {
      startsAt = dateToUtcIso(form.startDate);
      endsAt = form.endDate && form.endDate >= form.startDate ? dateToUtcIso(form.endDate) : undefined;
    } else {
      startsAt = combineToIso(form.startDate, form.startTime);
      endsAt = addMinutesIso(startsAt, formDurationMinutes(form));
    }
    const res = await eventsApi.create({
      title: form.title.trim(),
      starts_at: startsAt,
      ends_at: endsAt,
      all_day: form.allDay,
      location: form.location.trim() || undefined,
      description: form.description.trim() || undefined,
      group_id: props.groupId,
      ...repeatPayload(repeat),
    });
    creating.value = false;
    Object.assign(form, blankEventForm());
    Object.assign(repeat, emptyRepeat());
    // A recurring event's expansion depends on the window, so reload rather than
    // splicing the single returned row in; one-off creates still appear at once.
    if (res.data.recurrence) await load();
    else events.value = [...events.value, res.data].sort((a, b) => a.starts_at.localeCompare(b.starts_at));
  } catch {
    formError.value = "Couldn’t create the event.";
  } finally {
    busy.value = false;
  }
}

onMounted(load);
watch(() => props.groupId, load);
</script>
