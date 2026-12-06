<template>
  <!-- Density is set by the stream (utils/density.ts), not chosen here: a short
       text thread gets a tight row, anything carrying its own payload keeps
       full chrome. Same DOM either way — only weight changes, so nothing is
       hidden and every action stays reachable. -->
  <article
    class="bg-iron border rounded-lg"
    :class="[
      post.is_announcement ? 'border-accent/60' : 'border-pewter',
      compact ? 'p-2.5' : 'p-4',
    ]"
  >
    <!-- Announcement: an owner broadcast to the whole community. Always flagged,
         even on the group's own page. -->
    <router-link
      v-if="post.is_announcement && post.group"
      :to="`/groups/${post.group.id}`"
      class="flex items-center gap-1.5 mb-3 text-accent text-xs font-medium hover:underline"
    >
      <Megaphone :size="14" />
      {{ post.group.name }} · Announcement
    </router-link>
    <!-- Plain attribution for a member's group post surfaced in the main feed
         (suppressed on the group's own page via show-group=false). -->
    <router-link
      v-else-if="showGroup && post.group"
      :to="`/groups/${post.group.id}`"
      class="flex items-center gap-1.5 mb-3 text-ash text-xs hover:text-vellum"
    >
      <Users :size="14" />
      From {{ post.group.name }}
    </router-link>

    <header class="flex items-center gap-3" :class="compact ? 'mb-1.5' : 'mb-3'">
      <UserAvatar
        :box="compact ? 'w-7 h-7 shrink-0' : 'w-9 h-9 shrink-0'"
        :name="post.author?.display_name"
        :avatar-path="post.author?.avatar_path"
        :online="presence.isOnline(post.author?.id)"
        dot-size="sm"
      />
      <!-- Compact folds name and meta onto one baseline instead of stacking. -->
      <div class="min-w-0" :class="compact ? 'flex items-baseline gap-1.5 flex-wrap' : ''">
        <router-link
          v-if="post.author"
          :to="`/u/${post.author.handle}`"
          class="text-parchment text-sm font-medium hover:underline"
        >
          {{ post.author.display_name }}
        </router-link>
        <RoleBadge v-if="post.author" :user-id="post.author.id" class="ml-1" />
        <span v-else class="text-ash text-sm">unknown</span>
        <div class="text-ash text-xs">
          <!-- The handle is the first thing to go when space is tight; the
               display name and the link to the profile both survive. -->
          <span v-if="post.author && !compact">@{{ post.author.handle }} · </span>
          <time :datetime="post.created_at">{{ relativeTime(post.created_at) }}</time>
          <button
            v-if="post.edited"
            type="button"
            class="hover:text-vellum hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
            @click="historyOpen = true"
          > · edited</button>
        </div>
      </div>
      <!-- Someone is replying to this right now. The one piece of chrome a
           compact row gains rather than loses: it's why you'd look. -->
      <span
        v-if="live"
        class="ml-auto shrink-0 flex items-center gap-1 text-accent text-xs"
        title="Someone is replying to this right now"
      >
        <span class="w-1.5 h-1.5 rounded-full bg-accent animate-pulse"></span> Active now
      </span>
    </header>

    <RemovedNotice
      v-if="post.removed"
      :removed-by="post.removed_by"
      :removed-at="post.removed_at"
      :can-restore="canRestore"
      class="mt-1"
      @history="historyOpen = true"
      @restore="restorePost"
    >
      <EmojiHtml class="post-body text-ash text-sm leading-relaxed break-words" :html="post.body_html" />
    </RemovedNotice>

    <template v-else>
    <EmojiHtml class="post-body text-parchment text-sm leading-relaxed break-words" :html="post.body_html" />

    <!-- Hashtag-style tags — click filters the main feed to that tag. -->
    <div v-if="post.tags.length" class="mt-2 flex flex-wrap gap-1.5">
      <router-link
        v-for="t in post.tags"
        :key="t"
        :to="`/?tag=${encodeURIComponent(t)}`"
        class="inline-block rounded-full bg-secondary/10 px-2 py-0.5 text-secondary-fg text-xs hover:bg-secondary/20 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
      >#{{ t }}</router-link>
    </div>

    <footer :class="compact ? 'mt-1.5' : 'mt-3'">
      <div class="flex items-end justify-between gap-2">
        <!-- Existing reactions (always visible); click to toggle. -->
        <div class="flex flex-wrap items-center gap-1 min-w-0">
          <button
            v-for="r in shownReactions"
            :key="r.emoji"
            type="button"
            :disabled="busy || (isGoldStar(r.emoji) && isOwn)"
            @click="react(r.emoji)"
            :class="[
              'inline-flex items-center gap-1 px-1.5 py-0.5 rounded-full border text-xs transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-accent',
              chipTone(r.emoji, r.you),
            ]"
            :aria-pressed="r.you"
          >
            <ReactionToken :emoji="r.emoji" /> <span class="tabular-nums">{{ r.count }}</span>
          </button>
        </div>

        <!-- Tight, always-visible action group in the bottom-right. -->
        <div class="flex items-center gap-0.5 shrink-0">
          <GoldStarButton :own="isOwn" :you="starredByYou" :busy="busy" compact @give="react(GOLD_STAR)" />
          <ReactionQuickPick :disabled="busy" @pick="react" />
          <span class="w-px h-4 bg-pewter mx-0.5" aria-hidden="true"></span>
          <KebabMenu v-model:open="menuOpen" width="w-36">
            <MenuItem
              v-if="!isOwn"
              @click="menuOpen = false; reportOpen = true"
            >
              Report
            </MenuItem>
            <MenuItem
              v-if="isOwn"
              danger
              :disabled="removing"
              @click="menuOpen = false; deletePost()"
            >
              Delete
            </MenuItem>
            <!-- The deliberate half of the review surface. Shown only to
                 people responsible for where the post lives; the server
                 re-checks, so this is an affordance, not the gate. -->
            <MenuItem
              v-if="canHighlight && !post.removed"
              @click="menuOpen = false; highlightOpen = true"
            >
              Highlight
            </MenuItem>
            <MenuItem
              v-if="!isOwn && session.can('moderate_content')"
              danger
              :disabled="removing"
              @click="menuOpen = false; removePost()"
            >
              Remove (admin)
            </MenuItem>
          </KebabMenu>
        </div>
      </div>
    </footer>
    </template>

    <EditHistoryDialog v-if="historyOpen" target-type="post" :target-id="post.id" @close="historyOpen = false" />
    <ReportDialog v-if="reportOpen" target-type="post" :target-id="post.id" @close="reportOpen = false" />
    <HighlightDialog v-if="highlightOpen" :post="post" @close="highlightOpen = false" />
  </article>
