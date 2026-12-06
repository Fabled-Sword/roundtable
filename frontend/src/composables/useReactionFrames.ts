import { onBeforeUnmount, onMounted, unref, type Ref } from "vue";
import type { ReactionSummary } from "../api/posts";
import { applyReactionFrame } from "../utils/reactions";
import { useRealtime, type RealtimeEvent } from "./useRealtime";
import { useSessionStore } from "../stores/session";

/**
 * Keep one card's reaction summary live.
 *
 * For chat this is handled centrally — useChat owns every message on screen and
 * patches the thread — but a promoted card and a feed post each hold their own
 * copy of their summary, so each one listens for itself. The socket is shared
 * and a handler is a Set entry, so a page of cards costs one function call per
 * frame, not one connection per card.
 */
export function useReactionFrames(
  targetType: "post" | "message",
  targetId: Ref<string> | string,
  summary: Ref<ReactionSummary[]>,
) {
  const session = useSessionStore();
  const realtime = useRealtime();
  let unsub: (() => void) | undefined;

  onMounted(() => {
    unsub = realtime.subscribe((ev: RealtimeEvent) => {
      if (ev.type !== "reaction") return;
      if (ev.target_type !== targetType || ev.target_id !== unref(targetId)) return;
      summary.value = applyReactionFrame(summary.value, ev, session.user?.id ?? null);
    });
  });
  onBeforeUnmount(() => unsub?.());
}
