<template>
  <section class="space-y-4">
    <p class="text-ash text-xs">
      A ribbon at the top of every screen, for maintenance and service notices — the community
      hears from you, rather than from a post in the stream. It shows for anyone signed in during
      the window, including people who join after you write it, and each person can put it away.
    </p>

    <!-- ─────────────────────────── Compose ─────────────────────────── -->
    <form class="space-y-3 bg-iron border border-pewter rounded-md p-3" @submit.prevent="submit">
      <BaseInput v-model="draft.heading" placeholder="Heading — the one line everyone reads" aria-label="Heading" />
      <textarea
        v-model="draft.body"
        rows="3"
        placeholder="The rest, shown when somebody expands it (optional)"
        aria-label="Body"
        class="w-full bg-obsidian border border-pewter rounded px-2 py-1 text-sm text-vellum focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
      ></textarea>

      <div class="flex flex-wrap items-end gap-3">
        <label class="flex flex-col gap-1 text-xs text-vellum">
          <span>Importance</span>
          <select
            v-model="draft.importance"
            class="bg-obsidian border border-pewter rounded px-2 py-1 text-sm text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          >
            <option v-for="level in LEVELS" :key="level.value" :value="level.value">{{ level.label }}</option>
          </select>
        </label>
        <label class="flex flex-col gap-1 text-xs text-vellum">
          <span>Starts</span>
          <input
            v-model="draft.starts"
            type="datetime-local"
            class="bg-obsidian border border-pewter rounded px-2 py-1 text-sm text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          />
        </label>
        <label class="flex flex-col gap-1 text-xs text-vellum">
          <span>Ends</span>
          <input
            v-model="draft.ends"
            type="datetime-local"
            class="bg-obsidian border border-pewter rounded px-2 py-1 text-sm text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          />
        </label>
        <BaseButton type="submit" :disabled="!canSubmit || busy">
          {{ editingId ? "Save changes" : "Schedule" }}
        </BaseButton>
        <BaseButton v-if="editingId" variant="ghost" type="button" @click="reset">Cancel</BaseButton>
      </div>

      <!-- Said, not assumed. The operator types a local time and every member
           reads it in theirs, so naming the zone here is the difference between
           "8pm" meaning one instant and meaning twelve. -->
      <p class="text-ash text-[11px]">
        Times are in your timezone ({{ zone }}). Both ends are required — a notice with no end is
        one somebody forgets to take down.
      </p>
      <p v-if="editingId" class="text-ash text-[11px]">
        Saving brings this back for everyone who dismissed it. Correcting a wrong date should reach
        the people who already read it.
      </p>
      <p v-if="formError" class="text-error text-xs">{{ formError }}</p>
    </form>

    <!-- ─────────────────────────── Preview ─────────────────────────── -->
    <!-- The real component with a real record, not a mock of it: a preview that
         can drift from the thing it previews is worse than none. -->
    <div v-if="draft.heading.trim()" class="space-y-1">
      <p class="text-vellum text-[11px] font-medium uppercase tracking-wide">Preview</p>
      <AnnouncementBand :announcement="previewRecord" preview />
    </div>

    <!-- ─────────────────────────── The list ─────────────────────────── -->
    <p v-if="loading && !items.length" class="text-ash text-sm">Loading announcements…</p>
    <p v-else-if="!items.length" class="text-ash text-sm">
      Nothing scheduled. Anything you write here reaches everyone signed in during its window.
    </p>

    <!-- Grouped by what an operator actually asks: is mine showing, is it coming,
         is it done. "Why can nobody see my announcement" has a visible answer. -->
    <div v-for="group in groups" :key="group.label" class="space-y-2">
      <template v-if="group.rows.length">
        <p class="text-vellum text-[11px] font-medium uppercase tracking-wide">{{ group.label }}</p>
        <ul class="space-y-2">
          <li
            v-for="a in group.rows"
            :key="a.id"
            class="px-3 py-2.5 rounded-md border border-pewter bg-iron space-y-1"
            :class="group.key === 'past' ? 'opacity-60' : ''"
          >
            <div class="flex items-start gap-2">
              <span class="text-[10px] uppercase tracking-wide shrink-0 mt-0.5" :class="MARK[a.importance]">
                {{ a.importance }}
              </span>
              <span class="min-w-0 flex-1">
                <span class="block text-parchment text-sm">{{ a.heading }}</span>
                <span v-if="a.body" class="block text-vellum text-xs whitespace-pre-wrap">{{ a.body }}</span>
                <span class="block text-ash text-[11px] mt-0.5">{{ liveWindow(a) }}</span>
              </span>
              <button
                type="button"
                class="shrink-0 text-xs text-vellum hover:text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded px-1"
                @click="edit(a)"
              >
                Edit
              </button>
              <button
                type="button"
                class="shrink-0 text-xs text-vellum hover:text-error focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded px-1"
                @click="remove(a)"
              >
                Delete
              </button>
            </div>
          </li>
        </ul>
      </template>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { adminApi } from "../api/admin";
import type { Announcement, Importance } from "../api/announcements";
import { apiMessage } from "../api/client";
import AnnouncementBand from "./AnnouncementBand.vue";
import BaseButton from "./BaseButton.vue";
import BaseInput from "./BaseInput.vue";

