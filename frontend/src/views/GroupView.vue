<template>
  <div class="page-container space-y-4">
    <router-link to="/groups" class="text-vellum text-xs hover:text-parchment">← All groups</router-link>

    <p v-if="loading" class="text-ash text-sm">Loading…</p>
    <p v-else-if="forbidden" class="text-ash text-sm" role="alert">
      This is a private group — you need an invite to see it.
    </p>
    <p v-else-if="!group" class="text-ash text-sm" role="alert">Group not found.</p>

    <template v-else>
      <!-- Only the creator can reach a group in either state, so this is
           addressed to them: what's happening, or what happened. -->
      <div
        v-if="group.status !== 'active'"
        class="rounded-lg p-4 border"
        :class="group.status === 'pending'
          ? 'border-secondary/40 bg-secondary/5'
          : 'border-error/40 bg-error/5'"
        role="status"
      >
        <p class="text-parchment text-sm">
          {{ group.status === "pending"
            ? "Waiting on review. Nobody else can see this group yet."
            : "This group wasn't approved." }}
        </p>
        <p v-if="group.rejection_reason" class="text-vellum text-sm mt-1">
          {{ group.rejection_reason }}
        </p>
      </div>

      <!-- Header -->
      <div class="bg-iron border border-pewter rounded-lg p-5">
        <div class="flex items-start justify-between gap-3">
          <div class="min-w-0">
            <h1 class="font-display text-2xl text-parchment flex items-center gap-2 min-w-0">
              <span class="truncate">{{ group.name }}</span>
              <span
                class="text-[10px] uppercase tracking-wide rounded-full px-1.5 py-0.5 shrink-0"
                :class="group.visibility === 'public' ? 'bg-slate text-vellum' : 'bg-accent/15 text-accent-fg'"
              >{{ group.visibility === "public" ? "listed" : "hidden" }}</span>
            </h1>
            <p v-if="group.description" class="text-parchment text-sm mt-1 whitespace-pre-line">{{ group.description }}</p>
            <p class="text-ash text-xs mt-1">{{ group.member_count }} {{ group.member_count === 1 ? "member" : "members" }}</p>
          </div>
          <div class="flex flex-col items-end gap-1.5 shrink-0">
            <BaseButton
              v-if="!group.is_member && group.join_policy !== 'invite'"
              :disabled="busy || requested"
              @click="join"
            >{{ joinLabel }}</BaseButton>
            <span v-else-if="!group.is_member" class="text-ash text-xs">Invite only</span>
            <BaseButton v-else-if="group.is_member && group.role !== 'owner'" variant="ghost" :disabled="busy" @click="leave">Leave</BaseButton>
            <BaseButton v-if="group.role === 'owner'" variant="ghost" @click="editing = !editing">Manage</BaseButton>
          </div>
        </div>

        <!-- Owner management -->
        <form v-if="editing && group.role === 'owner'" class="mt-4 pt-4 border-t border-pewter space-y-3" @submit.prevent="saveEdit">
          <BaseInput v-model="editForm.name" label="Name" required />
          <!-- Changed on its own, not on Save: the upload is its own request and
               its own kind of failure, and a picture that didn't encode should
               not take a rename down with it. -->
          <div>
            <span class="block text-vellum text-xs uppercase tracking-wide mb-1">Picture</span>
            <div class="flex items-center gap-3">
              <span
                class="w-12 h-12 shrink-0 rounded-lg overflow-hidden bg-obsidian border border-pewter grid place-items-center"
              >
                <img
                  v-if="groupPicture"
                  :src="groupPicture"
                  alt=""
                  class="w-full h-full object-cover"
                />
                <span v-else class="text-ash text-lg font-display">{{ groupInitial }}</span>
              </span>
              <button
                type="button"
                class="text-vellum text-xs hover:text-parchment underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
                :disabled="uploadingPicture"
                @click="pictureInput?.click()"
              >
                {{ uploadingPicture ? "Uploading…" : group.avatar_path ? "Change picture" : "Add a picture" }}
              </button>
              <input ref="pictureInput" type="file" accept="image/*" class="hidden" @change="onPicturePicked" />
            </div>
            <p v-if="pictureError" class="text-error text-xs mt-1" role="alert">{{ pictureError }}</p>
            <p v-else class="text-ash text-xs mt-1">
              How this space introduces itself in everyone's sidebar.
            </p>
          </div>
          <div>
            <label class="block text-vellum text-xs uppercase tracking-wide mb-1">Description</label>
            <textarea
              v-model="editForm.description"
              rows="2"
              maxlength="500"
              class="w-full px-3 py-2 rounded-md bg-obsidian border border-pewter text-parchment text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            ></textarea>
          </div>
          <fieldset class="space-y-1.5">
            <legend class="text-vellum text-xs uppercase tracking-wide mb-1">Who can find it</legend>
            <label class="flex items-center gap-2 text-sm text-parchment">
              <input v-model="editForm.visibility" type="radio" value="public" class="accent-accent" /> Listed
            </label>
            <label class="flex items-center gap-2 text-sm text-parchment">
              <input v-model="editForm.visibility" type="radio" value="private" class="accent-accent" /> Hidden
            </label>
          </fieldset>
          <fieldset class="space-y-1.5">
            <legend class="text-vellum text-xs uppercase tracking-wide mb-1">Who can join</legend>
            <label class="flex items-center gap-2 text-sm text-parchment">
              <input v-model="editForm.joinPolicy" type="radio" value="open" class="accent-accent" /> Anyone
            </label>
            <label class="flex items-center gap-2 text-sm text-parchment">
              <input v-model="editForm.joinPolicy" type="radio" value="request" class="accent-accent" /> Anyone who asks
            </label>
            <label class="flex items-center gap-2 text-sm text-parchment">
              <input v-model="editForm.joinPolicy" type="radio" value="invite" class="accent-accent" /> Only who you invite
            </label>
          </fieldset>
          <div class="flex gap-2">
            <BaseButton type="submit" :disabled="busy">Save</BaseButton>
            <BaseButton type="button" variant="ghost" @click="confirmDelete">Delete group</BaseButton>
          </div>
        </form>
      </div>

      <!-- Channels. A space with one channel reads exactly like a group did
           before spaces existed — the list just happens to have one row.
           Management lives in the component: after 2924 this is the only place
           a space's channel can be renamed, deleted or put in an order. -->
      <GroupChannels
        v-if="group.is_member"
        :group-id="group.id"
        :channels="group.channels"
        :can-manage="group.role === 'owner'"
        @changed="loadGroup"
      />

      <!-- Members -->
      <div class="bg-iron border border-pewter rounded-lg p-4">
        <p class="text-vellum text-[11px] font-medium uppercase tracking-wide mb-2">Members</p>
        <ul class="space-y-1.5">
          <li v-for="m in group.members" :key="m.id" class="flex items-center gap-2">
            <UserAvatar box="w-7 h-7" text="text-xs" :name="m.display_name" :avatar-path="m.avatar_path" />
            <router-link :to="`/u/${m.handle}`" class="text-parchment text-sm truncate hover:underline">{{ m.display_name }}</router-link>
            <span v-if="m.group_role === 'owner'" class="text-vellum text-[11px] font-medium uppercase">owner</span>
            <span v-if="m.group_role !== 'owner'" class="ml-auto flex items-center gap-2 shrink-0">
              <!-- Succession. Without it the only way out of owning a space
                   is deleting it, taking every message with it, and a
                   suspended owner would freeze their space for good. -->
              <button
                v-if="canTransfer"
                type="button"
                class="text-ash text-xs hover:text-accent focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
                @click="pendingOwner = m"
              >
                Make owner
              </button>
              <button
                v-if="group.role === 'owner'"
                type="button"
                class="text-ash text-xs hover:text-error focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
                @click="removeMember(m.id)"
              >
                Remove
              </button>
            </span>
          </li>
        </ul>

        <!-- Said where the power is used, not in a settings page nobody opens.
             An admin looking at a space they are not in is looking at somebody
             else's room, and the page should say so rather than presenting
             itself as ordinary access. -->
        <p v-if="transferError" class="text-error text-xs mt-2" role="alert">{{ transferError }}</p>

        <p v-if="adminOnlyView" class="mt-3 pt-3 border-t border-pewter text-ash text-xs">
          You're seeing this as an instance admin — you're not a member. You can name a new
          owner from this list; everything else about this space belongs to whoever owns it.
        </p>

        <!-- People asking to be let in. Only reachable under join_policy
             'request'; an empty queue renders nothing rather than a header
             over a void. -->
        <div v-if="group.role === 'owner' && joinRequests.length" class="mt-3 pt-3 border-t border-pewter">
          <p class="text-vellum text-[11px] font-medium uppercase tracking-wide mb-2">
            Asking to join ({{ joinRequests.length }})
          </p>
          <ul class="space-y-2">
            <li v-for="r in joinRequests" :key="r.id" class="flex items-start gap-2">
              <div class="min-w-0 flex-1">
                <p class="text-parchment text-xs truncate">
                  {{ r.user.display_name }} <span class="text-ash">@{{ r.user.handle }}</span>
                </p>
                <p v-if="r.message" class="text-vellum text-xs mt-0.5 italic">“{{ r.message }}”</p>
              </div>
              <div class="flex gap-1 shrink-0">
                <button
                  type="button"
                  class="px-2 py-0.5 rounded text-xs text-accent hover:bg-slate focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                  :disabled="busy"
                  @click="answerRequest(r, true)"
                >Let in</button>
                <button
                  type="button"
                  class="px-2 py-0.5 rounded text-xs text-ash hover:bg-slate focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                  :disabled="busy"
                  @click="answerRequest(r, false)"
                >No</button>
              </div>
            </li>
          </ul>
        </div>

        <div v-if="group.role === 'owner'" class="mt-3 pt-3 border-t border-pewter">
          <input
            v-model="memberQuery"
            type="search"
            placeholder="Invite someone…"
            class="w-full px-2 py-1 rounded bg-obsidian border border-pewter text-parchment text-xs placeholder-ash focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            @input="searchUsers"
          />
          <ul v-if="memberResults.length" class="mt-1 space-y-0.5">
            <li v-for="u in memberResults" :key="u.id">
              <button
                type="button"
                class="w-full text-left px-2 py-1 rounded text-xs text-vellum hover:bg-slate"
                @click="inviteMember(u.id)"
              >
                {{ u.display_name }} <span class="text-ash">@{{ u.handle }}</span>
              </button>
            </li>
          </ul>
        </div>
      </div>

      <!-- Group events -->
      <div v-if="group.is_member" class="bg-iron border border-pewter rounded-lg p-4">
        <EventList :group-id="group.id" label="Events" />
      </div>

      <!-- Member feed preference: members see this group's posts in their own
           main feed by default; this opts out. (Announcements still come through.) -->
      <label
        v-if="group.is_member"
        class="flex items-center gap-2 text-vellum text-xs px-1"
      >
        <input
          type="checkbox"
          class="accent-accent"
          :checked="!group.feed_muted"
          :disabled="busy"
          @change="toggleFeedMuted"
        />
        Show this group's posts in my main feed
      </label>

      <!-- Group feed. No composer: a group's stream fills from its own channels,
           the same way the community one does. Announcing is still a moderator
           act, but it now happens where the words were said — promote a message
           in one of this group's channels. -->
      <p v-if="!group.is_member" class="text-ash text-sm">Join to take part in this group.</p>

      <!-- Same density rules as the main stream — a group feed is a stream too,
           and two streams disagreeing on how a post looks is exactly the drift
           utils/density.ts exists to prevent. -->
      <div v-if="posts.length" class="bg-iron/40 border-hairline rounded-md p-3 sm:p-4 space-y-2.5">
        <!-- An owner can vouch for what happens in their own group; the reach
             stops at people who chose to join, so it needs no wider standing. -->
        <PostCard
          v-for="post in posts"
          :key="post.id"
          :post="post"
          :compact="postDensity(post) === 'compact'"
          :can-highlight="session.can('moderate_content') || group.role === 'owner'"
          @removed="onRemoved"
        />
        <div v-if="nextCursor" class="flex justify-center pt-1">
          <BaseButton variant="ghost" :disabled="loadingFeed" @click="loadMore">
            {{ loadingFeed ? "Loading…" : "Load more" }}
          </BaseButton>
        </div>
      </div>
      <p v-else-if="!loadingFeed" class="text-ash text-sm">No posts in this group yet.</p>
    </template>

    <!-- Ownership is the one thing here that cannot be undone from this page:
         hand it on and the button that hands it back belongs to somebody else.
         So the dialog says what is moving, not just who to. -->
    <ConfirmDialog
      v-if="pendingOwner"
      label="Transfer ownership"
      :title="`Make ${pendingOwner.display_name} the owner?`"
      confirm-label="Make owner"
      destructive
      :busy="busy"
      @cancel="pendingOwner = null"
      @confirm="confirmTransfer"
    >
      <p class="text-vellum text-sm">
        They get everything an owner has: the space's name and settings, its channels,
        who's let in, and the power to delete it.
      </p>
      <p class="text-ash text-xs">
        {{ transferCost }}
      </p>
    </ConfirmDialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  groupsApi,
  type GroupDetail,
  type GroupJoinRequest,
  type GroupMemberUser,
  type JoinPolicy,
} from "../api/groups";
import { mediaUrl } from "../utils/media";
import { postsApi, type Author, type Post } from "../api/posts";
import { api, ApiError } from "../api/client";
import BaseButton from "../components/BaseButton.vue";
import BaseInput from "../components/BaseInput.vue";
import EventList from "../components/EventList.vue";
import GroupChannels from "../components/GroupChannels.vue";
import PostCard from "../components/PostCard.vue";
import { postDensity } from "../utils/density";
import UserAvatar from "../components/UserAvatar.vue";
import { useSessionStore } from "../stores/session";
import ConfirmDialog from "../components/ConfirmDialog.vue";

