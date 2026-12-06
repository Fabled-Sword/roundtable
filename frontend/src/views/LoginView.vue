<template>
  <div class="max-w-md mx-auto mt-16 p-6 bg-iron rounded-lg border border-pewter">
    <h1 class="font-display text-2xl mb-6">Sign in</h1>
    <!-- `username`, not `email`, on the identifier: `email` is the token for a
         contact field, and on a SIGN-IN form the account identifier is
         `username` whatever shape it takes — the type attribute is what says
         it's an address. Paired with a `name`, this is what a password
         manager reads to offer the saved credential. -->
    <form @submit.prevent="onSubmit" class="space-y-4">
      <BaseInput
        v-model="email"
        type="email"
        name="username"
        label="Email"
        autocomplete="username"
        required
      />
      <BaseInput
        v-model="password"
        type="password"
        name="password"
        label="Password"
        autocomplete="current-password"
        required
      />
      <p v-if="error" class="text-error text-xs" role="alert">{{ error }}</p>
      <ResendVerification v-if="unverified" :email="email" />
      <BaseButton type="submit" :disabled="loading">{{ loading ? "Signing in…" : "Sign in" }}</BaseButton>
    </form>
    <template v-if="providers.length">
      <hr class="my-6 border-pewter" />
      <div class="space-y-2">
        <BaseButton
          v-for="p in providers"
          :key="p.slug"
          variant="secondary"
          :href="`/api/auth/oidc/${p.slug}/start`"
          class="block w-full text-center"
        >
          Continue with {{ p.label }}
        </BaseButton>
      </div>
    </template>
    <p class="mt-4 text-vellum text-sm">
      No account?
      <router-link to="/register" class="text-accent hover:underline">Register</router-link>
    </p>
    <p class="mt-2 text-vellum text-sm">
      <router-link to="/password-reset" class="text-accent hover:underline">Forgot password?</router-link>
    </p>
  </div>
  <!-- The one page every visitor sees — where the platform gets its credit. -->
  <p class="max-w-md mx-auto mt-4 text-center text-[11px] text-ash">
    Powered by
    <a
      href="https://github.com/Fabled-Sword/roundtable"
      target="_blank"
      rel="noopener noreferrer"
      class="hover:text-vellum underline decoration-pewter underline-offset-2"
    >Fabled Roundtable</a>
  </p>
</template>

<script setup lang="ts">
import { ref, onMounted } from "vue";
import { useRoute, useRouter } from "vue-router";
import BaseButton from "../components/BaseButton.vue";
import BaseInput from "../components/BaseInput.vue";
import ResendVerification from "../components/ResendVerification.vue";
import { useSessionStore } from "../stores/session";
import { api, ApiError } from "../api/client";

const session = useSessionStore();
const router = useRouter();
const route = useRoute();

// Maps an ?sso_error=<code> (set when an OIDC callback bounces back here) to copy.
function ssoErrorMessage(code: string): string {
  switch (code) {
    case "invite_required":
      return "You need a valid invite to join — open your invite link, or ask the community admin.";
    case "invite_email_mismatch":
      return "That invite is for a different email address.";
    case "email_not_verified":
      return "Your provider account's email isn't verified, so we couldn't sign you in.";
    case "registration_closed":
      return "This community isn't accepting new members right now.";
    default:
      return "Couldn't complete sign-in with that provider. Try again.";
  }
}
const email = ref("");
const password = ref("");
const error = ref<string | null>(null);
/** Sign-in was refused for an unconfirmed email — offer another link. */
const unverified = ref(false);
const loading = ref(false);
const providers = ref<{ slug: string; label: string }[]>([]);

onMounted(async () => {
  const ssoErr = String(route.query.sso_error ?? "");
  if (ssoErr) error.value = ssoErrorMessage(ssoErr);
  try {
    const response = await api.get<{ providers?: { slug: string; label: string }[] }>("/api/config");
    providers.value = response.data.providers ?? [];
  } catch {
    providers.value = [];
  }
});

async function onSubmit() {
  loading.value = true;
  error.value = null;
  unverified.value = false;
  try {
    await session.login(email.value, password.value);
    // A suspended member signs in successfully and is sent to /suspended by the
    // router guard, which reads the suspension the login response carries. This
    // page has no opinion about it.
    router.push("/");
  } catch (e) {
    if (e instanceof ApiError) {
      if (e.status === 401) error.value = "Wrong email or password.";
      else if (e.status === 403) {
        // The only meaning 403 still carries here — a suspension signs in and is
        // routed to /suspended. So this is the member whose link expired or
        // never arrived, and the offer to send another belongs right under it.
        error.value = "Confirm your email before signing in.";
        unverified.value = true;
      }
      else if (e.status === 429) error.value = "Too many attempts. Try again in a moment.";
      else error.value = "Couldn't sign in. Try again shortly.";
    } else error.value = "Couldn't sign in. Try again shortly.";
  } finally {
    loading.value = false;
  }
}

</script>
