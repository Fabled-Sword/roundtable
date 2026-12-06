<template>
  <!-- Absent, not disabled. Without `moderate_users` the server refuses both
       the read and the write, and a control that can only ever refuse is worse
       than no control at all. Absent on your own profile for the same reason. -->
  <div v-if="allowed && state" class="mt-5 pt-4 border-t-hairline">
    <template v-if="suspended">
      <p class="text-error text-sm font-medium">Suspended</p>
      <p class="mt-1 text-vellum text-sm">
        {{ state.suspension_reason || "No reason recorded" }} ·
        <!-- An indefinite suspension has a start and no end. Saying so beats a
             blank, which reads as missing data. -->
        {{ state.suspended_until ? `until ${until}` : "no end date" }}
      </p>
      <!-- What it answered — and, when it answered nothing, that. A moderator
           reading another moderator's work is who this line is for. -->
      <SuspensionCitation
        class="mt-2"
        :cited="state.cited"
        empty-label="No report was cited for this suspension."
      />
      <BaseButton variant="secondary" class="mt-3" :disabled="busy" @click="lift">
        {{ busy ? "Working…" : "Lift suspension" }}
      </BaseButton>
    </template>
    <template v-else>
      <BaseButton variant="destructive" :disabled="busy" @click="asking = true">
        Suspend {{ displayName }}…
      </BaseButton>
      <p class="mt-2 text-ash text-xs">
        Blocking is yours alone; suspending is the community acting. They’re offered
        together because both answer “this person, and what do I do about them” — and
        they are not the same weight.
      </p>
    </template>
    <p v-if="error" class="mt-2 text-error text-xs" role="alert">{{ error }}</p>
  </div>

  <!-- No report to cite from here: a profile is where a moderator arrives when
       they saw something themselves, rather than from the queue. The dialog
       says so out loud rather than leaving it to be noticed later. -->
  <SuspendDialog
    v-if="asking"
    :user-id="userId"
    :display-name="displayName"
    :report-id="null"
    @close="asking = false"
    @suspended="load(userId)"
  />
</template>

<script setup lang="ts">
// Suspending a member, on their own profile.
//
// The phone has had this since 2818; the web had `SuspendDialog` wired only
// into the admin console, which meant a delegated moderator who found somebody
// through a conversation had to go and find them again in a list. This is the
// surface 2862 says it lives on.
import { computed, ref, watch } from "vue";
import { adminApi, type ModerationState } from "../api/admin";
import BaseButton from "./BaseButton.vue";
import SuspendDialog from "./SuspendDialog.vue";
import SuspensionCitation from "./SuspensionCitation.vue";
import { useSessionStore } from "../stores/session";

const props = defineProps<{ userId: string; displayName: string }>();

const session = useSessionStore();
const allowed = computed(() => session.can("moderate_users"));

const state = ref<ModerationState | null>(null);
const asking = ref(false);
const busy = ref(false);
const error = ref("");

const suspended = computed(() => !!state.value?.suspended_at);
// An absolute date, deliberately NOT `relativeTime`: that helper reads the
// PAST, and a suspension's end is ahead of the clock, so it answers "just now"
// for every timed suspension there is. A moderator deciding whether to lift one
// wants the day it lifts itself anyway.
const until = computed(() => {
  const iso = state.value?.suspended_until;
  return iso ? new Date(iso).toLocaleString() : "";
});

async function load(id: string) {
  if (!allowed.value) return;
  error.value = "";
  try {
    const res = await adminApi.moderation(id);
    state.value = res.data;
  } catch {
    // No state means no section: a moderation panel that can't say whether
    // somebody is already suspended is one that invites suspending them twice.
    state.value = null;
  }
}

async function lift() {
  busy.value = true;
  error.value = "";
  try {
    await adminApi.unsuspend(props.userId);
    await load(props.userId);
  } catch {
    error.value = "Couldn’t lift that suspension. Try again.";
  } finally {
    busy.value = false;
  }
}

watch(() => props.userId, load, { immediate: true });
</script>