const route = useRoute();
const router = useRouter();
const session = useSessionStore();

const group = ref<GroupDetail | null>(null);
const loading = ref(true);
const forbidden = ref(false);
const busy = ref(false);
const editing = ref(false);

const editForm = reactive({
  name: "",
  description: "",
  visibility: "public" as "public" | "private",
  joinPolicy: "open" as JoinPolicy,
});

// ── ownership ───────────────────────────────────────────────────────────────
// Two callers, one control: the owner handing the space on, and an instance
// admin unsticking one whose owner is suspended or gone. The server gates it
// the same way — see groups/routes.transfer_ownership for why this is
// `is_admin` rather than a delegatable capability.
const pendingOwner = ref<GroupMemberUser | null>(null);
const transferError = ref("");

const isAdmin = computed(() => session.user?.is_admin === true);
const canTransfer = computed(() => group.value?.role === "owner" || isAdmin.value);
// An admin who is not in the space. Worth saying out loud on the page: they are
// looking at somebody else's room, not at ordinary access.
const adminOnlyView = computed(() => isAdmin.value && group.value?.role === null);

const transferCost = computed(() => {
  if (!pendingOwner.value) return "";
  return group.value?.role === "owner"
    ? "You stay a member, and you can't take it back yourself — only the new owner can hand it on again."
    : "The current owner becomes an ordinary member, and they'll be told you moved it.";
});

