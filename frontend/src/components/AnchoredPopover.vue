<template>
  <!-- A panel that opens beside its trigger: a menu, an emoji picker, a small
       settings sheet. The trigger goes in the `trigger` slot, which is handed
       `open` and `toggle`; the panel's contents go in the default slot, which
       is handed `close`. `panel-class` places and sizes the panel. A press or
       focus outside, or Escape, closes it (useDismiss). With no trigger, bind
       `v-model:open` and open it from wherever the control lives. -->
  <div ref="root" class="relative">
    <slot name="trigger" :open="open" :toggle="toggle" />
    <div v-if="open" class="absolute z-40" :class="panelClass" :role="panelRole" :aria-label="panelLabel">
      <slot :close="close" />
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref } from "vue";
import { useDismiss } from "../composables/useDismiss";

defineProps<{ panelClass?: string; panelRole?: string; panelLabel?: string }>();

const open = defineModel<boolean>("open", { default: false });
const root = ref<HTMLElement | null>(null);

function toggle() {
  open.value = !open.value;
}

function close() {
  open.value = false;
}

useDismiss(root, () => open.value, close);
</script>
