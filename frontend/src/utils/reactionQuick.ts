import { GOLD_STAR } from "./goldStar";
import { readJson, writeJson } from "./localStore";

/**
 * What this member reaches for, newest first — the one memory behind BOTH the
 * quick reaction row and the picker's "Recent" section.
 *
 * One list for both, so picking an unusual emoji from the picker makes it
 * easier to find again, which is the whole point of remembering.
 *
 * Recency rather than frequency, matching the phone's
 * `emoji/QuickReactionRules.kt` — a rule that responds to a change of habit
 * within a day, and one rule so the two clients cannot offer different rows for
 * the same person.
 *
 * Stored locally. It is a convenience about a thumb, not a fact about a person:
 * the server has no business knowing it.
 */
const KEY = "rt_emoji_recents";

/**
 * Six fixed Unicode defaults, shown inline, the same on web and phone.
 */
export const QUICK_SLOTS = 6;

/**
 * What the row shows before anybody has reacted to anything, and what it pads
 * itself with afterwards. A seeded row rather than an empty one: a new member
 * has no history, and six blank slots would teach them the feature is broken.
 */
const DEFAULTS = ["👍", "❤️", "😂", "🎉", "🙏", "🔥"];

/**
 * How deep the history runs. Well past [QUICK_SLOTS], because the tail is what
 * the row falls back to when the front changes — cutting it at exactly six would
 * let one unusual reaction permanently evict a habit.
 */
const RECENT_MAX = 24;

/** Raw history, newest first. The picker shows this in full; the row takes six. */
export function recentTokens(): string[] {
  return readJson<string[]>(KEY, []);
}

/**
 * Move [token] to the front.
 *
 * Called from every surface that can start a reaction — the row, the picker,
 * a post card — so all of them teach the same list.
 */
export function recordReactionUse(token: string): void {
  // The gold star has its own button and a weekly allowance; a quick slot for
  // it would be a habit-shaped shortcut to the one reaction that isn't one.
  if (!token || token === GOLD_STAR) return;
  const next = [token, ...recentTokens().filter((t) => t !== token)].slice(0, RECENT_MAX);
  // private mode / quota just means the row won't adapt — see localStore
  writeJson(KEY, next);
}

/**
 * The row: the newest [n] tokens, padded from the defaults.
 *
 * Always exactly [n] and always the same length, so the controls don't move
 * under somebody's cursor as they use the app.
 */
export function quickReactions(n = QUICK_SLOTS): string[] {
  const out: string[] = [];
  for (const t of [...recentTokens(), ...DEFAULTS]) {
    if (t !== GOLD_STAR && !out.includes(t)) out.push(t);
    if (out.length >= n) break;
  }
  return out;
}
