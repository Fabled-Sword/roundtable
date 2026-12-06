<template>
  <!-- One segmented control for the whole app. A padded track with rounded-md
       "thumb" segments, so the active fill nests evenly inside and shares the
       container's shape (no clipped-rectangle corners). Used for the calendar
       Agenda|Month switch, etc. -->
  <div
    class="inline-flex gap-0.5 rounded-lg border border-pewter p-0.5"
    :class="dense ? 'text-xs' : 'text-sm'"
    role="tablist"
    :aria-label="ariaLabel"
  >
    <button
      v-for="opt in options"
      :key="opt.value"
      type="button"
      role="tab"
      :aria-selected="modelValue === opt.value"
      class="rounded-md transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent"
      :class="[
        dense ? 'px-2.5 py-1' : 'px-3 py-1',
        modelValue === opt.value ? 'bg-accent text-oncolor' : 'text-vellum hover:bg-slate/40',
      ]"
      @click="emit('update:modelValue', opt.value)"
    >{{ opt.label }}</button>
  </div>
</template>

<script setup lang="ts">
withDefaults(
  defineProps<{
    modelValue: string;
    options: { value: string; label: string }[];
    ariaLabel?: string;
    dense?: boolean;
  }>(),
  { ariaLabel: undefined, dense: false },
);
const emit = defineEmits<{ "update:modelValue": [string] }>();
</script>
