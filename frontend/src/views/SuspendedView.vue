<template>
  <div class="page-container max-w-2xl">
    <!-- The decision first. Everything below it is context for this. -->
    <section class="mt-6 rounded-lg border border-error/40 bg-iron p-6">
      <h1 class="font-display text-2xl text-error">Your account is suspended</h1>
      <p class="mt-2 text-vellum text-sm">
        You can see your own profile and appeal this decision. Nothing else in
        {{ configStore.config?.site_name ?? "the community" }} is reachable while the
        suspension stands.
      </p>

      <p class="mt-4 text-ash text-xs">Reason</p>
      <p class="text-parchment text-sm break-words">
        {{ suspension?.reason || "No reason was recorded." }}
      </p>

      <p class="mt-3 text-ash text-xs">
        <template v-if="suspension?.until">Ends {{ fmtDate(suspension.until) }}</template>
        <template v-else>There is no end date on this suspension.</template>
      </p>

      <!-- Your own words, when a report was cited. A reason alone is somebody's
           paraphrase of an incident; this is the incident, which is what an
           appeal actually has to argue with. It never names who reported it. -->
      <SuspensionCitation
        class="mt-4"
        :cited="suspension?.cited ?? null"
        empty-label="No specific message was cited for this suspension."
      />

      <div class="mt-5 pt-4 border-t-hairline">
        <p v-if="appealDone" class="text-moss text-sm">
          Your appeal has been submitted. A moderator will review it.
        </p>
        <form v-else class="space-y-3" @submit.prevent="onAppeal">
          <label class="text-vellum text-sm block" for="appeal-msg">Appeal this decision</label>
          <textarea
            id="appeal-msg"
            v-model="appealMessage"
            rows="4"
            maxlength="2000"
            placeholder="Explain why this suspension should be reviewed…"
            class="w-full px-3 py-2 rounded-md bg-obsidian border border-pewter text-parchment text-sm placeholder-ash focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          ></textarea>
          <p v-if="appealError" class="text-error text-xs" role="alert">{{ appealError }}</p>
          <div class="flex items-center gap-3">
            <BaseButton type="submit" :disabled="!appealMessage.trim() || appealing">
              {{ appealing ? "Submitting…" : "Submit appeal" }}
            </BaseButton>
            <button type="button" class="text-ash text-xs hover:text-vellum" @click="signOut">
              Sign out
            </button>
          </div>
        </form>
      </div>
    </section>

    <!-- Their profile, read-only. Not decoration: it is the one part of the
         community that is still theirs, and seeing it is the difference between
         a suspension and a deletion. -->
    <section v-if="user" class="mt-6 bg-iron border border-pewter rounded-lg p-6">
      <div class="flex items-center gap-4">
        <UserAvatar
          box="w-16 h-16"
          text="text-xl"
          :name="user.display_name"
          :avatar-path="user.avatar_path"
        />
        <div class="min-w-0">
          <h2 class="font-display text-2xl text-parchment">{{ user.display_name }}</h2>
          <p class="text-vellum text-sm">@{{ user.handle }}</p>
          <p v-if="user.status_text" class="text-ash text-sm italic truncate">
            {{ user.status_text }}
          </p>
        </div>
      </div>
      <p v-if="user.bio" class="mt-4 text-parchment text-sm whitespace-pre-line">{{ user.bio }}</p>
      <p class="mt-4 text-ash text-xs">
        Your profile can't be edited while the suspension stands.
      </p>
    </section>

    <MemberAchievements v-if="user" :user-id="user.id" />
    <!-- `owned: false` deliberately: these are their photos, and every control
         it would unlock is a write the server refuses. -->
    <PhotoGallery v-if="user" :user-id="user.id" :owned="false" />
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from "vue";
import { useRouter } from "vue-router";
import BaseButton from "../components/BaseButton.vue";
import MemberAchievements from "../components/MemberAchievements.vue";
import PhotoGallery from "../components/PhotoGallery.vue";
import SuspensionCitation from "../components/SuspensionCitation.vue";
import UserAvatar from "../components/UserAvatar.vue";
import { appealApi } from "../api/appeal";
import { apiDetail } from "../api/client";
import { useConfigStore } from "../stores/config";
import { useSessionStore } from "../stores/session";

const session = useSessionStore();
const configStore = useConfigStore();
const router = useRouter();

const user = computed(() => session.user);
const suspension = computed(() => session.suspension);

const appealMessage = ref("");
const appealing = ref(false);
const appealError = ref<string | null>(null);
const appealDone = ref(false);

function fmtDate(iso: string): string {
  return new Date(iso).toLocaleDateString();
}

async function onAppeal() {
  if (!appealMessage.value.trim() || appealing.value) return;
  appealing.value = true;
  appealError.value = null;
  try {
    await appealApi.submit(appealMessage.value.trim());
    appealDone.value = true;
  } catch (e) {
    // Re-filing is not an error — the server hands back the appeal already
    // waiting — but a member who reloaded and forgot deserves to be told that
    // rather than told to try again.
    appealError.value =
      apiDetail(e) === "not_suspended"
        ? "This suspension has been lifted. Reload to get back in."
        : "Couldn’t submit your appeal. Try again.";
  } finally {
    appealing.value = false;
  }
}

async function signOut() {
  await session.logout();
  router.push("/login");
}
</script>
