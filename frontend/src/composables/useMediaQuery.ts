import { onBeforeUnmount, ref, type Ref } from "vue";

/**
 * A reactive media query.
 *
 * Needed because two surfaces have to AGREE about a breakpoint rather than each
 * hiding itself with CSS: the room's info panel renders inside the shell rail at
 * xl and as a slide-over below it, and rendering both (letting CSS hide one)
 * would mount the panel twice and fetch its links twice.
 */
export function useMediaQuery(query: string): Ref<boolean> {
  const matches = ref(false);
  // Guard for SSR/test environments without matchMedia.
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
    return matches;
  }
  const mql = window.matchMedia(query);
  matches.value = mql.matches;
  const onChange = (e: MediaQueryListEvent) => (matches.value = e.matches);
  mql.addEventListener("change", onChange);
  onBeforeUnmount(() => mql.removeEventListener("change", onChange));
  return matches;
}

/** The breakpoint at which the shell shows its right rail (Tailwind `xl`). */
export function useIsWide(): Ref<boolean> {
  return useMediaQuery("(min-width: 1280px)");
}
