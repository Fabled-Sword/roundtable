<template>
  <div class="max-w-md mx-auto mt-16 p-6 bg-iron rounded-lg border border-pewter">
    <h1 class="font-display text-2xl mb-6">Set new password</h1>

    <p v-if="checking" class="text-ash text-sm" role="status">Checking your link…</p>

    <!-- The link is resolved BEFORE the form is offered, so an expired link
         is reported before you type a password, not after. -->
    <template v-else-if="deadLink">
      <p class="text-error text-sm mb-3" role="alert">
        This reset link is invalid or has expired.
      </p>
      <p class="text-vellum text-sm">
        <router-link to="/password-reset" class="text-accent hover:underline">Request a new one</router-link>.
      </p>
    </template>

    <form v-else-if="!submitted" @submit.prevent="onSubmit" class="space-y-4">
      <p v-if="email" class="text-vellum text-sm">
        Setting a new password for <span class="text-parchment font-medium">{{ email }}</span>.
      </p>
      <!-- The account this password belongs to, stated in the form itself.
           Password managers read a form, not a page: without a username field
           they file the new password as a brand-new entry instead of updating
           the one you already have. `hidden` rather than removed, because the
           value has to be IN the form to be read at all. -->
      <input
        type="text"
        name="username"
        autocomplete="username"
        :value="email"
        readonly
        hidden
      />
      <BaseInput
        v-model="newPassword"
        type="password"
        name="new-password"
        label="New password"
        autocomplete="new-password"
        required
      />
      <p class="text-ash text-xs">Use at least 12 characters.</p>
      <p v-if="error" class="text-error text-xs" role="alert">{{ error }}</p>
      <BaseButton type="submit" :disabled="loading">{{ loading ? "Saving…" : "Set password" }}</BaseButton>
    </form>

    <p v-else class="text-vellum" role="status">
      Password set.
      <router-link to="/login" class="text-accent hover:underline">Sign in</router-link>.
    </p>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useRoute } from "vue-router";
import BaseButton from "../components/BaseButton.vue";
import BaseInput from "../components/BaseInput.vue";
import { api, ApiError } from "../api/client";

const route = useRoute();
const newPassword = ref("");
const email = ref("");
const error = ref<string | null>(null);
const loading = ref(false);
const checking = ref(true);
const deadLink = ref(false);
const submitted = ref(false);

function token(): string {
  return (route.query.token as string | undefined) ?? "";
}

onMounted(async () => {
  if (!token()) {
    deadLink.value = true;
    checking.value = false;
    return;
  }
  try {
    const response = await api.get<{ email: string }>(
      `/api/auth/password-reset/token?token=${encodeURIComponent(token())}`
    );
    email.value = response.data.email;
  } catch (e) {
    // A 400 is a dead link and worth saying so. Anything else is our side
    // failing, and refusing the form over it would strand a valid link — the
    // form still works without the username hint.
    if (e instanceof ApiError && e.status === 400) deadLink.value = true;
  } finally {
    checking.value = false;
  }
});

async function onSubmit() {
  loading.value = true;
  error.value = null;
  try {
    await api.post("/api/auth/password-reset/confirm", {
      token: token(),
      new_password: newPassword.value,
    });
    submitted.value = true;
  } catch (e) {
    if (e instanceof ApiError && e.status === 400)
      error.value = "Link is invalid or expired, or password too short.";
    else error.value = "Couldn't reset password.";
  } finally {
    loading.value = false;
  }
}
</script>
