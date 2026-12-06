<template>
  <!-- Both rails (chat left, members right) are now mounted app-wide in AppShell
       and persist across views; this view just owns the centered feed column. -->
  <div class="page-container page-container--wide space-y-4">
    <!-- Where you are, in the chrome band, so the band names the page rather
         than holding only search and the bell. Wide screens only: below xl the
         band is the compact bar, already holding the drawer handle and the
         community's name, and the filter strip below says the rest. -->
    <ShellHeader v-if="isWide">
      <Sparkles :size="18" class="shrink-0 text-accent" />
      <h1 class="text-parchment font-display text-lg leading-none">Promoted</h1>
      <template v-if="activeTag || activeRoom">
        <span class="text-ash" aria-hidden="true">/</span>
        <span v-if="activeTag" class="text-secondary-fg font-medium truncate">#{{ activeTag }}</span>
        <span v-else class="text-accent-fg font-medium truncate">#{{ activeRoomLabel || "this channel" }}</span>
        <router-link
          to="/"
          class="shrink-0 ml-1 text-ash text-xs hover:text-vellum focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
        >Clear</router-link>
      </template>
    </ShellHeader>
    <RulesBanner />
    <!-- No composer. Nothing is written here — the stream shows conversations
         someone promoted out of a channel, so the way to put something in it is
         to say it somewhere and promote it. -->
    <!-- Active label filter. The stream is skimmed by two axes: PURPOSE (?tag=)
         and ORIGIN (?room=, which channel a thread landed from). -->
    <div
      v-if="(activeTag || activeRoom) && !isWide"
      class="flex items-center justify-between gap-3 bg-iron/60 border-hairline rounded-lg px-3 py-2"
    >
      <span class="text-parchment text-sm min-w-0">
        <template v-if="activeTag">
          Showing threads tagged <span class="text-secondary font-medium">#{{ activeTag }}</span>
        </template>
        <template v-else>
          Showing threads from
          <span class="text-accent font-medium">#{{ activeRoomLabel || "this channel" }}</span>
        </template>
      </span>
      <router-link
        to="/"
        class="shrink-0 text-ash text-xs hover:text-vellum focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
      >Clear</router-link>
    </div>
    <!-- Live signal: new posts arrived while you were reading. -->
    <div v-if="newCount > 0" class="flex justify-center">
      <button
        type="button"
        class="bg-accent text-oncolor text-xs font-medium rounded-full px-4 py-1.5 shadow-lg hover:opacity-90 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent flex items-center gap-1"
        @click="loadNewest"
      >
        <ArrowUp :size="14" />
        {{ newCount }} new {{ newCount === 1 ? "post" : "posts" }}
      </button>
    </div>
    <!-- Conversations you missed, above the stream. Unlike a top-N sidecar,
         these are NOT duplicated below — nothing has promoted them yet. -->
    <MissedBlock v-if="!anyFilter" @promoted="onPosted" />
    <p v-if="error" class="text-error text-sm" role="alert">Couldn’t load the feed. Try again.</p>
    <p v-if="loading && posts.length === 0" class="text-ash text-sm">Loading…</p>
    <div v-else-if="!loading && posts.length === 0 && !error" class="text-center py-14">
      <div class="mx-auto w-12 h-12 rounded-full bg-iron border-hairline flex items-center justify-center text-secondary mb-3">
        <MessageSquarePlus :size="22" />
      </div>
      <p class="text-parchment text-sm font-medium">
        <template v-if="activeTag">Nothing tagged #{{ activeTag }} yet</template>
        <template v-else-if="activeRoom">Nothing promoted from this channel yet</template>
        <template v-else>It's quiet in here</template>
      </p>
      <p class="text-ash text-xs mt-1">
        <template v-if="activeTag">Be the first to tag a thread with it.</template>
        <template v-else-if="activeRoom">
          Promote a conversation from that channel and it will show up here.
        </template>
        <!-- Points at the channels, because that's where things start. An
             empty state that says "share something" would describe a composer
             this page does not have. -->
        <template v-else>
          Say something in a channel, then promote it here for everyone to see.
        </template>
      </p>
    </div>
    <!-- The cards sit straight on the page. A lane around them made three
         frames deep (lane, card, transcript), which read as boxes rather than
         as a stream. -->
    <div v-if="posts.length" class="space-y-3">
      <!-- A promotion renders as its own card: its reactions and replies
           belong to the source room.
           Everything else varies its weight by what it carries — density is the
           tuning, inclusion is not touched. -->
      <template v-for="post in posts" :key="post.id">
        <PromotedCard v-if="post.promotion" :post="post" />
        <!-- Moderators only here. A group owner can highlight their own
             group's posts, but the main feed doesn't know the viewer's standing
             in every group on the page, so that affordance lives on the group's
             own page where it IS known. -->
        <PostCard
          v-else
          :post="post"
          show-group
          :compact="postDensity(post) === 'compact'"
          :can-highlight="session.can('moderate_content')"
          @removed="onRemoved"
        />
      </template>
      <div v-if="nextCursor" class="flex justify-center pt-1">
        <BaseButton variant="ghost" :disabled="loading" @click="loadMore">
          {{ loading ? "Loading…" : "Load more" }}
        </BaseButton>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { ArrowUp, MessageSquarePlus, Sparkles } from "lucide-vue-next";
