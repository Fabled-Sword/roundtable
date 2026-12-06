<template>
  <!-- You, at the top of the rail: one avatar for the whole app. It used to
       appear twice — once as the account-menu trigger in the tools row, once on
       this card — for a picture that can never differ between them.
       The account menu is now the cog at the end of this bar, so
       the avatar is shown once, next to the name it belongs to. -->
  <div v-if="session.user" class="shrink-0 px-3 py-2 min-h-14 flex flex-col justify-center">
    <div class="flex items-center gap-2">
      <UserAvatar
        box="w-9 h-9"
        :name="session.user.display_name"
        :avatar-path="session.user.avatar_path"
        :online="true"
        dot-size="sm"
      />
      <div class="min-w-0 flex-1">
        <p class="text-parchment text-sm font-medium truncate flex items-center gap-1">
          <span class="truncate">{{ session.user.display_name }}</span>
          <RoleBadge :user-id="session.user.id" />
        </p>
        <button
          v-if="!editingStatus"
          type="button"
          class="text-xs text-left max-w-full truncate block focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
          :class="session.user.status_text ? 'text-vellum hover:text-parchment' : 'text-ash hover:text-vellum italic'"
          @click="beginStatus"
        >
          {{ session.user.status_text || "Set a status…" }}
        </button>
      </div>
      <AccountMenu :can-invite="canInvite" class="shrink-0" />
    </div>
    <form v-if="editingStatus" class="mt-2 flex gap-1" @submit.prevent="saveStatus">
      <input
        ref="statusInput"
        v-model="statusDraft"
        type="text"
        maxlength="140"
        placeholder="What's happening?"
        class="flex-1 min-w-0 px-2 py-1 rounded bg-obsidian border-hairline text-parchment text-xs placeholder-ash focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        @keydown.esc="editingStatus = false"
      />
      <button type="submit" class="text-accent text-xs hover:opacity-80 shrink-0" :disabled="savingStatus">Save</button>
    </form>
  </div>
</template>

<script setup lang="ts">
import { nextTick, ref } from "vue";
import { api } from "../api/client";
import { useSessionStore, type SelfUser } from "../stores/session";
import AccountMenu from "./AccountMenu.vue";
import RoleBadge from "./RoleBadge.vue";
import UserAvatar from "./UserAvatar.vue";

defineProps<{ canInvite?: boolean }>();

const session = useSessionStore();

// Inline status editor. Lives here rather than in MemberRail because the roster
// stands down inside a room and your own status must not go with it.
const editingStatus = ref(false);
const statusDraft = ref("");
const savingStatus = ref(false);
const statusInput = ref<HTMLInputElement | null>(null);

async function beginStatus() {
  statusDraft.value = session.user?.status_text ?? "";
  editingStatus.value = true;
  await nextTick();
  statusInput.value?.focus();
}
async function saveStatus() {
  if (savingStatus.value) return;
  savingStatus.value = true;
  try {
    const res = await api.patch<SelfUser>("/api/users/me", { status_text: statusDraft.value.trim() });
    session.user = res.data;
    editingStatus.value = false;
  } catch {
    // leave the editor open so the user can retry
  } finally {
    savingStatus.value = false;
  }
}
</script>
