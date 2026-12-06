<template>
  <div class="page-container space-y-6">
    <form @submit.prevent="submit" class="flex gap-2">
      <input
        v-model="qInput"
        type="search"
        placeholder="Search posts, people, groups, events, chat…"
        class="flex-1 px-3 py-2 rounded-md bg-obsidian border border-pewter text-parchment text-sm placeholder-ash focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
      />
      <BaseButton type="submit" :disabled="!qInput.trim() || loading">Search</BaseButton>
    </form>

    <p v-if="searched && !loading && isEmpty" class="text-ash text-sm">No results for “{{ term }}”.</p>

    <!-- Focused single-kind "see all" -->
    <template v-if="focusType">
      <div class="flex items-center justify-between">
        <h1 class="font-display text-2xl text-parchment">
          {{ TYPE_LABEL[focusType] }} <span class="text-ash text-base">· {{ focusTotal }}</span>
        </h1>
        <router-link :to="`/search?q=${enc(term)}`" class="text-accent text-sm hover:underline">← All results</router-link>
      </div>
      <div v-if="focusType === 'posts'" class="space-y-4">
        <PostCard v-for="p in focusPosts" :key="p.id" :post="p" />
      </div>
      <div v-else class="space-y-2">
        <SearchResultRow v-for="row in focusRows" :key="row.id" v-bind="row" />
      </div>
      <div v-if="focusNextOffset !== null && !isEmpty" class="flex justify-center pt-1">
        <BaseButton variant="ghost" :disabled="loading" @click="moreFocus(focusType)">Load more</BaseButton>
      </div>
    </template>

    <!-- Overview: a few per kind, each with a "See all →" -->
    <template v-else-if="results">
      <section v-if="results.posts.length" class="space-y-3">
        <div class="flex items-center justify-between">
          <h2 class="font-display text-lg text-parchment">Posts</h2>
          <router-link v-if="results.has_more.posts" :to="seeAll('posts')" class="text-accent text-sm hover:underline">See all →</router-link>
        </div>
        <div class="space-y-4"><PostCard v-for="p in results.posts" :key="p.id" :post="p" /></div>
      </section>

      <section v-if="results.people.length" class="space-y-3">
        <div class="flex items-center justify-between">
          <h2 class="font-display text-lg text-parchment">People</h2>
          <router-link v-if="results.has_more.people" :to="seeAll('people')" class="text-accent text-sm hover:underline">See all →</router-link>
        </div>
        <div class="space-y-2"><SearchResultRow v-for="u in results.people" :key="u.id" v-bind="personRow(u)" /></div>
      </section>

      <section v-if="results.groups.length" class="space-y-3">
        <div class="flex items-center justify-between">
          <h2 class="font-display text-lg text-parchment">Groups</h2>
          <router-link v-if="results.has_more.groups" :to="seeAll('groups')" class="text-accent text-sm hover:underline">See all →</router-link>
        </div>
        <div class="space-y-2"><SearchResultRow v-for="g in results.groups" :key="g.id" v-bind="groupRow(g)" /></div>
      </section>

      <section v-if="results.events.length" class="space-y-3">
        <div class="flex items-center justify-between">
          <h2 class="font-display text-lg text-parchment">Events</h2>
          <router-link v-if="results.has_more.events" :to="seeAll('events')" class="text-accent text-sm hover:underline">See all →</router-link>
        </div>
        <div class="space-y-2"><SearchResultRow v-for="e in results.events" :key="e.id" v-bind="eventRow(e)" /></div>
      </section>

      <section v-if="results.messages.length" class="space-y-3">
        <div class="flex items-center justify-between">
          <h2 class="font-display text-lg text-parchment">Chat</h2>
          <router-link v-if="results.has_more.messages" :to="seeAll('messages')" class="text-accent text-sm hover:underline">See all →</router-link>
        </div>
        <div class="space-y-2"><SearchResultRow v-for="m in results.messages" :key="m.id" v-bind="messageRow(m)" /></div>
      </section>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { Users, CalendarDays, MessageSquare } from "lucide-vue-next";
import type { Component } from "vue";
import { messageResultLink, searchApi, type SearchMessage, type SearchResults, type SearchType } from "../api/search";
import type { Author, Post } from "../api/posts";
import type { Group } from "../api/groups";
import type { EventSummary } from "../api/events";
import { relativeTime } from "../utils/time";
import BaseButton from "../components/BaseButton.vue";
import PostCard from "../components/PostCard.vue";
import SearchResultRow from "../components/SearchResultRow.vue";

interface RowProps {
  id: string;
  to: string;
  title: string;
  subtitle?: string | null;
  avatarUrl?: string | null;
  icon?: Component | null;
  initial?: string;
}

const TYPE_LABEL: Record<SearchType, string> = {
  posts: "Posts",
  people: "People",
  groups: "Groups",
  events: "Events",
  messages: "Chat",
};
const OVERVIEW_LIMIT = 6;
const KNOWN_TYPES: SearchType[] = ["posts", "people", "groups", "events", "messages"];

