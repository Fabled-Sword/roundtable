<template>
  <!-- The ⋮ "More actions" button and the menu it opens, for the less common
       actions on a message or a post. Fill it with MenuItem rows; `width`
       sizes the menu to its longest label. -->
  <AnchoredPopover
    v-model:open="open"
    :panel-class="`mt-1 right-0 ${width} rounded-md border border-pewter bg-iron shadow-lg py-1 text-sm`"
    panel-role="menu"
  >
    <template #trigger="{ toggle }">
      <button
        type="button"
        class="p-1 rounded text-ash hover:text-vellum hover:bg-slate focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        aria-label="More actions"
        aria-haspopup="menu"
        :aria-expanded="open"
        @click="toggle"
      >
        <EllipsisVertical :size="16" />
      </button>
    </template>
    <slot />
  </AnchoredPopover>
</template>

<script setup lang="ts">
import { EllipsisVertical } from "lucide-vue-next";
import AnchoredPopover from "./AnchoredPopover.vue";

withDefaults(defineProps<{ width?: string }>(), { width: "w-40" });
const open = defineModel<boolean>("open", { default: false });
</script>
