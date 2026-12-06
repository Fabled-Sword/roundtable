<template>
  <section class="space-y-3">
    <!-- The writer's own health, and it goes ABOVE the filters on purpose. If
         records are being dropped, every count and every empty result below is
         suspect, and an operator who reads the list first has already been
         misled. -->
    <p v-if="dropped > 0" class="rounded-md border border-warning/50 bg-warning/10 px-3 py-2 text-sm text-parchment">
      <strong class="font-semibold">{{ dropped.toLocaleString() }}</strong>
      {{ dropped === 1 ? "record was" : "records were" }} dropped since the last restart — the write queue filled
      faster than it could be emptied. What is below is incomplete.
    </p>

    <!-- A filter the server could not read. It deliberately shows the log
         rather than an error, so without this line an unreadable date looks
         exactly like one that worked. -->
    <p v-if="ignored.length" class="rounded-md border border-warning/50 bg-warning/10 px-3 py-2 text-sm text-parchment">
      Ignored {{ ignored.length === 1 ? "a filter" : "some filters" }} that could not be read:
      <strong class="font-semibold">{{ ignored.join(", ") }}</strong
      >. Everything else was applied, so these results are wider than they look.
    </p>

    <!-- ── Filters ── -->
    <div class="space-y-2 rounded-md border border-pewter bg-iron p-3">
      <div class="flex flex-wrap items-center gap-1.5">
        <button
          v-for="lv in LEVELS"
          :key="lv"
          type="button"
          class="shrink-0 rounded-full border px-2.5 py-1 text-xs focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          :class="
            filters.level === lv
              ? 'border-accent bg-accent/20 text-parchment'
              : 'border-pewter text-vellum hover:text-parchment'
          "
          :aria-pressed="filters.level === lv"
          @click="filters.level = filters.level === lv ? '' : lv"
        >
          <span :class="LEVEL_TEXT[lv]">{{ LEVEL_LABEL[lv] }}</span>
          <!-- Counted over the search minus its level choice, so this says how
               many errors are in what you are looking at rather than how many
               are in the level already picked. -->
          <span v-if="counts" class="ml-1.5 tabular-nums text-ash">{{ counts?.[lv] }}</span>
        </button>
        <span class="ml-1 text-xs text-ash">and above</span>
      </div>

      <!-- `label`, not `aria-label`. BaseInput's root is a div, so a bare
           attribute lands on the wrapper and never reaches the input — its own
           comment says so. The labels earn their room here anyway: a row of
           identical boxes is not a filter bar somebody can read at a glance. -->
      <div class="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
        <BaseInput v-model="filters.q" type="search" label="Contains" placeholder="Text or exception…" />
        <BaseInput v-model="filters.path" type="search" label="Path" placeholder="/api/…" />
        <BaseInput v-model="filters.logger" type="search" label="Logger" placeholder="roundtable.…" />
        <BaseInput v-model="filters.status" type="search" label="Status" placeholder="e.g. 500" />
        <BaseInput v-model="filters.since" type="datetime-local" label="From" />
        <BaseInput v-model="filters.until" type="datetime-local" label="To" />
        <BaseInput v-model="filters.user" type="search" label="Member id" placeholder="uuid" />
        <div class="flex items-end gap-2">
          <BaseButton variant="ghost" class="text-sm" :disabled="!isFiltered" @click="clearFilters">Clear</BaseButton>
          <BaseButton variant="ghost" class="text-sm" :disabled="loading" @click="reload">Refresh</BaseButton>
        </div>
      </div>
    </div>

    <p v-if="error" class="text-sm text-error" role="alert">{{ error }}</p>

    <!-- ── The log ── -->
    <p v-if="loading && rows.length === 0" class="text-sm text-ash">Loading…</p>
    <p v-else-if="!loading && rows.length === 0" class="text-sm text-ash">
      {{ isFiltered ? "Nothing matches those filters." : "Nothing has been logged yet." }}
    </p>

    <!-- Its own scroller: a log line is wide and must not make the whole page
         scroll sideways. -->
    <div v-else class="overflow-x-auto rounded-md border border-pewter">
      <table class="w-full min-w-[46rem] border-collapse text-left text-sm">
        <thead>
          <tr class="border-b border-pewter bg-iron text-xs uppercase tracking-wide text-ash">
            <th scope="col" class="px-2 py-1.5 font-medium">Time</th>
            <th scope="col" class="px-2 py-1.5 font-medium">Level</th>
            <th scope="col" class="px-2 py-1.5 font-medium">Source</th>
            <th scope="col" class="px-2 py-1.5 font-medium">Message</th>
          </tr>
        </thead>
        <tbody>
          <template v-for="row in rows" :key="row.id">
            <tr
              class="cursor-pointer border-b border-pewter/50 align-top hover:bg-iron"
              :aria-expanded="expanded === row.id"
              @click="toggle(row.id)"
            >
              <td class="whitespace-nowrap px-2 py-1.5 font-mono text-xs tabular-nums text-vellum">
                {{ clockTime(row.at) }}
              </td>
              <td class="whitespace-nowrap px-2 py-1.5 text-xs" :class="LEVEL_TEXT[row.level]">
                {{ LEVEL_LABEL[row.level] }}
              </td>
              <td class="px-2 py-1.5 font-mono text-xs text-vellum">
                <span v-if="row.method" class="whitespace-nowrap">
                  {{ row.method }} {{ row.path }}
                  <span v-if="row.status" :class="(row.status ?? 0) >= 500 ? 'text-error' : 'text-ash'">{{ row.status }}</span>
                  <span v-if="row.duration_ms !== null" class="text-ash">{{ row.duration_ms }}ms</span>
                </span>
                <span v-else>{{ row.logger }}</span>
              </td>
              <td class="px-2 py-1.5">
                <span class="line-clamp-2 break-words">{{ row.message }}</span>
                <!-- A traceback is the reason most people open a log, so say it
                     is there rather than making every row worth a click to find
                     out. -->
                <span v-if="row.exc_text" class="ml-1 whitespace-nowrap text-xs text-error">traceback</span>
              </td>
            </tr>
            <tr v-if="expanded === row.id" class="border-b border-pewter/50 bg-obsidian">
              <td colspan="4" class="px-3 py-2">
                <dl class="mb-2 grid gap-x-4 gap-y-1 text-xs sm:grid-cols-2 lg:grid-cols-4">
                  <div v-for="d in details(row)" :key="d.label" class="min-w-0">
                    <dt class="text-ash">{{ d.label }}</dt>
                    <dd class="break-all font-mono text-vellum">{{ d.value }}</dd>
                  </div>
                </dl>
                <p class="whitespace-pre-wrap break-words font-mono text-xs text-parchment">{{ row.message }}</p>
                <pre
                  v-if="row.exc_text"
                  class="mt-2 max-h-96 overflow-auto rounded border border-pewter bg-iron p-2 font-mono text-xs text-parchment"
                  >{{ row.exc_text }}</pre
                >
              </td>
            </tr>
          </template>
        </tbody>
      </table>
    </div>

    <div v-if="nextCursor" class="flex justify-center">
      <BaseButton variant="ghost" class="text-sm" :disabled="loading" @click="loadMore">
        {{ loading ? "Loading…" : "Load older" }}
      </BaseButton>
    </div>

    <!-- ── What is kept, and what is recorded ──
         Here rather than in Settings: these are the knobs somebody reaches for
         while looking at the log — "turn everything on, reproduce it, turn it
         back off" — and a tab away is far enough to be a different task. -->
    <details class="rounded-md border border-pewter bg-iron">
      <summary class="cursor-pointer px-3 py-2 text-sm text-parchment">Capture and retention</summary>
      <div class="space-y-3 border-t border-pewter px-3 py-3">
        <label class="flex items-start gap-2 text-sm text-parchment">
          <input
            type="checkbox"
            class="mt-0.5"
            :checked="settings?.log_capture_all_requests === true"
            :disabled="!settings || savingSettings"
            @change="save({ log_capture_all_requests: ($event.target as HTMLInputElement).checked })"
          />
          <span>
            Record every request
            <span class="block text-xs text-ash">
              Off, only failed and slow requests are kept. On, everything is — useful while reproducing something,
              expensive to leave on.
            </span>
          </span>
        </label>

        <!-- Plain inputs rather than BaseInput: min/max/step are the whole point
             of a number field, and passed to BaseInput they would settle on its
             wrapping div and constrain nothing. Same markup the other numeric
             settings in the console use. -->
        <div class="grid gap-3 sm:grid-cols-2">
          <label class="block text-sm text-parchment">
            Keep for
            <input
              type="number"
              min="0"
              max="365"
              class="ml-2 w-24 rounded border border-pewter bg-obsidian px-2 py-1 text-sm text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-50"
              :value="settings?.log_retention_days ?? ''"
              :disabled="!settings || savingSettings"
              @change="setNumber('log_retention_days', ($event.target as HTMLInputElement).value)"
            />
            days
            <span class="mt-1 block text-xs text-ash">0 keeps them until the row limit alone decides.</span>
          </label>
          <label class="block text-sm text-parchment">
            Most rows kept
            <input
              type="number"
              min="1000"
              max="5000000"
              step="1000"
              class="ml-2 w-32 rounded border border-pewter bg-obsidian px-2 py-1 text-sm text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-50"
              :value="settings?.log_max_rows ?? ''"
              :disabled="!settings || savingSettings"
              @change="setNumber('log_max_rows', ($event.target as HTMLInputElement).value)"
            />
            <span class="mt-1 block text-xs text-ash">
              The second bound. Days alone cannot hold back a bad hour.
            </span>
          </label>
        </div>

        <p class="text-xs text-ash">
          {{ queued.toLocaleString() }} waiting to be written{{ dropped ? `, ${dropped.toLocaleString()} dropped` : "" }}.
        </p>
      </div>
    </details>
  </section>
