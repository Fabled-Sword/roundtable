<template>
  <div class="max-w-md mx-auto mt-16 p-6 bg-iron rounded-lg border border-pewter">
    <h1 class="font-display text-2xl mb-6">Confirm email</h1>
    <p v-if="state === 'pending'" class="text-vellum" role="status">Confirming…</p>
    <p v-else-if="state === 'ok'" class="text-vellum" role="status">
      Email confirmed.
      <router-link to="/login" class="text-accent hover:underline">Sign in</router-link>.
    </p>
    <p v-else class="text-error" role="alert">This confirmation link is invalid or expired.</p>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from "vue";
import { useRoute } from "vue-router";
import { api } from "../api/client";

const route = useRoute();
const state = ref<"pending" | "ok" | "fail">("pending");

onMounted(async () => {
  const token = route.query.token as string | undefined;
  if (!token) {
    state.value = "fail";
    return;
  }
  try {
    await api.post("/api/auth/verify-email", { token });
    state.value = "ok";
  } catch {
    state.value = "fail";
  }
});
</script>
