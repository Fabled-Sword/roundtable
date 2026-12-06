<template>
  <BaseModal label="Search" align="top" size="xl" @close="emit('close')">
    <template #header>
      <div class="flex items-center gap-2 flex-1 min-w-0">
        <Search :size="18" class="shrink-0 text-ash" />
        <input
          ref="inputEl"
          v-model="q"
          type="search"
          placeholder="Search posts, people, groups, events, chat…"
          aria-label="Search"
          class="w-full bg-transparent text-parchment text-base placeholder-ash focus:outline-none"
          @input="onInput"
          @keydown.down.prevent="move(1)"
          @keydown.up.prevent="move(-1)"
          @keydown.enter.prevent="enter"
        />
      </div>
    </template>

    <div class="flex-1 overflow-y-auto">
      <p v-if="loading && !hasResults" class="px-4 py-6 text-ash text-sm">Searching…</p>
      <p v-else-if="!q.trim()" class="px-4 py-6 text-ash text-sm">
        Type to search. <span class="text-vellum">↑↓</span> to move,
        <span class="text-vellum">Enter</span> to open.
      </p>
      <p v-else-if="!loading && !hasResults" class="px-4 py-6 text-ash text-sm">
        Nothing matches “{{ q.trim() }}”.
      </p>

      <template v-if="results">
        <SearchSection v-if="results.posts.length" label="Promoted">
          <button
            v-for="p in results.posts"
            :key="p.id"
            type="button"
            :class="rowClass(`/posts/${p.id}`)"
            @click="go(`/posts/${p.id}`)"
          >
            <UserAvatar :name="p.author?.display_name" :avatar-path="p.author?.avatar_path" box="w-8 h-8" text="text-xs" />
            <span class="min-w-0 flex-1">
              <span class="flex items-baseline gap-2">
                <span class="text-parchment text-sm truncate">{{ p.author?.display_name ?? "unknown" }}</span>
                <span v-if="p.origin" class="text-ash text-xs truncate">#{{ p.origin.label }}</span>
                <span class="text-ash text-xs ml-auto shrink-0">{{ relativeTime(p.created_at) }}</span>
              </span>
              <span class="block text-vellum text-xs line-clamp-2">{{ snippet(p.body_html) }}</span>
            </span>
          </button>
        </SearchSection>

        <SearchSection v-if="results.people.length" label="People">
          <button
            v-for="u in results.people"
            :key="u.id"
            type="button"
            :class="rowClass(`/u/${u.handle}`)"
            @click="go(`/u/${u.handle}`)"
          >
            <UserAvatar :name="u.display_name" :avatar-path="u.avatar_path" box="w-8 h-8" text="text-xs" />
            <span class="min-w-0 flex-1">
              <span class="block text-parchment text-sm truncate">{{ u.display_name }}</span>
              <span class="block text-ash text-xs truncate">
                @{{ u.handle }}<template v-if="u.bio"> · {{ u.bio }}</template>
              </span>
            </span>
          </button>
        </SearchSection>

        <SearchSection v-if="results.groups.length" label="Spaces">
          <button
            v-for="g in results.groups"
            :key="g.id"
            type="button"
            :class="rowClass(`/groups/${g.id}`)"
            @click="go(`/groups/${g.id}`)"
          >
            <Users :size="16" class="shrink-0 text-ash" />
            <span class="min-w-0 flex-1">
              <span class="flex items-baseline gap-2">
                <span class="text-parchment text-sm truncate">{{ g.name }}</span>
                <span class="text-ash text-xs shrink-0">{{ g.visibility === "public" ? "public" : "private" }}</span>
              </span>
              <span class="block text-ash text-xs truncate">{{ g.description || "No description" }}</span>
            </span>
          </button>
        </SearchSection>

        <SearchSection v-if="results.events.length" label="Events">
          <button
            v-for="e in results.events"
            :key="e.id"
            type="button"
            :class="rowClass(`/events/${e.id}`)"
            @click="go(`/events/${e.id}`)"
          >
            <CalendarDays :size="16" class="shrink-0 text-ash" />
            <span class="min-w-0 flex-1">
              <span class="block text-parchment text-sm truncate">{{ e.title }}</span>
              <span class="block text-ash text-xs truncate">
                {{ eventWhen(e) }}<template v-if="e.location"> · {{ e.location }}</template>
              </span>
            </span>
          </button>
        </SearchSection>

        <SearchSection v-if="results.messages.length" label="Chat">
          <button
            v-for="m in results.messages"
            :key="m.id"
            type="button"
            :class="rowClass(messageResultLink(m))"
            @click="go(messageResultLink(m))"
          >
            <UserAvatar :name="m.author?.display_name" :avatar-path="m.author?.avatar_path" box="w-8 h-8" text="text-xs" />
            <span class="min-w-0 flex-1">
              <span class="flex items-baseline gap-2">
                <span class="text-parchment text-sm truncate">{{ m.author?.display_name ?? "unknown" }}</span>
                <span class="text-ash text-xs truncate">
                  {{ m.thread_post_id ? "on a post from" : "in" }} {{ m.room.name ? `#${m.room.name}` : "a direct message" }}
                </span>
                <span class="text-ash text-xs ml-auto shrink-0">{{ relativeTime(m.created_at) }}</span>
              </span>
              <span class="block text-vellum text-xs line-clamp-2">{{ snippet(m.body_html ?? "") }}</span>
            </span>
          </button>
        </SearchSection>
      </template>
    </div>

    <div v-if="q.trim()" class="shrink-0 border-t border-pewter px-4 py-2 flex items-center justify-between">
      <span class="text-ash text-[11px]">↑↓ move · Enter open · Esc close</span>
      <button type="button" class="text-accent text-xs hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded" @click="seeAll">
        See all results →
      </button>
    </div>
  </BaseModal>
