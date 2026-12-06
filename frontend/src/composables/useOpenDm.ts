import { ref } from "vue";
import { useRouter } from "vue-router";
import { ApiError, apiDetail } from "../api/client";
import { chatApi } from "../api/chat";

/**
 * Open the conversation with one member, from wherever you found them.
 *
 * Find-or-create: the server returns the existing two-person room when there is
 * one, so this never strands somebody with a second empty thread.
 *
 * A composable rather than a bare helper because the state around the call is
 * the part that drifts. Four call sites had each grown their own copy — the
 * person menu, the voice participant menu, the member rail, and the room
 * picker — and they had already disagreed about whether a failure says anything
 * at all: one of them swallowed it entirely, on the reasoning that the row's
 * profile link still worked.
 *
 * The refusal worth passing through verbatim is the server's. Starting a
 * conversation is blocked in EITHER direction, and the server's wording is
 * deliberately about the conversation rather than the person, because the
 * blocked member is never told a block exists.
 */
export function useOpenDm() {
  const router = useRouter();
  const opening = ref(false);
  const error = ref("");

  /**
   * Open (or create) the DM and route to it.
   *
   * `beforeNavigate` runs only once the room is in hand — a menu that closes
   * itself first would take its own error message down with it.
   */
  async function openDm(userId: string, beforeNavigate?: () => void): Promise<boolean> {
    if (opening.value) return false;
    opening.value = true;
    error.value = "";
    try {
      const res = await chatApi.createDm(userId);
      beforeNavigate?.();
      await router.push(`/rooms/${res.data.id}`);
      return true;
    } catch (e) {
      // Only a 403 is worth quoting. That is the one refusal the server writes
      // a sentence for; every other failure answers with a slug like
      // `invalid_user_id`, and putting a slug in front of somebody is worse
      // than saying plainly that it didn't work.
      const refusal = e instanceof ApiError && e.status === 403 ? apiDetail(e) : null;
      error.value = refusal ?? "Couldn't open that conversation.";
      return false;
    } finally {
      opening.value = false;
    }
  }

  return { openDm, opening, error };
}
