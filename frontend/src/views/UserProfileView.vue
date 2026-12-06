<template>
  <div class="page-container">
    <p v-if="loading" class="text-ash text-sm mt-4">Loading…</p>
    <p v-else-if="!user" class="text-ash text-sm mt-4" role="alert">User not found.</p>
    <template v-else>
      <!-- 1. Who they are. -->
      <div class="mt-4 bg-iron border border-pewter rounded-lg p-6">
        <div class="flex items-center gap-4">
          <UserAvatar
            box="w-16 h-16"
            text="text-xl"
            :name="user.display_name"
            :avatar-path="user.avatar_path"
            :online="presence.isOnline(user.id)"
          />
          <div class="min-w-0">
            <h1 class="font-display text-2xl text-parchment flex items-center gap-2">
              {{ user.display_name }}
              <RoleBadge :user-id="user.id" />
            </h1>
            <p class="text-vellum text-sm">@{{ user.handle }}</p>
            <p v-if="user.status_text" class="text-ash text-sm italic truncate">{{ user.status_text }}</p>
          </div>
        </div>
        <p v-if="user.bio" class="mt-4 text-parchment text-sm whitespace-pre-line">{{ user.bio }}</p>
      </div>

      <!-- 2. Where the two of you already overlap. -->
      <SharedGround v-if="!isSelf" :user-id="user.id" />

      <!-- 3. What the community kept of what they said. Sits beside shared
           ground because the two answer the same kind of question — what is
           already here between you and this person — rather than "who are
           they" (above) or "what do you do about them" (below). Shown on your
           own profile too: it is the one section that is as interesting about
           yourself as about a stranger. -->
      <MemberLifted :user-id="user.id" :is-self="isSelf" />

      <!-- 4. What they've earned. -->
      <MemberAchievements :user-id="user.id" />

      <!-- 5. What you do about them.
           Below the things that tell you who this is, because deciding to
           message, block or suspend somebody comes after recognising them —
           the same order the phone's MemberContent already argues for. Absent
           on your own profile: blocking yourself would quietly hide your own
           messages from you, and the server refuses it. -->
      <section v-if="!isSelf" class="mt-4 bg-iron border border-pewter rounded-lg p-5">
        <h2 class="font-display text-lg text-parchment mb-3">Actions</h2>

        <!-- The page's primary action, and the reason most people arrive here.
             Hidden while you have them blocked rather than offered and refused:
             the server stops a new conversation in either direction, and the
             panel below already explains why. -->
        <template v-if="!blocked">
          <BaseButton :disabled="opening" @click="openDm(user.id)">
            {{ opening ? "Opening…" : `Message ${user.display_name}` }}
          </BaseButton>
          <p v-if="dmError" class="mt-2 text-error text-xs" role="alert">{{ dmError }}</p>
        </template>

        <div :class="blocked ? '' : 'mt-5 pt-4 border-t-hairline'">
          <template v-if="blocked">
            <p class="text-vellum text-sm">
              You've blocked {{ user.display_name }}. Their messages show as
              <span class="italic">Blocked message</span>, and they can't reach you.
            </p>
            <BaseButton variant="secondary" class="mt-3" :disabled="busy" @click="unblock">
              {{ busy ? "Working…" : "Unblock" }}
            </BaseButton>
          </template>
          <template v-else>
            <BaseButton variant="secondary" :disabled="busy" @click="confirming = true">
              Block {{ user.display_name }}
            </BaseButton>
            <p class="mt-2 text-ash text-xs">
              Hides their messages and reactions from you, and stops them starting a conversation
              with you. They aren't told, and they aren't removed from any channel — that's a
              moderator's call, not yours.
            </p>
          </template>
          <p v-if="error" class="mt-2 text-error text-xs" role="alert">{{ error }}</p>
        </div>

        <MemberSuspend :user-id="user.id" :display-name="user.display_name" />
      </section>

      <!-- 6. What they've shown.
           `owned` covers the case of reaching your own profile by handle rather
           than through the account menu — same person, so the same controls. -->
      <PhotoGallery
        :user-id="user.id"
        :initial-bucket="photoBucket"
        :owned="user.id === session.user?.id"
      />
    </template>

    <!-- Confirmed rather than done on the first click: it is reversible, but a
         mis-tap that silently starts hiding a colleague is a confusing thing to
         debug from the inside. -->
    <ConfirmDialog
      v-if="confirming && user"
      label="Block this member"
      title="Block this member?"
      :confirm-label="busy ? 'Blocking…' : 'Block'"
      :busy="busy"
      @cancel="confirming = false"
      @confirm="block"
    >
      <p class="text-parchment text-sm">
        You won't see messages, reactions or mentions from {{ user.display_name }}, and they
        won't be able to start a conversation with you.
      </p>
      <p class="text-ash text-xs">
        They aren't notified, and they'll still see what you post in shared channels. If
        they're breaking the rules, report them instead — that reaches a moderator.
      </p>
    </ConfirmDialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { api } from "../api/client";
import { type Author } from "../api/posts";
import BaseButton from "../components/BaseButton.vue";
import MemberAchievements from "../components/MemberAchievements.vue";
import MemberLifted from "../components/MemberLifted.vue";
import MemberSuspend from "../components/MemberSuspend.vue";
import PhotoGallery from "../components/PhotoGallery.vue";
import RoleBadge from "../components/RoleBadge.vue";
import SharedGround from "../components/SharedGround.vue";
import UserAvatar from "../components/UserAvatar.vue";
import { useOpenDm } from "../composables/useOpenDm";
import { useBlocksStore } from "../stores/blocks";
import { usePresenceStore } from "../stores/presence";
import { useSessionStore } from "../stores/session";
import ConfirmDialog from "../components/ConfirmDialog.vue";

const route = useRoute();

// Which photo filter to open on, from the URL. The "said you're in a photo"
// notification links to `?bucket=tagged` so it lands on the entry itself rather
// than on a profile the recipient then has to search.
const photoBucket = computed(() => {
  const raw = route.query.bucket;
  return typeof raw === "string" && raw ? raw : undefined;
});
const presence = usePresenceStore();
const session = useSessionStore();
const blocks = useBlocksStore();
// Shared with the person menu, the voice roster and the member rail, so
// "Message" means one thing and fails one way everywhere it appears.
const { openDm, opening, error: dmError } = useOpenDm();
const user = ref<Author | null>(null);
const loading = ref(true);
const confirming = ref(false);
const busy = ref(false);
const error = ref<string | null>(null);

const isSelf = computed(() => !!user.value && user.value.id === session.user?.id);
const blocked = computed(() => blocks.isBlocked(user.value?.id));

async function block() {
  if (!user.value) return;
  busy.value = true;
  error.value = null;
  try {
    await blocks.block(user.value);
    confirming.value = false;
  } catch {
    error.value = "Couldn't block that member. Try again.";
  } finally {
    busy.value = false;
  }
}

async function unblock() {
  if (!user.value) return;
  busy.value = true;
  error.value = null;
  try {
    await blocks.unblock(user.value.id);
  } catch {
    error.value = "Couldn't unblock that member. Try again.";
  } finally {
    busy.value = false;
  }
}

async function load(handle: string) {
  loading.value = true;
  user.value = null;
  try {
    const res = await api.get<Author>(`/api/users/by-handle/${encodeURIComponent(handle)}`);
    user.value = res.data;
  } catch {
    user.value = null;
  } finally {
    loading.value = false;
  }
}

onMounted(() => load(String(route.params.handle)));
watch(
  () => route.params.handle,
  (lp) => {
    if (lp) load(String(lp));
  },
);
</script>
