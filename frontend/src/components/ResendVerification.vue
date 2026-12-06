<template>
  <!-- The way out of a verification link that never arrived.

       Registration mints exactly one, good for a day, and until this existed
       nothing could mint a second: a link in a spam folder, or a day that ran
       out over a weekend, left the account with no self-serve way in and an
       admin as the only exit.

       Lives on both surfaces where a member meets that state — the notice after
       signing up, and the refusal at sign-in — because which one they are
       looking at depends only on how long ago they registered. -->
  <div class="mt-3 text-sm">
    <p v-if="sent" class="text-vellum" role="status">
      Another link is on its way, if that address still needs one.
    </p>
    <p v-else-if="error" class="text-error text-xs" role="alert">{{ error }}</p>
    <button
      v-if="!sent"
      type="button"
      class="text-accent hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded disabled:opacity-50 disabled:no-underline"
      :disabled="busy"
      @click="send"
    >
      {{ busy ? "Sending…" : "Didn't get it? Send another" }}
    </button>
  </div>
</template>

<script setup lang="ts">
import { ref } from "vue";
import { api, ApiError } from "../api/client";

const props = defineProps<{
  /** The address the link should go to — whatever they just typed. */
  email: string;
}>();

const busy = ref(false);
const sent = ref(false);
const error = ref("");

// Every reset of this kind sends mail, so the server meters it: three an hour
// per address. A refusal is a wait rather than something to press again, and it
// says how long, so render the number instead of a shrug.
function waitMessage(e: unknown): string {
  if (!(e instanceof ApiError) || e.status !== 429) {
    return "Couldn't reach the server. Try again shortly.";
  }
  const seconds = Number((e.body as { retry_after?: number } | undefined)?.retry_after);
  if (!Number.isFinite(seconds) || seconds <= 0) return "Too many requests. Try again later.";
  const minutes = Math.ceil(seconds / 60);
  return `Too many requests. Try again in ${minutes} minute${minutes === 1 ? "" : "s"}.`;
}

async function send() {
  if (busy.value || !props.email.trim()) return;
  busy.value = true;
  error.value = "";
  try {
    await api.post("/api/auth/verify-email/resend", { email: props.email.trim() });
    // The server answers the same way for an address with no account and one
    // that just got a link — so this can only report that the ask went through.
    sent.value = true;
  } catch (e) {
    error.value = waitMessage(e);
  } finally {
    busy.value = false;
  }
}
</script>
