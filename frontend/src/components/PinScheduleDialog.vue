<template>
  <BaseModal label="Pin options" :title="`Pin ${noun}`" size="sm" @close="emit('close')">
    <form class="p-4 space-y-3" @submit.prevent="submit">
      <div>
        <label class="text-vellum text-xs" for="pin-start">Starts</label>
        <select
          id="pin-start"
          v-model="startMode"
          class="mt-1 w-full px-2 py-1 rounded-md bg-obsidian border border-pewter text-parchment text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        >
          <option value="now">Right away</option>
          <option value="schedule">Schedule for…</option>
        </select>
        <input
          v-if="startMode === 'schedule'"
          v-model="startAt"
          type="datetime-local"
          class="mt-2 w-full px-2 py-1 rounded-md bg-obsidian border border-pewter text-parchment text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        />
      </div>
      <div>
        <label class="text-vellum text-xs" for="pin-expiry">Expires</label>
        <select
          id="pin-expiry"
          v-model="expiryMode"
          class="mt-1 w-full px-2 py-1 rounded-md bg-obsidian border border-pewter text-parchment text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        >
          <option value="never">Never</option>
          <option value="1">After 1 day</option>
          <option value="7">After 7 days</option>
          <option value="30">After 30 days</option>
          <option value="custom">On a date…</option>
        </select>
        <input
          v-if="expiryMode === 'custom'"
          v-model="expiryAt"
          type="datetime-local"
          class="mt-2 w-full px-2 py-1 rounded-md bg-obsidian border border-pewter text-parchment text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        />
      </div>
      <p v-if="error" class="text-error text-xs" role="alert">{{ error }}</p>
      <div class="flex justify-end gap-3 items-center">
        <button type="button" class="text-ash text-xs hover:text-vellum" @click="emit('close')">Cancel</button>
        <BaseButton type="submit" :disabled="!!error || submitting">Pin</BaseButton>
      </div>
    </form>
  </BaseModal>
</template>

<script setup lang="ts">
import { computed, ref } from "vue";
import type { PinWindow } from "../api/pins";
import BaseButton from "./BaseButton.vue";
import BaseModal from "./BaseModal.vue";

const props = defineProps<{ noun?: string; submitting?: boolean }>();
const emit = defineEmits<{ close: []; confirm: [window: PinWindow] }>();
const noun = computed(() => props.noun ?? "message");

const startMode = ref<"now" | "schedule">("now");
const startAt = ref("");
const expiryMode = ref<"never" | "1" | "7" | "30" | "custom">("never");
const expiryAt = ref("");

// Resolved window (ISO/UTC). null = no constraint. Returns the error string when
// the inputs don't yet form a valid window so the button can stay disabled.
const resolved = computed<{ window: PinWindow } | { error: string }>(() => {
  let starts: Date | null = null;
  if (startMode.value === "schedule") {
    if (!startAt.value) return { error: "Pick a start date." };
    starts = new Date(startAt.value);
    if (isNaN(starts.getTime())) return { error: "Start date is invalid." };
  }
  const base = starts ?? new Date();
  let expires: Date | null = null;
  if (expiryMode.value === "custom") {
    if (!expiryAt.value) return { error: "Pick an expiry date." };
    expires = new Date(expiryAt.value);
    if (isNaN(expires.getTime())) return { error: "Expiry date is invalid." };
  } else if (expiryMode.value !== "never") {
    expires = new Date(base.getTime() + Number(expiryMode.value) * 86400_000);
  }
  if (expires && expires.getTime() <= base.getTime()) {
    return { error: "Expiry must be after the start." };
  }
  return {
    window: {
      starts_at: starts ? starts.toISOString() : null,
      expires_at: expires ? expires.toISOString() : null,
    },
  };
});

const error = computed(() => ("error" in resolved.value ? resolved.value.error : ""));

function submit() {
  if (props.submitting || "error" in resolved.value) return;
  emit("confirm", resolved.value.window);
}
</script>