async function confirmTransfer() {
  const m = pendingOwner.value;
  if (!m || busy.value) return;
  busy.value = true;
  transferError.value = "";
  try {
    await groupsApi.transferOwnership(groupId(), m.id);
    pendingOwner.value = null;
    await loadGroup();
  } catch (e) {
    pendingOwner.value = null;
    const code = e instanceof ApiError ? (e.body as { error?: string } | null)?.error : undefined;
    transferError.value =
      code === "not_a_member"
        ? "They're not in this space any more."
        : code === "already_owner"
          ? "They already own it."
          : "Couldn’t transfer ownership.";
  } finally {
    busy.value = false;
  }
}

// Owner-side queue of people asking in; viewer-side "I've asked" latch.
const joinRequests = ref<GroupJoinRequest[]>([]);
const requested = ref(false);
const invitedIds = ref<string[]>([]);

const posts = ref<Post[]>([]);
const nextCursor = ref<string | null>(null);
const loadingFeed = ref(false);

const groupId = () => String(route.params.id);

async function loadGroup() {
  loading.value = true;
  forbidden.value = false;
  group.value = null;
  try {
    const res = await groupsApi.get(groupId());
    group.value = res.data;
    editForm.name = res.data.name;
    editForm.description = res.data.description ?? "";
    editForm.visibility = res.data.visibility;
    editForm.joinPolicy = res.data.join_policy;
    await loadRequests();
  } catch (e) {
    if (e instanceof ApiError && e.status === 403) forbidden.value = true;
  } finally {
    loading.value = false;
  }
}