const LEVELS: { value: Importance; label: string }[] = [
  { value: "info", label: "Info — something to know" },
  { value: "warning", label: "Warning — something is changing" },
  { value: "critical", label: "Critical — something is wrong now" },
];
const MARK: Record<Importance, string> = {
  info: "text-accent",
  warning: "text-secondary",
  critical: "text-error",
};

const items = ref<Announcement[]>([]);
const loading = ref(false);
const busy = ref(false);
const formError = ref("");
const editingId = ref<string | null>(null);

// `datetime-local` speaks local wall-clock with no zone, which is exactly right
// for typing and exactly wrong for storing. The two convert at this boundary and
// nowhere else.
const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;

function blank() {
  const now = new Date();
  const tomorrow = new Date(now.getTime() + 24 * 60 * 60 * 1000);
  return {
    heading: "",
    body: "",
    importance: "info" as Importance,
    starts: toLocalInput(now),
    ends: toLocalInput(tomorrow),
  };
}
const draft = ref(blank());

function toLocalInput(d: Date): string {
  // Offset the epoch by the local zone so `toISOString` yields local wall-clock,
  // which is the only format the input accepts.
  const local = new Date(d.getTime() - d.getTimezoneOffset() * 60000);
  return local.toISOString().slice(0, 16);
}
function toIso(local: string): string {
  return new Date(local).toISOString();
}
function fmt(iso: string): string {
  return new Date(iso).toLocaleString();
}
/** The window in the reader's own zone — named `liveWindow` rather than
 *  `window`, which would shadow the global one `confirm` lives on. */
function liveWindow(a: Announcement): string {
  return `${fmt(a.starts_at)} → ${fmt(a.ends_at)}`;
}
// The server's own words when it refuses; a generic apology otherwise.
const canSubmit = computed(() => draft.value.heading.trim() !== "" && !!draft.value.starts && !!draft.value.ends);

// The preview is a real Announcement so it can go through the real band.
const previewRecord = computed<Announcement>(() => ({
  id: "preview",
  heading: draft.value.heading,
  body: draft.value.body,
  importance: draft.value.importance,
  starts_at: draft.value.starts ? toIso(draft.value.starts) : new Date().toISOString(),
  ends_at: draft.value.ends ? toIso(draft.value.ends) : new Date().toISOString(),
  created_at: new Date().toISOString(),
  updated_at: new Date().toISOString(),
}));

const groups = computed(() => {
  const now = Date.now();
  const live: Announcement[] = [];
  const scheduled: Announcement[] = [];
  const past: Announcement[] = [];
  for (const a of items.value) {
    const from = Date.parse(a.starts_at);
    const to = Date.parse(a.ends_at);
    if (to <= now) past.push(a);
    else if (from > now) scheduled.push(a);
    else live.push(a);
  }
  return [
    { key: "live", label: "Showing now", rows: live },
    { key: "scheduled", label: "Scheduled", rows: scheduled },
    { key: "past", label: "Finished", rows: past },
  ];
});

async function load() {
  loading.value = true;
  try {
    items.value = (await adminApi.announcements()).data.items;
  } catch (e) {
    formError.value = apiMessage(e);
  } finally {
    loading.value = false;
  }
}

function reset() {
  editingId.value = null;
  draft.value = blank();
  formError.value = "";
}

function edit(a: Announcement) {
  editingId.value = a.id;
  formError.value = "";
  draft.value = {
    heading: a.heading,
    body: a.body,
    importance: a.importance,
    starts: toLocalInput(new Date(a.starts_at)),
    ends: toLocalInput(new Date(a.ends_at)),
  };
}

async function submit() {
  if (!canSubmit.value) return;
  if (Date.parse(draft.value.ends) <= Date.parse(draft.value.starts)) {
    formError.value = "The end has to come after the start.";
    return;
  }
  busy.value = true;
  formError.value = "";
  const payload = {
    heading: draft.value.heading.trim(),
    body: draft.value.body.trim(),
    importance: draft.value.importance,
    starts_at: toIso(draft.value.starts),
    ends_at: toIso(draft.value.ends),
  };
  try {
    if (editingId.value) {
      const res = await adminApi.updateAnnouncement(editingId.value, payload);
      const i = items.value.findIndex((x) => x.id === res.data.id);
      if (i !== -1) items.value[i] = res.data;
    } else {
      items.value.unshift((await adminApi.createAnnouncement(payload)).data);
    }
    reset();
  } catch (e) {
    formError.value = apiMessage(e);
  } finally {
    busy.value = false;
  }
}

async function remove(a: Announcement) {
  // Confirmed, because it is not recoverable and a live notice disappearing
  // mid-incident is the worst moment to find that out.
  if (!window.confirm(`Delete “${a.heading}”?`)) return;
  try {
    await adminApi.deleteAnnouncement(a.id);
    items.value = items.value.filter((x) => x.id !== a.id);
    if (editingId.value === a.id) reset();
  } catch (e) {
    formError.value = apiMessage(e);
  }
}

onMounted(load);
</script>
