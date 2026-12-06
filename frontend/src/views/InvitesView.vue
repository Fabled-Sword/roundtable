<template>
  <div class="page-container space-y-5">
    <h1 class="font-display text-2xl text-parchment">Invite friends</h1>

    <p v-if="!canInvite" class="text-ash text-sm">
      Inviting is currently disabled. Ask an admin to enable member invites.
    </p>

    <template v-else>
      <form class="bg-iron border border-pewter rounded-lg p-4 space-y-3" @submit.prevent="create">
        <p class="text-vellum text-xs">
          Generate a link to share. Leave the fields blank for a quick single-use invite.
        </p>
        <div class="grid sm:grid-cols-2 gap-3">
          <BaseInput v-model="email" type="email" label="Bind to email (optional)" placeholder="friend@example.com" />
          <BaseInput v-model="note" label="Label (optional)" placeholder="e.g. cousin Sam" />
        </div>
        <div class="grid sm:grid-cols-2 gap-3">
          <label class="block">
            <span class="block text-vellum text-xs uppercase tracking-wide mb-1">Max uses</span>
            <input
              v-model.number="maxUses"
              type="number"
              min="1"
              max="100"
              class="w-full px-3 py-2 rounded-md bg-obsidian border border-pewter text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            />
          </label>
          <label class="block">
            <span class="block text-vellum text-xs uppercase tracking-wide mb-1">Expires in (days, optional)</span>
            <input
              v-model.number="expiresInDays"
              type="number"
              min="1"
              placeholder="never"
              class="w-full px-3 py-2 rounded-md bg-obsidian border border-pewter text-parchment placeholder-ash focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            />
          </label>
        </div>
        <p v-if="error" class="text-error text-xs" role="alert">{{ error }}</p>
        <BaseButton type="submit" :disabled="creating">{{ creating ? "Creating…" : "Create invite" }}</BaseButton>
      </form>

      <p v-if="loading && invites.length === 0" class="text-ash text-sm">Loading…</p>
      <p v-else-if="!loading && invites.length === 0" class="text-ash text-sm">No invites yet.</p>

      <ul class="space-y-2">
        <li v-for="inv in invites" :key="inv.id" class="bg-iron border border-pewter rounded-md p-3 space-y-2">
          <div class="flex items-center gap-2">
            <input
              :value="inv.url"
              readonly
              class="flex-1 min-w-0 bg-obsidian border border-pewter rounded px-2 py-1 text-xs text-vellum focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              @focus="($event.target as HTMLInputElement).select()"
            />
            <button
              type="button"
              class="text-xs text-vellum hover:text-parchment focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded px-1 shrink-0"
              @click="copy(inv)"
            >
              {{ copiedId === inv.id ? "Copied" : "Copy" }}
            </button>
            <button
              v-if="inv.status === 'active'"
              type="button"
              class="text-xs text-vellum hover:text-error focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded px-1 shrink-0"
              @click="revoke(inv)"
            >
              Revoke
            </button>
          </div>
          <div class="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-ash">
            <span class="uppercase tracking-wide" :class="statusClass(inv.status)">{{ inv.status }}</span>
            <span>{{ inv.uses }}/{{ inv.max_uses }} used</span>
            <span v-if="inv.email">· {{ inv.email }}</span>
            <span v-if="inv.note">· {{ inv.note }}</span>
            <span v-if="inv.expires_at">· expires {{ relativeTime(inv.expires_at) }}</span>
            <span v-if="inv.created_by_name">· by {{ inv.created_by_name }}</span>
          </div>
        </li>
      </ul>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { invitesApi, type Invite, type InviteStatus } from "../api/invites";
import { apiMessage } from "../api/client";
import { useConfigStore } from "../stores/config";
import { useSessionStore } from "../stores/session";
import { relativeTime } from "../utils/time";
import BaseButton from "../components/BaseButton.vue";
import BaseInput from "../components/BaseInput.vue";

const session = useSessionStore();
const configStore = useConfigStore();

const canInvite = computed(
  () => session.user?.is_admin === true || configStore.config?.members_can_invite === true,
);

const invites = ref<Invite[]>([]);
const loading = ref(false);
const creating = ref(false);
const error = ref("");
const copiedId = ref<string | null>(null);

const email = ref("");
const note = ref("");
const maxUses = ref(1);
const expiresInDays = ref<number | null>(null);

function statusClass(s: InviteStatus): string {
  if (s === "active") return "text-moss";
  if (s === "revoked") return "text-error";
  return "text-ash";
}

async function load() {
  loading.value = true;
  try {
    const res = await invitesApi.list();
    invites.value = res.data.items;
  } catch (e) {
    error.value = apiMessage(e);
  } finally {
    loading.value = false;
  }
}

async function create() {
  creating.value = true;
  error.value = "";
  try {
    const res = await invitesApi.create({
      email: email.value.trim() || undefined,
      note: note.value.trim() || undefined,
      max_uses: maxUses.value || 1,
      expires_in_days: expiresInDays.value ?? undefined,
    });
    invites.value.unshift(res.data);
    email.value = "";
    note.value = "";
    maxUses.value = 1;
    expiresInDays.value = null;
  } catch (e) {
    error.value = apiMessage(e);
  } finally {
    creating.value = false;
  }
}

async function copy(inv: Invite) {
  try {
    await navigator.clipboard.writeText(inv.url);
    copiedId.value = inv.id;
    setTimeout(() => {
      if (copiedId.value === inv.id) copiedId.value = null;
    }, 1500);
  } catch {
    error.value = "Couldn't copy — select the link and copy manually.";
  }
}

async function revoke(inv: Invite) {
  try {
    const res = await invitesApi.revoke(inv.id);
    const i = invites.value.findIndex((x) => x.id === inv.id);
    if (i !== -1) invites.value[i] = res.data;
  } catch (e) {
    error.value = apiMessage(e);
  }
}

onMounted(async () => {
  await configStore.ensure();
  if (canInvite.value) await load();
});
</script>
