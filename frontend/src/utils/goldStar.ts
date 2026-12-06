/**
 * The gold star — a scarce 🌟 reaction meaning "this was really good"
 * (server: posts/gold_stars.py). It IS a reaction, reserved: the count, the
 * "who gave it" list and the live frames all ride the ordinary reaction
 * machinery, and what makes it a star is the server's rules — off until the
 * site owner turns it on, a few a week, never on your own words.
 */
export const GOLD_STAR = "🌟";

export interface GoldStarHand {
  enabled: boolean;
  per_week: number;
  left: number;
  // When the oldest star in the window comes back; null when none is spent.
  next_refill: string | null;
}

export function isGoldStar(emoji: string): boolean {
  return emoji === GOLD_STAR;
}

/** "in 2d", "in 5h", "in 12m" — when the next star comes back. */
export function refillIn(iso: string, now = Date.now()): string {
  const min = Math.max(1, Math.ceil((new Date(iso).getTime() - now) / 60000));
  if (min < 60) return `in ${min}m`;
  const hr = Math.ceil(min / 60);
  if (hr < 24) return `in ${hr}h`;
  return `in ${Math.ceil(hr / 24)}d`;
}

/** The star button's tooltip: what you have, or when the next one comes. */
export function handLine(hand: GoldStarHand, now = Date.now()): string {
  if (hand.left > 0) return `Give a gold star — ${hand.left} of ${hand.per_week} left this week`;
  return hand.next_refill
    ? `No gold stars left — the next one comes back ${refillIn(hand.next_refill, now)}`
    : "No gold stars left this week";
}

/** A reaction chip's colours. A gold star wears gold whoever gave it — it is
 *  meant to stand out from the reactions around it; the rest light up as
 *  yours or sit quiet. One helper, so the three chip rows cannot drift. */
export function chipTone(emoji: string, you: boolean): string {
  if (isGoldStar(emoji)) return "border-bronze bg-bronze/15 text-bronze-fg disabled:cursor-default";
  return you ? "border-accent bg-accent/20 text-accent-fg" : "border-pewter text-vellum hover:bg-slate";
}
