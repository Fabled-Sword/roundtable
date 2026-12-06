import { onBeforeUnmount, onMounted, type Ref } from "vue";

/**
 * Close a popover when attention leaves it: a pointer press outside, focus
 * moving outside, or Escape.
 *
 * This replaces the `fixed inset-0` click-catcher each dropdown used to render
 * behind itself. That pattern only ever handled the mouse, and handled it
 * badly: the overlay swallowed the click that dismissed it, so reaching another
 * control took two clicks, and a menu opened with nothing in it (an empty
 * search) rendered no overlay at all and could not be dismissed by clicking
 * away. Keyboard users had no way to close one short of activating something.
 *
 * `pointerdown` rather than `click`, so the menu is gone before the press
 * completes and the click lands where it was aimed. `focusin` catches Tab.
 * Both are captured on the document, so a stopPropagation inside some other
 * component can't quietly break dismissal.
 */
export function useDismiss(
  root: Ref<HTMLElement | null>,
  isOpen: () => boolean,
  close: () => void,
): void {
  function outside(target: EventTarget | null): boolean {
    const el = root.value;
    return !!el && target instanceof Node && !el.contains(target);
  }

  function onPointerDown(e: PointerEvent) {
    if (isOpen() && outside(e.target)) close();
  }

  function onFocusIn(e: FocusEvent) {
    if (isOpen() && outside(e.target)) close();
  }

  function onKeyDown(e: KeyboardEvent) {
    if (isOpen() && e.key === "Escape") close();
  }

  onMounted(() => {
    document.addEventListener("pointerdown", onPointerDown, true);
    document.addEventListener("focusin", onFocusIn, true);
    document.addEventListener("keydown", onKeyDown);
  });

  onBeforeUnmount(() => {
    document.removeEventListener("pointerdown", onPointerDown, true);
    document.removeEventListener("focusin", onFocusIn, true);
    document.removeEventListener("keydown", onKeyDown);
  });
}
