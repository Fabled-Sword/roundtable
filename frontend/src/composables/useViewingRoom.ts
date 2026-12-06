import { onBeforeUnmount, watch, type Ref } from "vue";
import { useRealtime } from "./useRealtime";

/**
 * Tell the server which room this member is looking at.
 *
 * The server cannot work this out. It knows who is CONNECTED and it knows who
 * has read a room up to a point, and neither answers "are they looking at this
 * right now" — which is the question that decides whether something is worth
 * interrupting them over. A reaction landing on a message its author is
 * watching should not light a bell about something they just saw happen.
 *
 * Announced on four occasions, which are the four ways the answer changes:
 *
 * 1. the room changes (including on mount),
 * 2. the tab is hidden or shown — a room open behind a browser somebody walked
 *    away from is not a room anybody is looking at,
 * 3. the socket reconnects, because the server forgets on disconnect (see
 *    chat/viewing.py — a stale "they can see it" is the one failure that loses
 *    a notification silently),
 * 4. the view is torn down.
 *
 * Fire-and-forget, and deliberately so: the frame is a hint about an
 * interruption, and the whole design falls towards notifying when it is not
 * heard. There is nothing here worth retrying.
 */
export function useViewingRoom(roomId: Ref<string | null | undefined>) {
  const realtime = useRealtime();

  function announce(): void {
    const open = document.visibilityState === "visible" ? (roomId.value ?? null) : null;
    realtime.send({ type: "viewing", room_id: open });
  }

  watch(roomId, announce, { immediate: true });
  document.addEventListener("visibilitychange", announce);
  // The socket forgets when it drops, so every reconnect has to be told again.
  const stopOnOpen = realtime.onOpen(announce);

  onBeforeUnmount(() => {
    document.removeEventListener("visibilitychange", announce);
    stopOnOpen();
    realtime.send({ type: "viewing", room_id: null });
  });
}
