<template>
  <div class="page-container space-y-4">
    <router-link :to="backLink" class="text-vellum text-xs hover:text-parchment">← Back</router-link>

    <p v-if="loading" class="text-ash text-sm">Loading…</p>
    <p v-else-if="forbidden" class="text-ash text-sm" role="alert">
      This event is in a private group — you need an invite to see it.
    </p>
    <p v-else-if="!event" class="text-ash text-sm" role="alert">Event not found.</p>

    <template v-else>
      <div class="bg-iron border border-pewter rounded-lg p-5 space-y-2">
        <div class="flex items-start justify-between gap-3">
          <div class="min-w-0">
            <h1 class="font-display text-2xl text-parchment break-words">{{ event.title }}</h1>
            <p class="text-vellum text-sm mt-1">{{ whenLabel }}</p>
            <p v-if="event.recurrence_summary" class="text-ash text-xs mt-0.5">↻ {{ event.recurrence_summary }}</p>
            <p v-if="event.location" class="text-ash text-sm mt-0.5">📍 {{ event.location }}</p>
          </div>
          <BaseButton v-if="event.can_manage" variant="ghost" @click="managing = !managing">Manage</BaseButton>
        </div>
        <p v-if="event.description" class="text-parchment text-sm whitespace-pre-line pt-1">{{ event.description }}</p>

        <!-- Viewing one occurrence of a recurring series. -->
        <div v-if="occ && event.recurrence" class="flex items-center gap-3 pt-1 text-xs">
          <span class="text-ash">This is one occurrence of a repeating event.</span>
          <button
            v-if="event.can_manage"
            type="button"
            class="text-ash hover:text-error focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
            @click="skipOccurrence"
          >Skip this date</button>
        </div>

        <!-- RSVP -->
        <div v-if="event.can_participate" class="flex items-center gap-2 pt-2">
          <button
            v-for="opt in RSVP_OPTIONS"
            :key="opt.value"
            type="button"
            class="px-3 py-1.5 rounded-full border text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            :class="event.my_response === opt.value
              ? 'bg-accent border-accent text-oncolor'
              : 'border-pewter text-vellum hover:border-accent'"
            @click="setRsvp(opt.value)"
          >
            {{ opt.label }}
          </button>
        </div>

        <!-- Attendees -->
        <div class="pt-2 space-y-1.5">
          <div v-for="opt in RSVP_OPTIONS" :key="opt.value" class="text-xs">
            <span class="text-ash uppercase tracking-wide">{{ opt.label }} ({{ event.rsvp_counts[opt.value] }})</span>
            <span v-if="event.attendees[opt.value].length" class="text-vellum">
              — {{ event.attendees[opt.value].map((u) => u.display_name).join(", ") }}
            </span>
          </div>
        </div>
      </div>

      <!-- Manage -->
      <form v-if="managing && event.can_manage" class="bg-iron border border-pewter rounded-lg p-4 space-y-2" @submit.prevent="saveEdit">
        <BaseInput v-model="editForm.title" label="Title" required />

        <EventFormFields :form="editForm" />
        <RepeatFields :spec="repeat" />
        <p class="text-ash text-[10px]">Editing the repeat rule applies to the whole series.</p>
        <div class="flex gap-2">
          <BaseButton type="submit" :disabled="busy">Save</BaseButton>
          <BaseButton type="button" variant="ghost" @click="confirmDelete">Delete event</BaseButton>
        </div>
      </form>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { eventsApi, type EventDetail, type RsvpResponse } from "../api/events";
import { ApiError } from "../api/client";
import {
  DEFAULT_DURATION_MIN,
  DURATION_PRESETS,
  addMinutesIso,
  combineToIso,
  dateToUtcIso,
  eventFullDayLabel,
  isoToDateInput,
  isoToTimeInput,
  timeLabel,
} from "../utils/eventTime";
import { blankEventForm, formDurationMinutes } from "../utils/eventForm";
import { emptyRepeat, parseRepeat, repeatPayload } from "../utils/recurrence";
import BaseButton from "../components/BaseButton.vue";
import BaseInput from "../components/BaseInput.vue";
import EventFormFields from "../components/EventFormFields.vue";
import RepeatFields from "../components/RepeatFields.vue";

const RSVP_OPTIONS: { value: RsvpResponse; label: string }[] = [
  { value: "going", label: "Going" },
  { value: "maybe", label: "Maybe" },
  { value: "declined", label: "Can't" },
];

const route = useRoute();
const router = useRouter();

const event = ref<EventDetail | null>(null);
const loading = ref(true);
const forbidden = ref(false);
const busy = ref(false);
const managing = ref(false);
const editForm = reactive(blankEventForm());
const repeat = reactive(emptyRepeat());

