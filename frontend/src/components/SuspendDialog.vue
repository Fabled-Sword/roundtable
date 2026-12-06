<template>
  <BaseModal label="Suspend member" :title="`Suspend ${displayName}`" size="sm" @close="emit('close')">
    <form class="p-4 space-y-3" @submit.prevent="submit">
      <div>
        <label class="text-vellum text-xs" for="suspend-reason">Reason (shown to the member)</label>
        <textarea
          id="suspend-reason"
          v-model="reason"
          rows="3"
          maxlength="1000"
          placeholder="Why is this account being suspended?"
          class="mt-1 w-full px-2 py-1 rounded-md bg-obsidian border border-pewter text-parchment text-sm placeholder-ash focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        ></textarea>
      </div>
      <div>
        <label class="text-vellum text-xs" for="suspend-duration">Duration</label>
        <select
          id="suspend-duration"
          v-model="duration"
          class="mt-1 w-full px-2 py-1 rounded-md bg-obsidian border border-pewter text-parchment text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        >
          <option :value="0">Indefinite</option>
          <option :value="1">1 day</option>
          <option :value="7">7 days</option>
          <option :value="30">30 days</option>
        </select>
      </div>
      <!-- A suspension should answer something, and when it does not, the
           moderator making it should be the first person told. The record is
           allowed to be uncited — it is just never
           allowed to be quietly uncited. -->
      <p v-if="reportId" class="text-ash text-xs">
        This will cite the report you opened it from, and resolve that report.
      </p>
      <p v-else class="text-vellum text-xs">
        No report is cited. Suspensions raised from a report are easier to review and
        to appeal — this one will be marked as citing none.
      </p>
      <p v-if="error" class="text-error text-xs" role="alert">{{ error }}</p>
      <div class="flex justify-end gap-3 items-center">
        <button type="button" class="text-ash text-xs hover:text-vellum" @click="emit('close')">Cancel</button>
        <BaseButton type="submit" :disabled="!reason.trim() || submitting">
          {{ submitting ? "Suspending…" : "Suspend" }}
        </BaseButton>
      </div>
    </form>
  </BaseModal>
</template>

<script setup lang="ts">
import { ref } from "vue";
import { adminApi } from "../api/admin";
import { apiDetail } from "../api/client";
import BaseButton from "./BaseButton.vue";
import BaseModal from "./BaseModal.vue";

const props = defineProps<{
  userId: string;
  displayName: string;
  /** The report this suspension answers, when it was opened from one. */
  reportId?: string | null;
}>();
const emit = defineEmits<{ close: []; suspended: [] }>();

const reason = ref("");
const duration = ref(0);
const submitting = ref(false);
const error = ref("");

async function submit() {
  if (!reason.value.trim() || submitting.value) return;
  submitting.value = true;
  error.value = "";
  try {
    await adminApi.suspend(
      props.userId,
      reason.value.trim(),
      duration.value || undefined,
      props.reportId ?? null,
    );
    emit("suspended");
    emit("close");
  } catch (e) {
    // The server refuses a citation about somebody else's content. Saying so
    // beats a generic retry prompt, because retrying is not the fix.
    error.value =
      apiDetail(e) === "report_not_about_user"
        ? "That report is about somebody else’s content."
        : "Couldn’t suspend. Try again.";
  } finally {
    submitting.value = false;
  }
}
</script>