</template>

<script setup lang="ts">
/**
 * The internal log, filtered.
 *
 * A self-hosted operator's logs otherwise live in `docker logs`, so "why did
 * this member get a 403 last night" costs a shell and a scroll, assuming the
 * container has not been restarted since. The brief was
 * that troubleshooting should "not hurt to use", which is why this is a tab
 * rather than a card: it needs a filter bar, a dense table and room for a
 * traceback, and as a card it would be cramped enough not to want to open.
 *
 * Two things here are not decoration. The dropped-record banner and the
 * `ignored` banner both sit ABOVE the results, because each one means the list
 * below is not what it appears to be — records missing, or a filter that was
 * quietly not applied. This project keeps finding the same bug shape, where a
 * failure produces no signal and reads as success.
 */
import { computed, onMounted, onBeforeUnmount, reactive, ref, watch } from "vue";
import { adminApi, type AdminSettings, type LogPage, type LogRecord, type SettingsPatch } from "../api/admin";
import { apiDetail } from "../api/client";
import BaseButton from "./BaseButton.vue";
import BaseInput from "./BaseInput.vue";

const LEVELS = ["debug", "info", "warning", "error", "critical"] as const;
const LEVEL_LABEL: Record<LogRecord["level"], string> = {
  debug: "Debug",
  info: "Info",
  warning: "Warning",
  error: "Error",
  critical: "Critical",
};
// Severity reads as colour before it reads as a word, which is the whole point
// of scanning a log. Debug and info stay quiet so the two that matter carry.
const LEVEL_TEXT: Record<LogRecord["level"], string> = {
  debug: "text-ash",
  info: "text-vellum",
  warning: "text-warning",
  error: "text-error",
  critical: "text-error font-semibold",
};

