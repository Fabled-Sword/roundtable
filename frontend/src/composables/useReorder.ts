import { computed, ref, watch } from "vue";
import { moveBy, moveTo, sameOrder } from "../utils/reorder";

/**
 * Arranging a list, by mouse and by keyboard, against a server that stores the
 * whole order at once.
 *
 * Two surfaces need this — a space's channels and the admin Rooms tab — and
 * they need the same three things that are easy to leave out of a drag
 * implementation: a keyboard route to the same result, an optimistic order so
 * the row doesn't snap back while the write is in flight, and a spoken
 * confirmation for anyone who can't see the row move.
 *
 * The list itself stays the caller's. This holds only the DRAFT — the order
 * that has been dragged but not yet confirmed by a reload — so there is never a
 * second copy of the data to keep in sync.
 */
export interface ReorderOptions {
  /** The committed order, as the caller currently has it. */
  ids: () => string[];
  /** What to call a row when announcing that it moved. */
  labelOf: (id: string) => string;
  /** Write the whole order. Rejecting rolls the draft back. */
  commit: (ids: string[]) => Promise<unknown>;
}

export function useReorder(options: ReorderOptions) {
  const dragging = ref<string | null>(null);
  const over = ref<string | null>(null);
  const draft = ref<string[] | null>(null);
  const saving = ref(false);
  const error = ref("");
  // Read by a visually-hidden aria-live region. Keyboard reordering is
  // invisible to a screen reader otherwise: the row moves, and nothing says so.
  const announcement = ref("");

  const order = computed(() => draft.value ?? options.ids());

  // The draft's whole job is to cover the gap between "dragged" and "reloaded".
  // Once the caller's own list says the same thing, it has nothing left to do —
  // and holding it any longer would mask the next change from anywhere else.
  watch(
    () => options.ids(),
    (ids) => {
      if (draft.value && sameOrder(ids, draft.value)) draft.value = null;
    },
  );

  async function apply(next: string[], moved: string) {
    if (sameOrder(next, order.value)) return;
    const previous = draft.value;
    draft.value = next;
    error.value = "";
    saving.value = true;
    announcement.value = `${options.labelOf(moved)} moved to ${next.indexOf(moved) + 1} of ${next.length}.`;
    try {
      await options.commit(next);
    } catch {
      // Back to whatever was on screen before this drag, not to null — a second
      // failed drag should not also discard the first successful one.
      draft.value = previous;
      error.value = "Couldn’t save that order. Nothing moved.";
      announcement.value = error.value;
    } finally {
      saving.value = false;
    }
  }

  function onDragStart(id: string, event: DragEvent) {
    dragging.value = id;
    if (event.dataTransfer) {
      event.dataTransfer.effectAllowed = "move";
      // Firefox refuses to start a drag at all unless some data is set, even
      // when nothing reads it back.
      event.dataTransfer.setData("text/plain", id);
    }
  }

  function onDragOver(id: string, event: DragEvent) {
    if (!dragging.value || dragging.value === id) return;
    // preventDefault is what makes an element a drop target — without it the
    // browser refuses the drop and the drag ends with a snap-back animation.
    event.preventDefault();
    if (event.dataTransfer) event.dataTransfer.dropEffect = "move";
    over.value = id;
  }

  function onDrop(id: string, event: DragEvent) {
    event.preventDefault();
    const from = dragging.value;
    dragging.value = null;
    over.value = null;
    if (!from) return;
    void apply(moveTo(order.value, from, id), from);
  }

  function onDragEnd() {
    dragging.value = null;
    over.value = null;
  }

  /** Step a row `delta` places. The touch surface's up/down buttons call this
   *  directly; the keyboard route goes through `onHandleKeydown`. */
  function move(id: string, delta: number) {
    void apply(moveBy(order.value, id, delta), id);
  }

  /**
   * Arrow keys on a focused handle. Home/End send a row to an end outright,
   * which beats holding an arrow down eleven times.
   */
  function onHandleKeydown(id: string, event: KeyboardEvent) {
    const delta =
      event.key === "ArrowUp"
        ? -1
        : event.key === "ArrowDown"
          ? 1
          : event.key === "Home"
            ? -order.value.length
            : event.key === "End"
              ? order.value.length
              : 0;
    if (!delta) return;
    event.preventDefault();
    move(id, delta);
  }

  return {
    order,
    dragging,
    over,
    saving,
    error,
    announcement,
    onDragStart,
    onDragOver,
    onDrop,
    onDragEnd,
    onHandleKeydown,
    move,
  };
}