async function loadFeed(reset = true) {
  if (loadingFeed.value) return;
  loadingFeed.value = true;
  try {
    const res = await postsApi.feed(reset ? undefined : nextCursor.value ?? undefined, groupId());
    posts.value = reset ? res.data.items : [...posts.value, ...res.data.items];
    nextCursor.value = res.data.next_cursor;
  } catch {
    // leave existing posts in place
  } finally {
    loadingFeed.value = false;
  }
}
function loadMore() {
  loadFeed(false);
}

function onRemoved(id: string) {
  posts.value = posts.value.filter((p) => p.id !== id);
}

const joinLabel = computed(() => {
  if (requested.value) return "Asked";
  return group.value?.join_policy === "request" ? "Ask to join" : "Join";
});

async function join() {
  busy.value = true;
  try {
    if (group.value?.join_policy === "request") {
      await groupsApi.requestJoin(groupId());
      // No membership yet — say so rather than silently doing nothing visible.
      requested.value = true;
    } else {
      await groupsApi.join(groupId());
      // Reload both: joining is the moment the stream becomes readable, and
      // loadAll is what knows that order.
      await loadAll();
    }
  } finally {
    busy.value = false;
  }
}

async function loadRequests() {
  if (group.value?.role !== "owner" || group.value.join_policy !== "request") {
    joinRequests.value = [];
    return;
  }
  try {
    const res = await groupsApi.requests(groupId());
    joinRequests.value = res.data.items;
  } catch {
    joinRequests.value = [];
  }
}