const filters = reactive({
  level: "",
  q: "",
  path: "",
  logger: "",
  status: "",
  user: "",
  since: "",
  until: "",
});

const rows = ref<LogRecord[]>([]);
const counts = ref<LogPage["counts"]>(null);
const ignored = ref<string[]>([]);
const dropped = ref(0);
const queued = ref(0);
const nextCursor = ref<string | null>(null);
const loading = ref(false);
const error = ref("");
const expanded = ref<string | null>(null);

const settings = ref<AdminSettings | null>(null);
const savingSettings = ref(false);

const isFiltered = computed(() => Object.values(filters).some((v) => v !== ""));

function toggle(id: string) {
  expanded.value = expanded.value === id ? null : id;
}

function clearFilters() {
  for (const key of Object.keys(filters) as (keyof typeof filters)[]) filters[key] = "";
}

/** Wall-clock to the second, in the reader's own zone.
 *
 *  Not a relative time. "5 minutes ago" is right for a conversation and wrong
 *  here — correlating a log line against a member's report, a proxy log or a
 *  restart needs the actual moment, and to the second because a burst of them
 *  shares a minute.
 */
function clockTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  });
}

function details(row: LogRecord): { label: string; value: string }[] {
  const out = [
    { label: "When", value: new Date(row.at).toISOString() },
    { label: "Logger", value: row.logger },
  ];
  if (row.method) out.push({ label: "Request", value: `${row.method} ${row.path}` });
  if (row.status !== null) out.push({ label: "Status", value: String(row.status) });
  if (row.duration_ms !== null) out.push({ label: "Took", value: `${row.duration_ms} ms` });
  if (row.user_id) out.push({ label: "Member", value: row.user_id });
  if (row.ip) out.push({ label: "Address", value: row.ip });
  return out;
}

