<template>
  <!-- Vouching for a post. Deliberately a small, honest form: the reason is
       optional, but it is the thing that makes the highlight readable as a
       judgment rather than an algorithm, so it gets the focus. -->
  <BaseModal label="Highlight this" size="md" @close="close">
    <template #header>
      <h2 class="font-display text-lg text-parchment">Highlight this</h2>
    </template>

    <div class="px-4 py-3 space-y-3">
      <p class="text-vellum text-sm">
        This goes into the catch-up view for everyone it already reaches — members of
        {{ audience }} who haven’t muted it. It comes down on its own after a week.
      </p>

      <div>
        <label for="highlight-reason" class="block text-vellum text-xs uppercase tracking-wide mb-1">
          Why <span class="text-ash normal-case">(optional, shown on the card)</span>
        </label>
        <input
          id="highlight-reason"
          ref="reasonInput"
          v-model="reason"
          type="text"
          :maxlength="REASON_MAX"
          placeholder="Worth a read if you missed it"
          class="w-full px-3 py-2 rounded-md bg-obsidian border-hairline text-parchment text-sm placeholder-ash focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          @keydown.enter.prevent="submit"
        />
      </div>

      <p v-if="error" class="text-error text-sm" role="alert">{{ error }}</p>
    </div>

    <div class="px-4 py-3 border-t-hairline flex justify-end gap-2">
      <BaseButton variant="ghost" type="button" @click="close">Cancel</BaseButton>
      <BaseButton type="button" :disabled="saving" @click="submit">
        {{ saving ? "Highlighting…" : "Highlight" }}
      </BaseButton>
    </div>
  </BaseModal>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from "vue";
import { ApiError } from "../api/client";
import { highlightsApi, type Highlight } from "../api/highlights";
import type { Post } from "../api/posts";
import BaseButton from "./BaseButton.vue";
import BaseModal from "./BaseModal.vue";

// Mirrors highlights/service.py REASON_MAX.
const REASON_MAX = 200;

const props = defineProps<{ post: Post }>();
const emit = defineEmits<{ close: []; highlighted: [highlight: Highlight] }>();

const reason = ref("");
const saving = ref(false);
const error = ref("");
const reasonInput = ref<HTMLInputElement | null>(null);

const audience = computed(() => props.post.group?.name ?? "the community");

function close() {
  emit("close");
}

onMounted(async () => {
  await nextTick();
  reasonInput.value?.focus();
});

async function submit() {
  if (saving.value) return;
  saving.value = true;
  error.value = "";
  try {
    const res = await highlightsApi.create(props.post.id, reason.value.trim() || undefined);
    emit("highlighted", res.data);
    emit("close");
  } catch (e) {
    // The cap is the one failure worth explaining — it's a deliberate limit,
    // not a fault, and "try again" would be the wrong advice.
    const code = e instanceof ApiError ? (e.body as { error?: string } | null)?.error : undefined;
    if (code === "highlight_cap_reached") {
      error.value = "There are already as many highlights up as the community allows. Take one down first.";
    } else if (code === "already_highlighted") {
      error.value = "This one is already highlighted.";
    } else {
      error.value = "Couldn’t highlight that. Try again.";
    }
  } finally {
    saving.value = false;
  }
}
</script>
