import { ref } from "vue";
import { postsApi } from "../api/posts";

/**
 * Who put an emoji there — fetched when somebody asks, not before.
 *
 * A count says how many and never who, and who is the half that decides whether
 * a reader cares. But the names are worth exactly one hover: putting them in
 * every reaction summary would mean every timeline in the app paying, on every
 * load, for text almost nobody looks at.
 *
 * So this is per (target, emoji), asked on hover and CACHED until something
 * changes it. A reader sweeping along a row of chips asks once per chip; going
 * back to one they have already seen is instant, which is the difference
 * between a tooltip and a loading state.
 *
 * Shared by the chat row and the post bar because they ask the same question.
 * They draw their chips differently — a message's are smaller than a post's —
 * so the LOOKUP is what is shared here, and the drawing stays where it is.
 */
export function useReactors(targetType: "post" | "message", targetId: () => string) {
  // emoji -> the names, or undefined while nobody has asked yet.
  const cache = ref<Map<string, string[]>>(new Map());
  const pending = new Set<string>();

  /** Ask for [emoji]'s reactors, unless they are already in hand or in flight. */
  function load(emoji: string): void {
    if (cache.value.has(emoji) || pending.has(emoji)) return;
    pending.add(emoji);
    postsApi
      .reactors(targetType, targetId(), emoji)
      .then((res) => {
        const next = new Map(cache.value);
        next.set(emoji, res.data.users.map((u) => u.display_name));
        cache.value = next;
      })
      .catch(() => {
        // Silent: a tooltip that fails is a tooltip that doesn't appear, and an
        // error message hanging off a chip would be louder than the thing it is
        // apologising for. The next hover tries again.
      })
      .finally(() => pending.delete(emoji));
  }

  /** Names in hand for [emoji], or null while they are still being fetched. */
  function names(emoji: string): string[] | null {
    return cache.value.get(emoji) ?? null;
  }

  /**
   * Forget everything.
   *
   * Called when the reactions themselves change — somebody reacted, somebody
   * took it back — because a cached list is a claim about a set that has just
   * stopped being true. The alternative, patching the cached names from the
   * frame, would need the frame to carry names it deliberately does not.
   */
  function reset(): void {
    if (cache.value.size) cache.value = new Map();
  }

  return { load, names, reset };
}
