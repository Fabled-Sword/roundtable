<template>
  <div class="max-w-md mx-auto mt-16 p-6 bg-iron rounded-lg border border-pewter">
    <h1 class="font-display text-2xl mb-6">Reset password</h1>
    <form v-if="!submitted" @submit.prevent="onSubmit" class="space-y-4">
      <BaseInput
        v-model="email"
        type="email"
        name="username"
        label="Email"
        autocomplete="username"
        required
      />
      <BaseButton type="submit" :disabled="loading">{{ loading ? "Sending…" : "Send reset link" }}</BaseButton>
    </form>
    <p v-else class="text-vellum" role="status">
      If that email exists, a reset link has been sent.
      <router-link to="/login" class="text-accent hover:underline">Back to sign in</router-link>.
    </p>
  </div>
</template>

<script setup lang="ts">
import { ref } from "vue";
import BaseButton from "../components/BaseButton.vue";
import BaseInput from "../components/BaseInput.vue";
import { api } from "../api/client";

const email = ref("");
const loading = ref(false);
const submitted = ref(false);

async function onSubmit() {
  loading.value = true;
  try {
    await api.post("/api/auth/password-reset/request", { email: email.value });
  } finally {
    // Always show the same neutral confirmation — never reveal whether the email exists.
    loading.value = false;
    submitted.value = true;
  }
}
</script>
