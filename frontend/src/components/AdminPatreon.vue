<template>
  <div v-if="state?.provider_slug" class="border-t border-pewter pt-4 space-y-3">
    <div class="flex items-center justify-between gap-2">
      <h2 class="text-parchment text-sm font-medium">Patreon tiers</h2>
      <span v-if="state.campaign" class="text-[10px] uppercase tracking-wide text-moss">connected</span>
    </div>
    <p class="text-ash text-xs">
      Each tier can let its patrons into a space and give them a role. Checked every hour; a lapsed pledge takes them
      away again.
    </p>

    <p v-if="notice" class="text-xs" :class="noticeOk ? 'text-moss' : 'text-error'" role="status">{{ notice }}</p>

    <!-- Not connected: one button, through the Patreon sign-in's own client. -->
    <div
      v-if="!state.campaign"
      class="flex items-center justify-between gap-3 px-3 py-2 rounded-md border border-pewter bg-iron"
    >
      <span class="text-vellum text-sm">Connect the campaign you own on Patreon</span>
      <BaseButton :href="connectUrl" class="shrink-0">Connect</BaseButton>
    </div>

    <template v-else>
      <div class="flex items-center justify-between gap-3 px-3 py-2 rounded-md border border-pewter bg-iron">
        <div class="min-w-0">
          <p class="text-parchment text-sm truncate">{{ state.campaign.name }}</p>
          <p class="text-ash text-[11px]">
            <template v-if="state.campaign.patron_count !== null">
              {{ state.campaign.patron_count }} patrons · {{ state.campaign.linked_count }} signed in here ·
            </template>
            {{ state.campaign.last_synced_at ? `checked ${relativeTime(state.campaign.last_synced_at)}` : "not checked yet" }}
          </p>
        </div>
        <div class="flex items-center gap-2 shrink-0">
          <BaseButton type="button" variant="secondary" :disabled="busy" @click="syncNow">
            {{ busy ? "Checking…" : "Check now" }}
          </BaseButton>
          <BaseButton type="button" variant="ghost" :disabled="busy" @click="disconnect">Disconnect</BaseButton>
        </div>
      </div>
      <p v-if="state.campaign.last_error" class="text-error text-xs" role="alert">
        Last check failed: {{ state.campaign.last_error }}. Nobody's access changed.
      </p>

      <p v-if="state.tiers.length === 0" class="text-ash text-xs italic">This campaign has no tiers yet.</p>
      <ul class="space-y-2">
        <li
          v-for="t in state.tiers"
          :key="t.tier_id"
          class="flex flex-wrap items-center justify-between gap-2 px-3 py-2 rounded-md border border-pewter bg-iron"
        >
          <span class="text-vellum text-sm min-w-0 truncate">
            {{ t.title }} <span class="text-ash text-xs">{{ price(t.amount_cents) }}</span>
          </span>
          <div class="flex items-center gap-2">
            <select
              :value="t.group_id ?? ''"
              :aria-label="`Space for ${t.title}`"
              class="bg-obsidian border border-pewter rounded px-2 py-1 text-xs text-vellum focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              @change="map(t, 'group_id', $event)"
            >
              <option value="">No space</option>
              <option v-for="s in state.spaces" :key="s.id" :value="s.id">{{ s.name }}</option>
            </select>
            <select
              :value="t.role_id ?? ''"
              :aria-label="`Role for ${t.title}`"
              class="bg-obsidian border border-pewter rounded px-2 py-1 text-xs text-vellum focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              @change="map(t, 'role_id', $event)"
            >
              <option value="">No role</option>
              <option v-for="r in state.roles" :key="r.id" :value="r.id">{{ r.name }}</option>
            </select>
          </div>
        </li>
      </ul>
      <p v-if="state.tiers.length" class="text-ash text-[11px]">Changes apply at the next check, or press Check now.</p>
    </template>
  </div>
</template>

<script setup lang="ts">
/**
 * Admin → Settings → Patreon tiers. Shown once a Patreon sign-in provider
 * exists, because connecting the campaign goes through that provider's client
 * and its already-registered callback URL.
 *
 * Patreon stays where people pay. This card only decides what each tier means
 * here: a space, a role, or both. The server checks Patreon hourly, and right
 * after a patron signs in (patreon/sync.py).
 */
import { computed, onMounted, ref } from "vue";
import { useRoute } from "vue-router";
import { adminApi, type PatreonState, type PatreonTierMap } from "../api/admin";
import { apiMessage } from "../api/client";
import { relativeTime } from "../utils/time";
import BaseButton from "./BaseButton.vue";

const route = useRoute();
const state = ref<PatreonState | null>(null);
const busy = ref(false);
const notice = ref<string | null>(null);
const noticeOk = ref(true);

const connectUrl = computed(() => `/api/auth/oidc/${state.value?.provider_slug}/start?campaign=1`);

// What came back from connecting on Patreon (auth/oidc.py `_connect_campaign`).
const CONNECT_ERRORS: Record<string, string> = {
  forbidden: "Only an admin can connect the campaign.",
  connect_failed: "Patreon didn't complete the connection. Try again, signed in to Patreon as the campaign's owner.",
};

function say(text: string, ok: boolean) {
  notice.value = text;
  noticeOk.value = ok;
}

function price(cents: number): string {
  return cents ? `$${(cents / 100).toFixed(2)}` : "free";
}

async function load() {
  try {
    state.value = (await adminApi.patreon()).data;
  } catch (err) {
    say(apiMessage(err, "Couldn't load the Patreon settings."), false);
  }
}

async function map(tier: PatreonTierMap, field: "group_id" | "role_id", event: Event) {
  const value = (event.target as HTMLSelectElement).value || null;
  try {
    Object.assign(tier, (await adminApi.mapPatreonTier(tier.tier_id, { [field]: value })).data);
  } catch (err) {
    say(apiMessage(err, "Couldn't save that tier."), false);
    await load();
  }
}

async function syncNow() {
  busy.value = true;
  try {
    const next = (await adminApi.syncPatreon()).data;
    state.value = next;
    if (!next.campaign?.last_error) say("Checked with Patreon.", true);
    else notice.value = null;
  } catch (err) {
    say(apiMessage(err, "Couldn't check with Patreon."), false);
  } finally {
    busy.value = false;
  }
}

async function disconnect() {
  if (!confirm("Stop checking Patreon? Everyone keeps the spaces and roles they have now.")) return;
  busy.value = true;
  try {
    state.value = (await adminApi.disconnectPatreon()).data;
    say("Disconnected. Nobody's access changed.", true);
  } catch (err) {
    say(apiMessage(err, "Couldn't disconnect."), false);
  } finally {
    busy.value = false;
  }
}

onMounted(async () => {
  if (route.query.patreon === "connected") say("Campaign connected. Map each tier below.", true);
  const error = route.query.patreon_error;
  if (typeof error === "string") say(CONNECT_ERRORS[error] ?? "Patreon didn't complete the connection.", false);
  await load();
});
</script>
