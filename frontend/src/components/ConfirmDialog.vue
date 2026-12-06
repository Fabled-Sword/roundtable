<template>
  <!-- "Are you sure?" for an action that is hard to take back: the title asks
       the question, the default slot says what will happen, and the buttons
       are Cancel and the action itself, named for what it does. -->
  <BaseModal :label="label" :title="title" size="sm" @close="emit('cancel')">
    <div class="p-4 space-y-3">
      <slot />
      <div class="flex justify-end gap-2">
        <BaseButton type="button" variant="ghost" @click="emit('cancel')">Cancel</BaseButton>
        <BaseButton
          type="button"
          :variant="destructive ? 'destructive' : 'primary'"
          :disabled="busy"
          @click="emit('confirm')"
        >
          {{ confirmLabel }}
        </BaseButton>
      </div>
    </div>
  </BaseModal>
</template>

<script setup lang="ts">
import BaseButton from "./BaseButton.vue";
import BaseModal from "./BaseModal.vue";

defineProps<{
  label: string;
  title: string;
  confirmLabel: string;
  busy?: boolean;
  /** The action destroys something: deleting, or giving away ownership. */
  destructive?: boolean;
}>();
const emit = defineEmits<{ cancel: []; confirm: [] }>();
</script>