</template>

<script setup lang="ts">
// Search as a centred palette rather than a dropdown in the corner.
//
// The rail's 280px column could show a name and a fragment, which is enough to
// recognise something you already knew was there and not enough to choose
// between five things you didn't. Here each row can
// carry who said it, where, when, and two lines of it — which is what makes a
// result a decision rather than a guess.
import { computed, nextTick, onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { CalendarDays, Search, Users } from "lucide-vue-next";
import { messageResultLink, searchApi, type SearchResults } from "../api/search";
import type { EventSummary } from "../api/events";
import { relativeTime } from "../utils/time";
import { stripHtml } from "../utils/html";
import BaseModal from "./BaseModal.vue";
import SearchSection from "./SearchSection.vue";
import UserAvatar from "./UserAvatar.vue";

// A palette shows the shape of what matched, not the whole shelf; deep results
// are one Enter away on the full page.
const TYPEAHEAD_LIMIT = 5;

const emit = defineEmits<{ close: [] }>();
const router = useRouter();

const q = ref("");
const results = ref<SearchResults | null>(null);
const loading = ref(false);
const inputEl = ref<HTMLInputElement | null>(null);
const cursor = ref(-1);

const hasResults = computed(() => {
  const r = results.value;
  return !!r && r.posts.length + r.people.length + r.groups.length + r.events.length + r.messages.length > 0;
});

// Every row in display order, so ↑/↓ can cross section boundaries — the reader
// sees one list, and the sections are headings on it rather than separate ones.
const flat = computed<string[]>(() => {
  const r = results.value;
  if (!r) return [];
  return [
    ...r.posts.map((p) => `/posts/${p.id}`),
    ...r.people.map((u) => `/u/${u.handle}`),
    ...r.groups.map((g) => `/groups/${g.id}`),
    ...r.events.map((e) => `/events/${e.id}`),
    ...r.messages.map(messageResultLink),
  ];
});

function rowClass(to: string) {
  const active = cursor.value >= 0 && flat.value[cursor.value] === to;
  return [
    "w-full flex items-start gap-3 text-left px-4 py-2 border-b border-pewter/40 focus:outline-none",
    active ? "bg-slate" : "hover:bg-slate/60",
  ];
}

function move(delta: number) {
  const n = flat.value.length;
  if (!n) return;
  cursor.value = (cursor.value + delta + n) % n;
}

function enter() {
  const to = cursor.value >= 0 ? flat.value[cursor.value] : undefined;
  if (to) go(to);
  else seeAll();
}

function snippet(html: string): string {
  // stripHtml, not a regex: it also substitutes covered content, so a spoiler
  // can't be read off a search result: the index may hold it, the screen may
  // not.
  return stripHtml(html).trim();
}

function eventWhen(e: EventSummary): string {
  const d = new Date(e.starts_at);
  return e.all_day ? d.toLocaleDateString() : d.toLocaleString();
}

let timer: ReturnType<typeof setTimeout> | undefined;
function onInput() {
  if (timer) clearTimeout(timer);
  const term = q.value.trim();
  cursor.value = -1;
  if (!term) {
    results.value = null;
    loading.value = false;
    return;
  }
  loading.value = true;
  timer = setTimeout(async () => {
    try {
      const res = await searchApi.all(term, TYPEAHEAD_LIMIT);
      results.value = res.data;
    } catch {
      results.value = null;
    } finally {
      loading.value = false;
    }
  }, 200);
}

function go(to: string) {
  emit("close");
  void router.push(to);
}

function seeAll() {
  const term = q.value.trim();
  if (!term) return;
  emit("close");
  void router.push(`/search?q=${encodeURIComponent(term)}`);
}

onMounted(() => nextTick(() => inputEl.value?.focus()));
</script>