/** A `datetime-local` value is wall-clock with no zone. Stamping the browser's
 *  offset on it is what makes "since 9am" mean 9am where the operator is
 *  standing; sent bare, the server reads it as UTC and the window silently
 *  slides by the offset. */
function toAware(local: string): string {
  const d = new Date(local);
  return Number.isNaN(d.getTime()) ? local : d.toISOString();
}

async function fetchPage(cursor?: string) {
  loading.value = true;
  error.value = "";
  try {
    // `.data` — every api.* call answers { data, status }, not the body.
    const { data: page } = await adminApi.logs({
      level: filters.level || undefined,
      q: filters.q || undefined,
      path: filters.path || undefined,
      logger: filters.logger || undefined,
      status: filters.status || undefined,
      user: filters.user || undefined,
      since: filters.since ? toAware(filters.since) : undefined,
      until: filters.until ? toAware(filters.until) : undefined,
      cursor,
    });
    rows.value = cursor ? [...rows.value, ...page.items] : page.items;
    // Counts ride the first page only, so a "load older" must not blank them.
    if (page.counts) counts.value = page.counts;
    nextCursor.value = page.next_cursor;
    ignored.value = page.ignored;
    dropped.value = page.dropped;
    queued.value = page.queued;
  } catch (e) {
    error.value = apiDetail(e) ?? "Could not read the log.";
  } finally {
    loading.value = false;
  }
}

function reload() {
  expanded.value = null;
  return fetchPage();
}

function loadMore() {
  if (nextCursor.value) return fetchPage(nextCursor.value);
}

// Typing a path should not fire a query per keystroke, and the level buttons
// should feel immediate. One timer covers both — the wait is short enough not
// to be felt on a click and long enough to coalesce a word.
let debounce: ReturnType<typeof setTimeout> | undefined;
watch(
  () => ({ ...filters }),
  () => {
    clearTimeout(debounce);
    debounce = setTimeout(reload, 300);
  },
);
onBeforeUnmount(() => clearTimeout(debounce));

/** A half-typed number is not a value to send. `Number("")` is 0, which would
 *  quietly set the retention to "keep nothing" the moment somebody cleared the
 *  box to retype it — the same guard the console's other numeric settings use. */
function setNumber(key: "log_retention_days" | "log_max_rows", raw: string) {
  const n = Number.parseInt(raw, 10);
  if (!Number.isFinite(n)) return;
  // Spelled out rather than a computed key, which widens to an index signature
  // and stops SettingsPatch from checking anything.
  save(key === "log_retention_days" ? { log_retention_days: n } : { log_max_rows: n });
}

async function save(patch: SettingsPatch) {
  savingSettings.value = true;
  error.value = "";
  try {
    settings.value = (await adminApi.updateSettings(patch)).data;
  } catch (e) {
    error.value = apiDetail(e) ?? "Could not save that setting.";
  } finally {
    savingSettings.value = false;
  }
}

onMounted(async () => {
  await fetchPage();
  try {
    settings.value = (await adminApi.settings()).data;
  } catch {
    // The retention controls simply stay disabled. Failing to read them is not
    // a reason to withhold the log, which is what somebody came here for.
  }
});
</script>
