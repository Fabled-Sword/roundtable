<template>
  <!-- The ≤3 earned badges shown beside a member's name. Compact glyphs; the
       full name + description show on hover. Renders nothing when none. -->
  <span v-if="badges.length" class="inline-flex items-center gap-0.5 align-middle">
    <span
      v-for="b in badges"
      :key="b.id"
      class="text-xs leading-none"
      :style="{ color: b.color }"
      :title="isTiered(b) ? `${b.name} (${tierTitle(b)}) — ${b.description}` : `${b.name} — ${b.description}`"
      :aria-label="isTiered(b) ? `${b.name}, ${tierTitle(b)}` : b.name"
      role="img"
    >
      {{ b.icon }}<sup v-if="isTiered(b)" class="text-[9px] font-medium ml-px" aria-hidden="true">{{
        tierNumeral(b.tier)
      }}</sup>
    </span>
  </span>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { useBadgesStore } from "../stores/badges";
import { isTiered, tierNumeral, tierTitle } from "../utils/tiers";

const props = defineProps<{ userId: string | null | undefined }>();
const store = useBadgesStore();
const badges = computed(() => store.badgesOf(props.userId));
</script>
