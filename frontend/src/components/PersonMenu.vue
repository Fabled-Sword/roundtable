<template>
  <!-- What you can do about a PERSON, opened from their face in a
       conversation: message them, see their profile, report them, or take
       back a report you filed. A DM is the way this product reaches one
       person, so starting one is a tap from wherever they spoke.

       Deliberately NOT a moderation menu. Suspending somebody stays on the
       profile, where reaching it takes intent; a mis-tap here would carry
       consequences. -->
  <div
    class="py-1"
    role="menu"
    :aria-label="`Actions for ${user.display_name}`"
  >
    <div class="px-3 py-1.5 border-b border-pewter">
      <p class="text-vellum font-semibold truncate">{{ user.display_name }}</p>
      <p v-if="user.handle" class="text-ash text-xs truncate">@{{ user.handle }}</p>
    </div>

    <MenuItem
      v-if="!isSelf"
      :disabled="opening"
      @click="message"
    >
      {{ opening ? "Opening…" : "Message" }}
    </MenuItem>

    <MenuItem @click="viewProfile">
      {{ isSelf ? "Your profile" : "View profile" }}
    </MenuItem>

    <!-- Last on purpose: this row only appears once the server has said whether
         a report of ours is already open, and arriving last means it cannot
         shove the other items out from under the pointer. -->
    <template v-if="!isSelf && messageId && reportKnown">
      <MenuItem
        v-if="myReportId"
        :disabled="cancelling"
        @click="cancelReport"
      >
        {{ cancelling ? "Cancelling…" : "Cancel my report" }}
      </MenuItem>
      <MenuItem
        v-else
        @click="emit('report')"
      >
        Report message
      </MenuItem>
    </template>

    <p v-if="error || dmError" class="px-3 py-1.5 text-error text-xs" role="alert">{{ error || dmError }}</p>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { useOpenDm } from "../composables/useOpenDm";
import { ApiError } from "../api/client";
import { reportsApi } from "../api/reports";
import { useSessionStore } from "../stores/session";
import MenuItem from "./MenuItem.vue";

const props = defineProps<{
  user: { id: string; display_name: string; handle?: string | null };
  // The message this menu was opened from, when there is one. Reporting is
  // about a thing somebody said, so it is offered only where such a thing is in
  // hand — from a roster or a reactor list there is nothing to report.
  messageId?: string | null;
}>();

const emit = defineEmits<{ close: []; report: [] }>();

const router = useRouter();
const session = useSessionStore();
const isSelf = props.user.id === session.user?.id;

// Its own error ref, kept apart from `error` below: withdrawing a report
// fails for its own reasons and says so in its own words.
const { openDm, opening, error: dmError } = useOpenDm();
const cancelling = ref(false);
const error = ref("");
const reportKnown = ref(false);
const myReportId = ref<string | null>(null);

onMounted(async () => {
  if (isSelf || !props.messageId) return;
  try {
    const res = await reportsApi.mine("message", props.messageId);
    myReportId.value = res.data.report?.id ?? null;
  } catch {
    // Fall through to offering "Report": the worst case is a duplicate filing,
    // which the server dedupes to the report already open.
    myReportId.value = null;
  }
  reportKnown.value = true;
});

// Find-or-create, shared with the voice roster, the member rail and the profile
// — the server returns the existing two-person room when there is one, so this
// never strands somebody with a second empty thread.
function message() {
  return openDm(props.user.id, () => emit("close"));
}

function viewProfile() {
  emit("close");
  router.push(isSelf ? "/profile" : `/u/${props.user.handle}`);
}

async function cancelReport() {
  if (!myReportId.value) return;
  cancelling.value = true;
  error.value = "";
  try {
    await reportsApi.withdraw(myReportId.value);
    emit("close");
  } catch (e: unknown) {
    // 409 means a moderator already ruled on it — that record is not ours to
    // erase, and saying so is more use than "something went wrong".
    error.value =
      e instanceof ApiError && e.status === 409
        ? "A moderator has already reviewed this report."
        : "Couldn't cancel that report.";
  } finally {
    cancelling.value = false;
  }
}
</script>
