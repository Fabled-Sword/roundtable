import { ref } from "vue";

// Module scope, so every trigger opens the SAME search — the shell mounts one
// HeaderSearch in the wide layout and another in the compact bar, and the
// compact bar is hidden with CSS rather than v-if, so at xl BOTH are alive. A
// per-component `open` ref would have meant two palettes stacked on one
// keystroke, one of them inside a hidden bar.
const open = ref(false);

export function useSearchModal() {
  return {
    open,
    show: () => {
      open.value = true;
    },
    hide: () => {
      open.value = false;
    },
  };
}
