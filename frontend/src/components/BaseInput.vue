<template>
  <div>
    <label v-if="label" :for="inputId" class="block text-vellum text-xs uppercase tracking-wide mb-1">{{ label }}</label>
    <input
      :id="inputId"
      :name="name"
      :type="type"
      :value="modelValue"
      :placeholder="placeholder"
      :required="required"
      :disabled="disabled"
      :autocomplete="autocomplete"
      :maxlength="maxlength"
      :aria-describedby="error ? errorId : undefined"
      :aria-invalid="error ? true : undefined"
      @input="$emit('update:modelValue', ($event.target as HTMLInputElement).value)"
      class="w-full px-3 py-2 rounded-md bg-obsidian border border-pewter text-parchment placeholder-ash focus:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-50 disabled:cursor-not-allowed"
    />
    <span v-if="error" :id="errorId" class="block text-error text-xs mt-1">{{ error }}</span>
  </div>
</template>

<script setup lang="ts">
import { useId } from "vue";

withDefaults(
  defineProps<{
    modelValue: string;
    type?: string;
    label?: string;
    // Worth passing on anything a password manager should recognise. `id` here
    // is Vue's generated one (`v-0-3`), which tells a manager nothing about
    // what the field holds, and `name` is the attribute their heuristics score
    // alongside `autocomplete` — without it Bitwarden read our sign-in form as
    // an unremarkable pair of text boxes and offered nothing.
    name?: string;
    placeholder?: string;
    required?: boolean;
    disabled?: boolean;
    autocomplete?: string;
    // Where the server has a length rule, say it here too. Letting someone type
    // past a cap and then handing them a 400 tells them the rule at the one
    // moment it is no use. Must go on the INPUT, not on the component — an
    // attribute passed to BaseInput falls through to the wrapping div.
    maxlength?: number;
    error?: string;
  }>(),
  { type: "text" }
);
defineEmits<{ "update:modelValue": [value: string] }>();

const inputId = useId();
const errorId = `${inputId}-error`;
</script>
