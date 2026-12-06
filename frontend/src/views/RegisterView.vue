<template>
  <div class="max-w-md mx-auto mt-16 p-6 bg-iron rounded-lg border border-pewter">
    <h1 class="font-display text-2xl mb-6">Create an account</h1>

    <!-- One-tap into the native app (invited users on Android). The web form
         below stays as the fallback if the app isn't installed. -->
    <div v-if="showOpenInApp" class="mb-6 space-y-2">
      <a
        :href="appInviteUrl"
        class="block w-full text-center px-4 py-2 rounded-md font-body text-sm font-medium text-oncolor bg-accent hover:opacity-90 transition-opacity focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
      >
        Open invite in the app
      </a>
      <p class="text-ash text-xs text-center">
        Have the Roundtable app? Open your invite there — otherwise, continue below.
      </p>
    </div>

    <!-- Registration closed -->
    <div v-if="gate === 'closed'" class="text-vellum text-sm space-y-4">
      <p>Registration is currently closed on this instance.</p>
      <p><router-link to="/login" class="text-accent hover:underline">Back to sign in</router-link></p>
    </div>

    <!-- Invite-only, but no valid invite -->
    <div v-else-if="gate === 'need-invite'" class="text-vellum text-sm space-y-4">
      <p>This community is invite-only. You need a valid invite link to join.</p>
      <p v-if="invalidInvite" class="text-error text-xs">That invite link is invalid, used up, or expired.</p>
      <p><router-link to="/login" class="text-accent hover:underline">Back to sign in</router-link></p>
    </div>

    <form v-else-if="!submitted" @submit.prevent="onSubmit" class="space-y-4">
      <p v-if="isBootstrap" class="text-vellum text-xs bg-slate/40 border border-accent rounded px-3 py-2">
        This is the first account on this instance — it will be granted admin.
      </p>
      <p v-else-if="inviteNote" class="text-vellum text-xs bg-slate/40 border border-pewter rounded px-3 py-2">
        Invited{{ inviteNote === true ? "" : `: ${inviteNote}` }}
      </p>
      <BaseInput
        v-model="display_name"
        name="display-name"
        label="Display name"
        autocomplete="nickname"
        required
      />
      <div>
        <BaseInput
          :model-value="handle"
          @update:model-value="onHandleType"
          label="Handle"
          autocomplete="off"
          :error="handleError || undefined"
          required
        />
        <p class="mt-1 text-ash text-xs">
          Your account's public ID:
          <span class="text-vellum font-medium">@{{ handle || "…" }}</span> — how others
          <span class="text-vellum">@mention</span> you. 2–20 chars: letters, numbers,
          <code>-</code> or <code>_</code>. Edit it if you'd like; you can request a
          change later (an admin approves it).
        </p>
      </div>
      <!-- `username` here too: the email IS the account identifier, so this is
           the field a manager must pair with the password it's about to offer
           to generate and save. -->
      <BaseInput
        v-model="email"
        type="email"
        name="username"
        label="Email"
        autocomplete="username"
        :disabled="emailLocked"
        required
      />
      <BaseInput
        v-model="password"
        type="password"
        name="new-password"
        label="Password"
        autocomplete="new-password"
        required
      />
      <p class="text-ash text-xs">Use at least 12 characters.</p>
      <p v-if="error" class="text-error text-xs" role="alert">{{ error }}</p>
      <BaseButton type="submit" :disabled="loading">{{ loading ? "Creating…" : "Create account" }}</BaseButton>
    </form>

    <div v-else class="text-vellum">
      <p v-if="needsVerification">Account created. Check your email for a confirmation link.</p>
      <p v-else>Account created — you can sign in now.</p>
      <ResendVerification v-if="needsVerification" :email="email" />
      <p class="mt-4 text-sm">
        <router-link to="/login" class="text-accent hover:underline">
          {{ needsVerification ? "Back to sign in" : "Go to sign in" }}
        </router-link>
      </p>
    </div>

    <!-- SSO sign-up: same providers as sign-in, carrying the invite token so an
         invited member can provision straight through SSO. -->
    <template v-if="providers.length && !submitted && gate === ''">
      <hr class="my-6 border-pewter" />
      <p class="text-ash text-xs mb-2">Or sign up with</p>
      <div class="space-y-2">
        <BaseButton
          v-for="p in providers"
          :key="p.slug"
          variant="secondary"
          :href="ssoUrl(p.slug)"
          class="block w-full text-center"
        >
          Continue with {{ p.label }}
        </BaseButton>
      </div>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useRoute } from "vue-router";
