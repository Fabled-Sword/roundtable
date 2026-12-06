<template>
  <div class="page-container">
    <div class="bg-iron border border-pewter rounded-lg p-6">
      <div class="flex items-center gap-4">
        <UserAvatar box="w-16 h-16" text="text-xl" :name="displayName" :avatar-path="session.user?.avatar_path" />
        <div class="min-w-0 flex-1">
          <h1 class="font-display text-2xl text-parchment flex items-center gap-2">
            {{ displayName }}
            <RoleBadge :user-id="session.user?.id" />
          </h1>
          <p class="text-vellum text-sm">@{{ session.user?.handle }}</p>
          <p v-if="!editing && session.user?.status_text" class="text-ash text-sm italic truncate">
            {{ session.user.status_text }}
          </p>
        </div>
        <BaseButton v-if="!editing" variant="ghost" @click="startEdit">Edit</BaseButton>
      </div>

      <template v-if="!editing">
        <p v-if="session.user?.bio" class="mt-4 text-parchment text-sm whitespace-pre-line">{{ session.user.bio }}</p>
        <p v-else class="mt-4 text-ash text-sm">No bio yet.</p>
      </template>

      <form v-else class="mt-4 space-y-3" @submit.prevent="save">
        <BaseInput v-model="form.display_name" label="Display name" :error="errors.display_name" required />
        <div>
          <label for="status" class="block text-vellum text-xs uppercase tracking-wide mb-1">Status</label>
          <input
            id="status"
            v-model="form.status_text"
            type="text"
            maxlength="140"
            placeholder="A current thought or what you’re up to…"
            class="w-full px-3 py-2 rounded-md bg-obsidian border border-pewter text-parchment text-sm placeholder-ash focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          />
        </div>
        <div>
          <label for="bio" class="block text-vellum text-xs uppercase tracking-wide mb-1">Bio</label>
          <textarea
            id="bio"
            v-model="form.bio"
            rows="4"
            class="w-full px-3 py-2 rounded-md bg-obsidian border border-pewter text-parchment text-sm placeholder-ash focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          ></textarea>
        </div>
        <div class="flex items-center gap-3">
          <button
            type="button"
            @click="triggerAvatar"
            class="text-vellum text-xs hover:text-parchment underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
          >
            {{ uploadingAvatar ? "Uploading…" : "Change avatar" }}
          </button>
          <input ref="avatarInput" type="file" accept="image/*" class="hidden" @change="onAvatarPicked" />
        </div>
        <p v-if="errors.form" class="text-error text-xs" role="alert">{{ errors.form }}</p>
        <div class="flex gap-2">
          <BaseButton type="submit" :disabled="saving">{{ saving ? "Saving…" : "Save" }}</BaseButton>
          <BaseButton type="button" variant="ghost" @click="cancel">Cancel</BaseButton>
        </div>
      </form>

      <!-- The account itself is one link away rather than four cards down. -->
      <hr class="my-6 border-pewter" />
      <router-link
        to="/settings"
        class="text-vellum text-sm hover:text-parchment underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
      >
        Handle, connected accounts and other settings
      </router-link>
    </div>

    <!-- No shared ground here: you are in every room you are in. -->
    <MemberAchievements :user-id="session.user?.id" />
    <PhotoGallery
      v-if="session.user"
      :user-id="session.user.id"
      :initial-bucket="photoBucket"
      owned
    />
  </div>
</template>

<script setup lang="ts">
// What everybody else sees of you, plus the means to change it. Everything
// about the ACCOUNT — handle, connected logins, blocked members, the digest,
// the theme, signing out — moved to /settings, which is the split the phone
// made first. Four cards had accumulated here because each arrived on its own,
// which is how a page stops answering a question and becomes a list.
//
// The identity block below is deliberately NOT shared with UserProfileView.
// They look alike and are not the same thing: this one is a form that edits in
// place, that one is a read of somebody else with a presence dot. A component
// abstract enough to be both would be a form with its editing removed.
import { computed, reactive, ref } from "vue";
import { useRoute } from "vue-router";
import { api } from "../api/client";
import { uploadAvatar } from "../api/media";
import { useSessionStore, type SelfUser } from "../stores/session";
import BaseButton from "../components/BaseButton.vue";
import BaseInput from "../components/BaseInput.vue";
import MemberAchievements from "../components/MemberAchievements.vue";
import PhotoGallery from "../components/PhotoGallery.vue";
import RoleBadge from "../components/RoleBadge.vue";
import UserAvatar from "../components/UserAvatar.vue";

const session = useSessionStore();
const route = useRoute();

// Which photo filter to open on, from the URL. The "said you're in a photo"
// notification links to `?bucket=tagged` so it lands on the entry itself rather
// than on a profile the recipient then has to search.
const photoBucket = computed(() => {
  const raw = route.query.bucket;
  return typeof raw === "string" && raw ? raw : undefined;
});

const editing = ref(false);
const saving = ref(false);
const uploadingAvatar = ref(false);
const avatarInput = ref<HTMLInputElement | null>(null);
const form = reactive({ display_name: "", bio: "", status_text: "" });
const errors = reactive<{ display_name?: string; form?: string }>({});

const displayName = computed(() => session.user?.display_name ?? "");

function startEdit() {
  form.display_name = session.user?.display_name ?? "";
  form.bio = session.user?.bio ?? "";
  form.status_text = session.user?.status_text ?? "";
  errors.display_name = undefined;
  errors.form = undefined;
  editing.value = true;
}

function cancel() {
  editing.value = false;
}

async function save() {
  if (saving.value) return;
  errors.display_name = undefined;
  errors.form = undefined;
  if (!form.display_name.trim()) {
    errors.display_name = "Display name is required.";
    return;
  }
  saving.value = true;
  try {
    const res = await api.patch<SelfUser>("/api/users/me", {
      display_name: form.display_name.trim(),
      bio: form.bio.trim(),
      status_text: form.status_text.trim(),
    });
    session.user = res.data;
    editing.value = false;
  } catch {
    errors.form = "Couldn’t save. Try again.";
  } finally {
    saving.value = false;
  }
}

function triggerAvatar() {
  avatarInput.value?.click();
}

async function onAvatarPicked(e: Event) {
  const input = e.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = "";
  if (!file) return;
  uploadingAvatar.value = true;
  errors.form = undefined;
  try {
    session.user = await uploadAvatar(file);
  } catch {
    errors.form = "Avatar upload failed.";
  } finally {
    uploadingAvatar.value = false;
  }
}
</script>