</template>

<script setup lang="ts">
import { computed, ref } from "vue";
import { Megaphone, Users } from "lucide-vue-next";
import { postsApi, type Post, type ReactionSummary } from "../api/posts";
import { adminApi } from "../api/admin";
import { historyApi } from "../api/history";
import { useSessionStore } from "../stores/session";
import { relativeTime } from "../utils/time";
import { isLive } from "../utils/density";
import { recordReactionUse } from "../utils/reactionQuick";
import { useReactionFrames } from "../composables/useReactionFrames";
import MenuItem from "./MenuItem.vue";
import KebabMenu from "./KebabMenu.vue";
import EditHistoryDialog from "./EditHistoryDialog.vue";
import HighlightDialog from "./HighlightDialog.vue";
import EmojiHtml from "./EmojiHtml.vue";
import ReactionQuickPick from "./ReactionQuickPick.vue";
import UserAvatar from "./UserAvatar.vue";
import ReactionToken from "./ReactionToken.vue";
import GoldStarButton from "./GoldStarButton.vue";
import { useGoldStarsStore } from "../stores/goldStars";
import { GOLD_STAR, chipTone, isGoldStar } from "../utils/goldStar";
import RemovedNotice from "./RemovedNotice.vue";
import ReportDialog from "./ReportDialog.vue";
import RoleBadge from "./RoleBadge.vue";
import { usePresenceStore } from "../stores/presence";

// showGroup: render group attribution for group posts (true in the main feed;
// false on a group's own page, where attribution would be redundant).
// compact: tighter row for a short text thread — the stream decides, via
// utils/density.ts, so every surface that renders posts agrees.
// canHighlight: whether this viewer may vouch for the post — moderators
// anywhere, group owners on their own group's posts. Passed down rather than
// serialized per-post because the parent surface already knows the viewer's
// standing in the place it's rendering. The server is the real gate either way.
const props = defineProps<{
  post: Post;
  showGroup?: boolean;
  compact?: boolean;
  canHighlight?: boolean;
}>();
const emit = defineEmits<{ removed: [id: string] }>();
const session = useSessionStore();
const presence = usePresenceStore();
const removing = ref(false);
const menuOpen = ref(false);
const busy = ref(false);
const historyOpen = ref(false);
const reportOpen = ref(false);
const highlightOpen = ref(false);
const reactions = ref<ReactionSummary[]>([...props.post.reactions]);
// Live: somebody else reacting repaints this card in place. The card holds its
// own copy of the summary (the feed hands it a post, not a store row), so it
// listens for itself — see useReactionFrames.
useReactionFrames("post", computed(() => props.post.id), reactions);
const isOwn = computed(() => !!props.post.author && props.post.author.id === session.user?.id);
// Stars off: a 🌟 already given stays stored but off screen (utils/goldStar).
const goldStars = useGoldStarsStore();
const shownReactions = computed(() => reactions.value.filter((r) => goldStars.enabled || !isGoldStar(r.emoji)));
const starredByYou = computed(() => reactions.value.some((r) => isGoldStar(r.emoji) && r.you));
const live = computed(() => isLive(props.post));
// Moderators restore anything; an author restores only their own self-removal.
const canRestore = computed(
  () => session.can("moderate_content") || (isOwn.value && props.post.removed_by?.id === session.user?.id),
);

async function restorePost() {
  try {
    await historyApi.restore("post", props.post.id);
    props.post.removed = false;
  } catch {
    // transient — leave as-is
  }
}

async function deletePost() {
  if (removing.value || !confirm("Delete this post? You can restore it afterward.")) return;
  removing.value = true;
  try {
    await postsApi.remove(props.post.id);
    emit("removed", props.post.id);
  } finally {
    removing.value = false;
  }
}

async function react(token: string) {
  if (busy.value) return;
  busy.value = true;
  try {
    const res = await postsApi.toggleReaction("post", props.post.id, token);
    reactions.value = res.data.reactions;
    goldStars.apply(res.data.gold_stars);
    recordReactionUse(token);
  } catch (e) {
    // Out of stars repaints the star button; anything else is transient.
    goldStars.applyError(e);
  } finally {
    busy.value = false;
  }
}

async function removePost() {
  if (removing.value || !confirm("Remove this post for everyone? This cannot be undone.")) return;
  removing.value = true;
  try {
    await adminApi.deletePost(props.post.id);
    emit("removed", props.post.id);
  } finally {
    removing.value = false;
  }
}

</script>
