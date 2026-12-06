<template>
  <section class="bg-iron border border-pewter rounded-lg p-6 mt-4">
    <h2 class="font-display text-lg text-parchment">Signed-in devices</h2>
    <p class="mt-1 text-vellum text-sm">Sign out anything you don't recognise.</p>

    <p v-if="error" class="mt-3 text-error text-xs" role="alert">{{ error }}</p>
    <p v-if="loading" class="mt-4 text-ash text-sm">Loading…</p>

    <ul v-else class="mt-4 space-y-2">
      <li
        v-for="s in sessions"
        :key="s.id"
        class="flex items-center justify-between gap-3 rounded-md border border-pewter bg-obsidian px-3 py-2"
      >
        <div class="min-w-0">
          <p class="text-parchment text-sm">
            {{ s.device }}
            <span v-if="s.current" class="ml-2 text-moss text-xs">This device</span>
          </p>
          <p class="text-ash text-xs">
            Signed in {{ fmtDate(s.created_at) }}
            <template v-if="!s.current"> · last active {{ relativeTime(s.last_seen_at) }}</template>
          </p>
        </div>
        <!-- This device has the Sign out card below; ending it here would be the
             same act under a second name. -->
        <BaseButton v-if="!s.current" variant="ghost" :disabled="busy !== null" @click="end(s)">
          {{ busy === s.id ? "Signing out…" : "Sign out" }}
        </BaseButton>
      </li>
    </ul>

    <BaseButton
      v-if="others > 0"
      variant="secondary"
      class="mt-4"
      :disabled="busy !== null"
      @click="endOthers"
    >
      {{ busy === "others" ? "Signing out…" : "Sign out everywhere else" }}
    </BaseButton>
  </section>
</template>

<script setup lang="ts">
// Signed-in devices on the web; the phone's is SessionsSection in the app's settings.
import { computed, onMounted, ref } from "vue";
import { apiMessage } from "../api/client";
import { sessionsApi, type DeviceSession } from "../api/sessions";
import { relativeTime } from "../utils/time";
import BaseButton from "./BaseButton.vue";

const sessions = ref<DeviceSession[]>([]);
const loading = ref(true);
const error = ref<string | null>(null);
// The id being ended, "others" for the bulk action, or null.
const busy = ref<string | null>(null);

const others = computed(() => sessions.value.filter((s) => !s.current).length);

function fmtDate(iso: string): string {
  return new Date(iso).toLocaleDateString();
}

async function load() {
  try {
    const res = await sessionsApi.list();
    sessions.value = res.data.sessions;
    error.value = null;
  } catch (err) {
    error.value = apiMessage(err, "Couldn't load your devices.");
  } finally {
    loading.value = false;
  }
}

async function end(s: DeviceSession) {
  busy.value = s.id;
  try {
    await sessionsApi.end(s.id);
    sessions.value = sessions.value.filter((x) => x.id !== s.id);
  } catch (err) {
    error.value = apiMessage(err, "Couldn't sign that device out.");
  } finally {
    busy.value = null;
  }
}

async function endOthers() {
  busy.value = "others";
  try {
    await sessionsApi.endOthers();
    sessions.value = sessions.value.filter((x) => x.current);
  } catch (err) {
    error.value = apiMessage(err, "Couldn't sign the other devices out.");
  } finally {
    busy.value = null;
  }
}

onMounted(load);
</script>