const eventId = () => String(route.params.id);
const backLink = computed(() => (event.value?.group_id ? `/groups/${event.value.group_id}` : "/calendar"));

// When linked from a specific occurrence of a recurring series, ?occ carries
// that date so we label and skip the right instance instead of the series start.
const occ = computed(() => (typeof route.query.occ === "string" ? route.query.occ : null));
const displayStart = computed(() => occ.value || event.value?.starts_at || "");
const displayEnd = computed(() => {
  const ev = event.value;
  if (!ev) return null;
  if (occ.value && ev.ends_at) {
    const dur = new Date(ev.ends_at).getTime() - new Date(ev.starts_at).getTime();
    return new Date(new Date(occ.value).getTime() + dur).toISOString();
  }
  return ev.ends_at;
});

const whenLabel = computed(() => {
  const ev = event.value;
  if (!ev) return "";
  const day = eventFullDayLabel(displayStart.value, ev.all_day);
  if (ev.all_day) {
    // Multi-day all-day spans show the inclusive end date.
    const endDay =
      displayEnd.value && isoToDateInput(displayEnd.value, true) !== isoToDateInput(displayStart.value, true)
        ? ` – ${eventFullDayLabel(displayEnd.value, true)}`
        : "";
    return `${day}${endDay} · All day`;
  }
  const end = displayEnd.value ? ` – ${timeLabel(displayEnd.value)}` : "";
  return `${day} · ${timeLabel(displayStart.value)}${end}`;
});

async function load() {
  loading.value = true;
  forbidden.value = false;
  event.value = null;
  try {
    const res = await eventsApi.get(eventId());
    event.value = res.data;
    editForm.title = res.data.title;
    editForm.allDay = res.data.all_day;
    editForm.startDate = isoToDateInput(res.data.starts_at, res.data.all_day);
    if (res.data.all_day) {
      editForm.startTime = "";
      editForm.endDate = res.data.ends_at ? isoToDateInput(res.data.ends_at, true) : "";
    } else {
      editForm.startTime = isoToTimeInput(res.data.starts_at);
      // Recover the duration from the stored span (default when no end set).
      const min = res.data.ends_at
        ? Math.round((new Date(res.data.ends_at).getTime() - new Date(res.data.starts_at).getTime()) / 60000)
        : DEFAULT_DURATION_MIN;
      const preset = DURATION_PRESETS.find((d) => d.minutes === min);
      editForm.durationSel = preset ? String(min) : "custom";
      editForm.customH = Math.floor(min / 60);
      editForm.customM = min % 60;
    }
    editForm.location = res.data.location ?? "";
    editForm.description = res.data.description ?? "";
    Object.assign(repeat, parseRepeat(res.data.recurrence));
  } catch (e) {
    if (e instanceof ApiError && e.status === 403) forbidden.value = true;
  } finally {
    loading.value = false;
  }
}

async function setRsvp(r: RsvpResponse) {
  if (!event.value?.can_participate) return;
  try {
    if (event.value.my_response === r) await eventsApi.clearRsvp(eventId());
    else await eventsApi.rsvp(eventId(), r);
    await load();
  } catch {
    // leave as-is
  }
}

async function saveEdit() {
  if (busy.value) return;
  busy.value = true;
  try {
    let startsAt: string;
    let endsAt: string | undefined;
    if (editForm.allDay) {
      startsAt = dateToUtcIso(editForm.startDate);
      endsAt =
        editForm.endDate && editForm.endDate >= editForm.startDate
          ? dateToUtcIso(editForm.endDate)
          : undefined;
    } else {
      startsAt = combineToIso(editForm.startDate, editForm.startTime);
      endsAt = addMinutesIso(startsAt, formDurationMinutes(editForm));
    }
    await eventsApi.update(eventId(), {
      title: editForm.title.trim(),
      starts_at: startsAt,
      ends_at: endsAt,
      all_day: editForm.allDay,
      location: editForm.location.trim() || undefined,
      description: editForm.description.trim() || undefined,
      ...repeatPayload(repeat),
    });
    managing.value = false;
    await load();
  } finally {
    busy.value = false;
  }
}

async function skipOccurrence() {
  if (!occ.value || !event.value?.can_manage) return;
  if (!window.confirm("Skip this one occurrence? The rest of the series is unaffected.")) return;
  busy.value = true;
  try {
    await eventsApi.skip(eventId(), occ.value);
    router.push(backLink.value);
  } finally {
    busy.value = false;
  }
}

async function confirmDelete() {
  if (!window.confirm("Delete this event?")) return;
  const target = backLink.value;
  busy.value = true;
  try {
    await eventsApi.remove(eventId());
    router.push(target);
  } finally {
    busy.value = false;
  }
}

onMounted(load);
watch(() => route.params.id, load);
</script>
