import { onBeforeUnmount, onMounted, watch, type Ref } from "vue";

/**
 * Size text to fill its box.
 *
 * The community's name heads the left rail, and the rail is a fixed 15rem
 * whatever the name is: "Roundtable" wants a different size than "The Village
 * Hall Bulletin Board". A fixed font-size either wastes the width or overflows
 * it, so this searches for the largest whole pixel size at which the text still
 * fits — width AND height, so a name with spaces wraps to a second line rather
 * than shrinking to nothing.
 *
 * Binary search rather than a shrink-until-it-fits loop: ~5 measurements
 * instead of up to (max - min), and it runs on resize.
 *
 * @param box   the element that defines the space available (fixed size)
 * @param text  the element holding the text, inside `box`
 */
export function useFitText(
  box: Ref<HTMLElement | null>,
  text: Ref<HTMLElement | null>,
  opts: { min?: number; max?: number } = {},
) {
  const min = opts.min ?? 10;
  const max = opts.max ?? 40;

  function fits(): boolean {
    const b = box.value;
    const t = text.value;
    if (!b || !t) return true;
    // +1: sub-pixel layout rounds against us on some zoom levels, and a
    // one-pixel "overflow" that nobody can see isn't worth a size step.
    return t.scrollWidth <= b.clientWidth + 1 && t.scrollHeight <= b.clientHeight + 1;
  }

  function fit() {
    const t = text.value;
    if (!t || !box.value?.clientHeight) return;
    let lo = min;
    let hi = max;
    let best = min;
    while (lo <= hi) {
      const mid = Math.floor((lo + hi) / 2);
      t.style.fontSize = `${mid}px`;
      if (fits()) {
        best = mid;
        lo = mid + 1;
      } else {
        hi = mid - 1;
      }
    }
    t.style.fontSize = `${best}px`;
  }

  let observer: ResizeObserver | undefined;

  onMounted(() => {
    fit();
    // The display face arrives after first paint, and it is wider than the
    // fallback — measuring once would leave the name overflowing for everyone
    // whose font wasn't already cached.
    if (typeof document !== "undefined" && "fonts" in document) {
      void document.fonts.ready.then(fit);
    }
    if (typeof ResizeObserver !== "undefined" && box.value) {
      observer = new ResizeObserver(() => fit());
      observer.observe(box.value);
    }
  });
  onBeforeUnmount(() => observer?.disconnect());

  // Re-fit when the name itself changes (an admin renames the instance).
  watch(text, () => fit());

  return { fit };
}
