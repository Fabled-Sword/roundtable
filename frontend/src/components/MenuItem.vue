<template>
  <!-- One row of a dropdown menu (a kebab, the person menu). `danger` for an
       action that removes something. Clicks and `disabled` pass straight
       through to the button. -->
  <button
    type="button"
    role="menuitem"
    :class="[
      'w-full text-left px-3 py-1.5 hover:bg-slate focus:outline-none focus:bg-slate disabled:opacity-50',
      danger ? 'text-error' : 'text-vellum',
    ]"
  >
    <slot />
  </button>
</template>

<script setup lang="ts">
defineProps<{ danger?: boolean }>();
</script>
