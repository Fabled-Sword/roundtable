<template>
  <div
    class="fixed inset-0 z-50 flex justify-center p-4 overflow-y-auto"
    :class="align === 'top' ? 'items-start pt-[10vh]' : 'items-center'"
    role="dialog"
    aria-modal="true"
    :aria-label="label"
  >
    <div class="absolute inset-0 bg-scrim/70" @click="emit('close')"></div>
    <div
      ref="panel"
      class="relative z-10 w-full flex flex-col max-h-[80vh] rounded-lg border border-pewter bg-iron shadow-xl"
      :class="widthClass"
      tabindex="-1"
    >
      <div v-if="title || $slots.header" class="flex items-center justify-between gap-3 px-4 py-3 border-b border-pewter">
        <slot name="header">
          <h2 class="text-parchment font-medium text-sm">{{ title }}</h2>
        </slot>
        <button
          type="button"
          class="shrink-0 p-1 rounded text-ash hover:text-vellum hover:bg-slate focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          aria-label="Close"
          @click="emit('close')"
        >
          <X :size="18" />
        </button>
      </div>
      <slot />
    </div>
  </div>
</template>

<script setup lang="ts">
// The shell every centred overlay in the app shares: scrim, panel, a header
// with a close button, Escape to close. Pass `title` for a plain heading, or
// fill the `header` slot for a heading of your own; the body is the default
// slot. The panel stops at 80vh, so a body that can grow past that gives
// itself `min-h-0 overflow-y-auto`.
//
// `align="top"` is for surfaces you type into: anchoring the panel near the top
// keeps the input still while results grow underneath, instead of sliding the
// whole thing down the screen as they arrive.
import { onBeforeUnmount, onMounted, ref } from "vue";
import { X } from "lucide-vue-next";

const props = withDefaults(
  defineProps<{
    label: string;
    title?: string;
    align?: "center" | "top";
    size?: "sm" | "md" | "lg" | "xl";
  }>(),
  { align: "center", size: "md" },
);
const emit = defineEmits<{ close: [] }>();

const panel = ref<HTMLElement | null>(null);
const widthClass = { sm: "max-w-sm", md: "max-w-md", lg: "max-w-lg", xl: "max-w-2xl" }[props.size];

// Escape on the window, not the panel. A handler bound to the element stops
// firing the moment a click lands on something unfocusable inside it.
function onKeyDown(e: KeyboardEvent) {
  if (e.key === "Escape") {
    e.preventDefault();
    emit("close");
  }
}

onMounted(() => {
  window.addEventListener("keydown", onKeyDown);
  panel.value?.focus();
});

onBeforeUnmount(() => window.removeEventListener("keydown", onKeyDown));
</script>