const route = useRoute();
const router = useRouter();

const term = computed(() => (route.query.q ? String(route.query.q) : "").trim());
const focusType = computed<SearchType | null>(() => {
  const t = route.query.type ? String(route.query.type) : "";
  return KNOWN_TYPES.includes(t as SearchType) ? (t as SearchType) : null;
});

const qInput = ref("");
const results = ref<SearchResults | null>(null);
const focusItems = ref<unknown[]>([]);
const focusTotal = ref(0);
const focusNextOffset = ref<number | null>(0);
const loading = ref(false);
const searched = ref(false);

const focusPosts = computed<Post[]>(() => (focusType.value === "posts" ? (focusItems.value as Post[]) : []));
const focusRows = computed<RowProps[]>(() => {
  switch (focusType.value) {
    case "people":
      return (focusItems.value as Author[]).map(personRow);
    case "groups":
      return (focusItems.value as Group[]).map(groupRow);
    case "events":
      return (focusItems.value as EventSummary[]).map(eventRow);
    case "messages":
      return (focusItems.value as SearchMessage[]).map(messageRow);
    default:
      return [];
  }
});

const isEmpty = computed(() => {
  if (focusType.value) return focusItems.value.length === 0;
  const r = results.value;
  if (!r) return true;
  return r.posts.length + r.people.length + r.groups.length + r.events.length + r.messages.length === 0;
});

function enc(s: string): string {
  return encodeURIComponent(s);
}
function seeAll(type: SearchType): string {
  return `/search?q=${enc(term.value)}&type=${type}`;
}
function avatarUrl(path: string | null): string | null {
  return path ? (path.startsWith("/") ? path : `/media/${path}`) : null;
}
function initial(name: string): string {
  return (name || "?").trim().slice(0, 1).toUpperCase();
}
function eventWhen(e: EventSummary): string {
  const d = new Date(e.starts_at);
  return e.all_day ? d.toLocaleDateString() : d.toLocaleString();
}
function snippet(html: string | null): string {
  const tmp = document.createElement("div");
  tmp.innerHTML = html ?? "";
  return (tmp.textContent ?? "").trim();
}
function joinDot(parts: (string | null | undefined)[]): string {
  return parts.filter((p): p is string => !!p).join(" · ");
}

function personRow(u: Author): RowProps {
  return {
    id: u.id,
    to: `/u/${u.handle}`,
    title: u.display_name || `@${u.handle}`,
    subtitle: `@${u.handle}`,
    avatarUrl: avatarUrl(u.avatar_path),
    initial: initial(u.display_name),
  };
}
function groupRow(g: Group): RowProps {
  const privacy = g.visibility === "private" ? "Private · " : "";
  return {
    id: g.id,
    to: `/groups/${g.id}`,
    title: g.name,
    subtitle: `${privacy}${g.member_count ?? 0} member${g.member_count === 1 ? "" : "s"}`,
    icon: Users,
  };
}
function eventRow(e: EventSummary): RowProps {
  return { id: e.id, to: `/events/${e.id}`, title: e.title, subtitle: joinDot([eventWhen(e), e.location]), icon: CalendarDays };
}
function messageRow(m: SearchMessage): RowProps {
  return {
    id: m.id,
    to: messageResultLink(m),
    title: (m.room.name ?? m.author?.display_name ?? "Direct message") + (m.thread_post_id ? " · reply on a post" : ""),
    subtitle: joinDot([m.author?.display_name, relativeTime(m.created_at), snippet(m.body_html)]),
    icon: MessageSquare,
  };
}

function submit() {
  const v = qInput.value.trim();
  if (!v) return;
  void router.push(`/search?q=${enc(v)}`);
}

async function run() {
  results.value = null;
  focusItems.value = [];
  focusTotal.value = 0;
  focusNextOffset.value = 0;
  if (!term.value) {
    searched.value = true;
    return;
  }
  searched.value = true;
  const t = focusType.value;
  if (t) await moreFocus(t);
  else await runOverview();
}

async function runOverview() {
  loading.value = true;
  try {
    const res = await searchApi.all(term.value, OVERVIEW_LIMIT);
    results.value = res.data;
  } finally {
    loading.value = false;
  }
}

async function moreFocus(type: SearchType) {
  if (focusNextOffset.value === null || loading.value) return;
  loading.value = true;
  try {
    const res = await searchApi.page<unknown>(term.value, type, focusNextOffset.value);
    focusItems.value.push(...res.data.items);
    focusNextOffset.value = res.data.next_offset;
    focusTotal.value = res.data.total;
  } finally {
    loading.value = false;
  }
}

watch(
  () => route.query,
  () => {
    qInput.value = term.value;
    void run();
  },
  { immediate: true },
);
</script>
