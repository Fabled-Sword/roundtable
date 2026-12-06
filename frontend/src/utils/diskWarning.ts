/**
 * When the storage card stops reporting and starts warning.
 *
 * A util rather than three lines inside AdminView.vue for the same reason
 * `autoplayWindow` is one: it is a policy with edges — an off switch and a
 * boundary — and edges belong somewhere they can be pinned. The number itself
 * is the operator's (`site_settings.storage_warn_percent`, 80 by default); what
 * lives here is only what that number MEANS.
 *
 * It replaces a hard-coded `diskUsedFraction > 0.9` on the bar's colour: a
 * threshold nobody chose, nobody could see, and nobody could move.
 */

/** The shipped answer, mirroring the column default so a card rendering before
 *  settings arrive does not briefly warn about a disk that is fine. */
export const DEFAULT_WARN_PERCENT = 80;

/**
 * Whether a disk [usedPercent] full trips a [threshold] percent warning.
 *
 * `>=`, not `>`: somebody who sets 80 means "tell me at 80", and a bar that
 * stays calm at exactly the number they typed reads as broken rather than as
 * precise.
 *
 * A [threshold] of 0 or less never warns — the same "off" this settings page
 * already means by 0 on notification retention and the orphan sweep. Warning
 * about everything and warning about nothing are both silences; this is the one
 * an operator asked for.
 *
 * A non-finite [usedPercent] (no disk figure, a failed stat) does not warn. The
 * honest answer to "how full is a disk I could not measure" is not "very".
 */
export function shouldWarn(usedPercent: number, threshold: number): boolean {
  if (!Number.isFinite(usedPercent) || !Number.isFinite(threshold)) return false;
  if (threshold <= 0) return false;
  return usedPercent >= threshold;
}