async function answerRequest(r: GroupJoinRequest, accept: boolean) {
  busy.value = true;
  try {
    await groupsApi.answerRequest(r.id, accept);
    joinRequests.value = joinRequests.value.filter((x) => x.id !== r.id);
    if (accept) await loadGroup();
  } finally {
    busy.value = false;
  }
}
async function leave() {
  if (!window.confirm("Leave this group?")) return;
  busy.value = true;
  try {
    await groupsApi.leave(groupId());
    router.push("/groups");
  } finally {
    busy.value = false;
  }
}
const pictureInput = ref<HTMLInputElement | null>(null);
const uploadingPicture = ref(false);
const pictureError = ref("");
const groupInitial = computed(() => (group.value?.name || "?").trim().charAt(0).toUpperCase());
// `?? undefined` because `src` takes a string or nothing — null is neither, and
// vue-tsc is right to say so.
const groupPicture = computed(() => mediaUrl(group.value?.avatar_path) ?? undefined);

async function onPicturePicked(e: Event) {
  const input = e.target as HTMLInputElement;
  const file = input.files?.[0];
  // Cleared so choosing the same file again still fires a change.
  input.value = "";
  if (!file) return;
  uploadingPicture.value = true;
  pictureError.value = "";
  try {
    // Only the picture is taken from the response. It returns a Group, and this
    // view holds a GroupDetail — assigning it wholesale would silently drop the
    // members and channels this page is built out of.
    const updated = await groupsApi.uploadAvatar(groupId(), file);
    if (group.value) group.value.avatar_path = updated.avatar_path;
  } catch {
    pictureError.value = "That picture couldn't be used. Try a different image.";
  } finally {
    uploadingPicture.value = false;
  }
}

