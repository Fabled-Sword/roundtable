<template>
  <BaseModal label="Edit history" title="Edit history" size="lg" @close="emit('close')">
    <div class="p-4 overflow-y-auto space-y-3">
      <p v-if="loading" class="text-ash text-sm">Loading…</p>
      <p v-else-if="error" class="text-error text-sm" role="alert">Couldn’t load history.</p>
      <template v-else>
        <p v-if="ordered.length <= 1" class="text-ash text-xs">No earlier versions.</p>
        <div
          v-for="(v, i) in ordered"
          :key="i"
          class="rounded-md border border-pewter p-3"
          :class="v.current ? 'bg-slate/30' : ''"
        >
          <div class="text-xs text-ash mb-1 flex items-center gap-2 flex-wrap">
            <span class="text-parchment">{{ v.author?.display_name ?? "unknown" }}</span>
            <span v-if="v.at">{{ relativeTime(v.at) }}</span>
            <span v-if="v.current" class="text-accent border border-accent rounded-full px-1.5 leading-tight">current</span>
          </div>
          <EmojiHtml class="text-parchment text-sm leading-relaxed break-words" :html="v.body_html" />
        </div>
      </template>
    </div>
  </BaseModal>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { historyApi, type ContentTargetType, type ContentVersion } from "../api/history";
import { relativeTime } from "../utils/time";
import EmojiHtml from "./EmojiHtml.vue";
import BaseModal from "./BaseModal.vue";

const props = defineProps<{ targetType: ContentTargetType; targetId: string }>();
const emit = defineEmits<{ close: [] }>();

const versions = ref<ContentVersion[]>([]);
const loading = ref(true);
const error = ref(false);

// Newest (current) first.
const ordered = computed(() => [...versions.value].reverse());

onMounted(async () => {
  try {
    const res = await historyApi.get(props.targetType, props.targetId);
    versions.value = res.data.items;
  } catch {
    error.value = true;
  } finally {
    loading.value = false;
  }
});
</script>