import { postsApi, type Post } from "../api/posts";
import BaseButton from "../components/BaseButton.vue";
import PromotedCard from "../components/PromotedCard.vue";
import MissedBlock from "../components/MissedBlock.vue";
import PostCard from "../components/PostCard.vue";
import RulesBanner from "../components/RulesBanner.vue";
import ShellHeader from "../components/ShellHeader.vue";
import { useIsWide } from "../composables/useMediaQuery";
import { useRealtime, type RealtimeEvent } from "../composables/useRealtime";
import { useSessionStore } from "../stores/session";
import { postDensity } from "../utils/density";

const session = useSessionStore();
const isWide = useIsWide();
const realtime = useRealtime();
const route = useRoute();
// The stream's two label axes. PURPOSE (?tag=) and ORIGIN (?room=) are
// mutually exclusive in the UI — one active filter at a time keeps the header
// honest about what is being shown.
const activeTag = computed(() => (route.query.tag ? String(route.query.tag).toLowerCase() : ""));
const activeRoom = computed(() => (route.query.room ? String(route.query.room) : ""));
const anyFilter = computed(() => !!activeTag.value || !!activeRoom.value);

const posts = ref<Post[]>([]);
const nextCursor = ref<string | null>(null);
const loading = ref(false);
const error = ref(false);
const newCount = ref(0);

// Label for the active origin, read off the loaded cards (every one carries
// it), so filtering by channel costs no extra round trip.
const activeRoomLabel = computed(
  () => posts.value.find((p) => p.origin?.room_id === activeRoom.value)?.origin?.label ?? "",
);

function onPosted(post: Post) {
  // Every post is a promotion now, so every post carries an origin. This used
  // to bail out of any room view outright, because an authored post could never
  // match one — today a promotion from the channel being filtered on is exactly
  // what belongs at the top.
  if (activeRoom.value && post.origin?.room_id !== activeRoom.value) return;
  if (!activeTag.value || post.tags.includes(activeTag.value)) posts.value.unshift(post);
}

// Someone else posted while we were reading — count it for the "new posts" pill.
// Suppressed in a tag view (a new post may not match the active filter).
const unsubscribe = realtime.subscribe((ev: RealtimeEvent) => {
  // Suppressed under any filter — a new thread may not match what's shown.
  if (ev.type === "feed_post" && ev.author_id !== session.user?.id && !anyFilter.value)
    newCount.value += 1;
});
onBeforeUnmount(unsubscribe);

async function loadNewest() {
  newCount.value = 0;
  try {
    const res = await postsApi.feed(
      undefined,
      undefined,
      activeTag.value || undefined,
      activeRoom.value || undefined,
    );
    const have = new Set(posts.value.map((p) => p.id));
    posts.value = [...res.data.items.filter((p) => !have.has(p.id)), ...posts.value];
  } catch {
    // leave the existing feed in place on failure
  }
}

function onRemoved(id: string) {
  posts.value = posts.value.filter((p) => p.id !== id);
}

async function load(reset: boolean) {
  if (loading.value) return;
  loading.value = true;
  error.value = false;
  try {
    const cursor = reset ? undefined : (nextCursor.value ?? undefined);
    const res = await postsApi.feed(
      cursor,
      undefined,
      activeTag.value || undefined,
      activeRoom.value || undefined,
    );
    posts.value = reset ? res.data.items : [...posts.value, ...res.data.items];
    nextCursor.value = res.data.next_cursor;
  } catch {
    error.value = true;
  } finally {
    loading.value = false;
  }
}
const loadMore = () => load(false);

// Re-fetch from scratch whenever either label filter changes (incl. clearing).
watch([activeTag, activeRoom], () => {
  newCount.value = 0;
  load(true);
});
onMounted(() => load(true));
</script>
