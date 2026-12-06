<template>
  <!-- "This got lively — want to name it?" The engine spots the conversation;
       a person still decides it's worth keeping and gives it a title. A quiet
       bar rather than a modal: it is an offer, not an interruption. -->
  <div
    v-if="burst && !dismissed"
    class="px-4 py-2 border-b-hairline bg-accent/5 flex items-center gap-3 text-xs"
  >
    <Sparkles :size="14" class="shrink-0 text-accent" />
    <p class="min-w-0 flex-1 text-vellum truncate">
      <span class="text-parchment">This got lively.</span>
      {{ burst.why }}
    </p>
    <button
      type="button"
      class="shrink-0 flex items-center gap-1 text-accent hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
      @click="promoting = true"
    >
      <BookmarkPlus :size="13" /> Promote it
    </button>
    <button
      type="button"
      class="shrink-0 text-ash hover:text-vellum focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded p-0.5"
      aria-label="Dismiss this suggestion"
      @click="dismiss"
    >
      <X :size="14" />
    </button>

    <PromoteDialog
      v-if="promoting && burst.anchor"
      :room-id="burst.room_id"
      :message="burst.anchor"
      @close="promoting = false"
      @promoted="onPromoted"
    />
  </div>
</template>

<script setup lang="ts">
import { ref, watch } from "vue";
import { BookmarkPlus, Sparkles, X } from "lucide-vue-next";
import { burstsApi, type Burst } from "../api/bursts";
import PromoteDialog from "./PromoteDialog.vue";
import { dismissBurst, isDismissed } from "../stores/missedDismissed";

const props = defineProps<{ roomId: string }>();

const burst = ref<Burst | null>(null);
const promoting = ref(false);
const dismissed = ref(false);

function dismiss() {
  if (burst.value) dismissBurst(burst.value.id);
  dismissed.value = true;
}

function onPromoted() {
  // Named now, so there is nothing left to nominate.
  dismiss();
  promoting.value = false;
}

async function load() {
  burst.value = null;
  dismissed.value = false;
  promoting.value = false;
  if (!props.roomId) return;
  try {
    const res = await burstsApi.nomination(props.roomId);
    const item = res.data.item;
    // A nomination the viewer already waved off elsewhere shouldn't come back
    // just because they opened the room.
    if (item && !isDismissed(item.id) && item.anchor) burst.value = item;
  } catch {
    // A missing suggestion is not worth an error state — it's an offer.
  }
}

watch(() => props.roomId, load, { immediate: true });
</script>