async function saveEdit() {
  if (busy.value) return;
  busy.value = true;
  try {
    await groupsApi.update(groupId(), {
      name: editForm.name.trim(),
      description: editForm.description.trim() || undefined,
      visibility: editForm.visibility,
      join_policy: editForm.joinPolicy,
    });
    editing.value = false;
    await loadGroup();
  } finally {
    busy.value = false;
  }
}
async function toggleFeedMuted(e: Event) {
  if (!group.value || busy.value) return;
  const muted = !(e.target as HTMLInputElement).checked; // unchecked = muted
  busy.value = true;
  try {
    const res = await groupsApi.setFeedMuted(groupId(), muted);
    group.value.feed_muted = res.data.feed_muted;
  } catch {
    // revert the checkbox to the known state on failure
    (e.target as HTMLInputElement).checked = !group.value.feed_muted;
  } finally {
    busy.value = false;
  }
}

async function confirmDelete() {
  if (!window.confirm("Delete this group? Its posts and chat room are removed too.")) return;
  busy.value = true;
  try {
    await groupsApi.remove(groupId());
    router.push("/groups");
  } finally {
    busy.value = false;
  }
}

// Owner: add a member.
const memberQuery = ref("");
const memberResults = ref<Author[]>([]);
let searchTimer: ReturnType<typeof setTimeout> | undefined;
function searchUsers() {
  if (searchTimer) clearTimeout(searchTimer);
  const q = memberQuery.value.trim();
  if (!q) {
    memberResults.value = [];
    return;
  }
  searchTimer = setTimeout(async () => {
    try {
      const res = await api.get<{ items: Author[] }>(`/api/users/search?q=${encodeURIComponent(q)}`);
      // Hide both existing members and anyone already invited this session —
      // a second invite would only 409, and offering it reads as a bug.
      const have = new Set([
        ...(group.value?.members ?? []).map((m) => m.id),
        ...invitedIds.value,
      ]);
      memberResults.value = res.data.items.filter((u) => !have.has(u.id));
    } catch {
      memberResults.value = [];
    }
  }, 200);
}
async function inviteMember(userId: string) {
  try {
    // An offer, not an add — they still choose. The member list won't change
    // until they accept, so refresh the request queue rather than the group.
    await groupsApi.invite(groupId(), userId);
    memberQuery.value = "";
    memberResults.value = [];
    invitedIds.value = [...invitedIds.value, userId];
    await loadRequests();
  } catch {
    // ignore — transient
  }
}
async function removeMember(userId: string) {
  try {
    await groupsApi.removeMember(groupId(), userId);
    await loadGroup();
  } catch {
    // ignore
  }
}

async function loadAll() {
  await loadGroup();
  // A group's stream is its members' — its posts are promotions of its
  // channels. Asking as a non-member is a 403 the page would only swallow, and
  // the "Join to take part in this group" line below already says why the space
  // is empty.
  if (group.value?.is_member) await loadFeed(true);
}

onMounted(loadAll);
// Re-load when navigating between groups without unmounting.
watch(() => route.params.id, loadAll);
</script>
