<template>
  <BaseModal label="Report content" title="Report content" size="sm" @close="emit('close')">
    <div class="p-4">
      <p v-if="done" class="text-moss text-sm">Thanks — a moderator will review this.</p>
      <form v-else class="space-y-3" @submit.prevent="submit">
        <fieldset class="space-y-1.5">
          <legend class="text-vellum text-xs mb-1">Why are you reporting this?</legend>
          <label v-for="c in REPORT_CATEGORIES" :key="c.value" class="flex items-center gap-2 text-parchment text-sm">
            <input v-model="category" type="radio" name="report-category" :value="c.value" class="accent-accent" />
            {{ c.label }}
          </label>
        </fieldset>
        <label v-if="rules.items.length" class="block">
          <span class="block text-vellum text-xs mb-1">Which rule does it break? (optional)</span>
          <select
            v-model="ruleId"
            class="w-full px-2 py-1 rounded-md bg-obsidian border border-pewter text-parchment text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          >
            <option value="">No specific rule</option>
            <option v-for="r in rules.items" :key="r.id" :value="r.id">{{ r.title }}</option>
          </select>
        </label>
        <textarea
          v-model="note"
          rows="2"
          maxlength="1000"
          placeholder="Add a note (optional)"
          class="w-full px-2 py-1 rounded-md bg-obsidian border border-pewter text-parchment text-sm placeholder-ash focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        ></textarea>
        <p v-if="error" class="text-error text-xs" role="alert">{{ error }}</p>
        <div class="flex justify-end gap-3 items-center">
          <button type="button" class="text-ash text-xs hover:text-vellum" @click="emit('close')">Cancel</button>
          <BaseButton type="submit" :disabled="!category || submitting">{{ submitting ? "Sending…" : "Submit report" }}</BaseButton>
        </div>
      </form>
    </div>
  </BaseModal>
</template>

<script setup lang="ts">
import { onMounted, ref } from "vue";
import { REPORT_CATEGORIES, reportsApi, type ReportCategory } from "../api/reports";
import type { ContentTargetType } from "../api/history";
import { useRulesStore } from "../stores/rules";
import BaseButton from "./BaseButton.vue";
import BaseModal from "./BaseModal.vue";

const props = defineProps<{ targetType: ContentTargetType; targetId: string }>();
const emit = defineEmits<{ close: []; reported: [] }>();

const rules = useRulesStore();
const category = ref<ReportCategory | "">("");
const ruleId = ref("");
const note = ref("");
const submitting = ref(false);
const done = ref(false);
const error = ref("");

// Make sure the rule list is available for the picker even on a cold load.
onMounted(() => {
  if (!rules.loaded) rules.refresh();
});

async function submit() {
  if (!category.value || submitting.value) return;
  submitting.value = true;
  error.value = "";
  try {
    await reportsApi.create(
      props.targetType,
      props.targetId,
      category.value,
      note.value.trim() || undefined,
      ruleId.value || undefined,
    );
    done.value = true;
    emit("reported");
    window.setTimeout(() => emit("close"), 1200);
  } catch {
    error.value = "Couldn’t submit the report. Try again.";
  } finally {
    submitting.value = false;
  }
}
</script>