import BaseButton from "../components/BaseButton.vue";
import BaseInput from "../components/BaseInput.vue";
import ResendVerification from "../components/ResendVerification.vue";
import { api, ApiError } from "../api/client";
import { invitesApi } from "../api/invites";
import { isAndroid } from "../composables/useNativeApp";
import { useConfigStore } from "../stores/config";
import { slugifyHandle as slugify } from "../utils/handle";

const route = useRoute();
const configStore = useConfigStore();

const display_name = ref("");
const handle = ref("");
// The handle tracks the display name until the user edits it themselves.
const handleEdited = ref(false);
const handleError = ref("");
watch(display_name, (v) => {
  if (!handleEdited.value) handle.value = slugify(v);
});
function onHandleType(v: string) {
  handleEdited.value = true;
  handle.value = slugify(v);
  handleError.value = "";
}

const email = ref("");
const password = ref("");
const error = ref<string | null>(null);
const loading = ref(false);
const submitted = ref(false);
const needsVerification = ref(true);

// gate: "" = show form (open or valid invite); "closed"; "need-invite".
const gate = ref<"" | "closed" | "need-invite">("");
const isBootstrap = ref(false);
const invalidInvite = ref(false);
const emailLocked = ref(false);
const inviteNote = ref<string | true | null>(null);
const inviteToken = ref<string>("");
const providers = ref<{ slug: string; label: string }[]>([]);

// One-tap into the native app: the custom-scheme link carries this instance's URL
// and the invite token, so the app self-configures and drops the user on the Join
// screen. https invite links can't auto-open the app (multi-instance → no App
// Links verification), so this button is how an installed app gets launched.
// Android-only for now (the only native client); iOS falls back to the web form.
const onAndroid = isAndroid();
const appInviteUrl = computed(
  () =>
    `roundtable://invite?server=${encodeURIComponent(location.origin)}` +
    `&token=${encodeURIComponent(inviteToken.value)}`,
);
const showOpenInApp = computed(
  () => onAndroid && !!inviteToken.value && gate.value === "" && !submitted.value,
);

// Carry the invite through the OIDC redirect so an invited user can provision
// their account straight through SSO (no separate native registration first).
function ssoUrl(slug: string): string {
  const q = inviteToken.value ? `?invite=${encodeURIComponent(inviteToken.value)}` : "";
  return `/api/auth/oidc/${slug}/start${q}`;
}

async function onSubmit() {
  loading.value = true;
  error.value = null;
  handleError.value = "";
  try {
    const res = await api.post<{ email_verified: boolean }>("/api/auth/register", {
      email: email.value,
      password: password.value,
      display_name: display_name.value,
      handle: handle.value || undefined,
      invite: inviteToken.value || undefined,
    });
    needsVerification.value = !res.data.email_verified;
    submitted.value = true;
  } catch (e) {
    if (e instanceof ApiError) {
      const code =
        e.body && typeof e.body === "object" && "error" in e.body
          ? String((e.body as { error: unknown }).error)
          : "";
      if (code === "handle_taken")
        handleError.value = `@${handle.value} is already taken — pick a different handle.`;
      else if (code === "invalid_handle")
        handleError.value = "2–20 characters, using letters, numbers, - or _.";
      else if (e.status === 409) error.value = "That email is already registered.";
      else if (code === "invite_required") error.value = "A valid invite is required.";
      else if (code === "invite_email_mismatch")
        error.value = "This invite is for a different email address.";
      else if (code === "registration_closed") error.value = "Registration is closed.";
      else if (e.status === 400) error.value = "Check the form — something doesn't look right.";
      else if (e.status === 429) error.value = "Too many sign-ups from this address. Try later.";
      else error.value = "Couldn't create account. Try again shortly.";
    } else error.value = "Couldn't create account. Try again shortly.";
  } finally {
    loading.value = false;
  }
}

onMounted(async () => {
  inviteToken.value = String(route.query.invite ?? "");
  const cfg = await configStore.ensure();
  providers.value = cfg?.providers ?? [];
  const mode = cfg?.registration_mode ?? "open";

  // First account ever: always allowed (becomes admin), no invite needed.
  if (cfg?.bootstrap) {
    isBootstrap.value = true;
    return;
  }

  if (mode === "closed") {
    gate.value = "closed";
    return;
  }
  if (mode === "open") {
    return; // open form; invite token (if any) is still passed through harmlessly
  }

  // invite-only: require a valid token.
  if (!inviteToken.value) {
    gate.value = "need-invite";
    return;
  }
  const res = await invitesApi.validate(inviteToken.value);
  if (!res.data.valid) {
    gate.value = "need-invite";
    invalidInvite.value = true;
    return;
  }
  if (res.data.email) {
    email.value = res.data.email;
    emailLocked.value = true;
  }
  inviteNote.value = res.data.note ?? true;
});
</script>
