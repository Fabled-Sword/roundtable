/**
 * When a message continues the one above it, and when the transcript owes the
 * reader a time marker.
 *
 * Both clients ask these two questions of every message and must not answer
 * them differently — a run that groups on the web and doesn't on the phone is
 * the same conversation with two different shapes. The rules live here, in one
 * place, structurally typed so they can be tested without the wire model.
 *
 * The two are related, not independent: a divider is a visible break in time,
 * so a group can never span one. `continuesGroup` asks `needsDivider` rather
 * than re-deriving that from its own arithmetic.
 */

export interface GroupCandidate {
  created_at: string;
  /** A blocked author's message renders as an anonymous placeholder — see
   *  blockedMessage.ts. It has no name to group under and none to lend. */
  blocked?: boolean;
  reply_to?: { id: string } | null;
  author?: { id: string } | null;
}

/**
 * How long a run of messages stays one run.
 *
 * Seven minutes, matching Discord, which is what most members are used to.
 * It started at two, and two turned out to restate the name far more
 * often than a reader wants: somebody thinking between messages got a fresh
 * header for each thought.
 *
 * The cost of a longer window is that a name can sit several messages up the
 * screen from the one you are reading. That is bounded by the divider rule
 * below — a run can never cross a date line — and by replies, which always
 * start a new run because they carry their own header.
 */
export const GROUP_WINDOW_MS = 7 * 60 * 1000;

function sameDay(a: Date, b: Date): boolean {
  return (
    a.getFullYear() === b.getFullYear() &&
    a.getMonth() === b.getMonth() &&
    a.getDate() === b.getDate()
  );
}

/** Milliseconds from [prev] to [cur], or null if either timestamp is unusable. */
function elapsed(prev: GroupCandidate, cur: GroupCandidate): number | null {
  const a = Date.parse(prev.created_at);
  const b = Date.parse(cur.created_at);
  if (!Number.isFinite(a) || !Number.isFinite(b)) return null;
  return b - a;
}

/**
 * Whether a marker belongs between these two — which now means: does the DATE
 * change here.
 *
 * Not on hour-long gaps: in a quiet room that would draw a rule across the
 * transcript several times a day, each labelled with a full date and time —
 * "August 12 at 4:42 PM" above "August 12 at 10:55 PM" — which is a lot of
 * furniture to say "still Wednesday". So: a date line per day, and a time on
 * every message.
 *
 * The hour rule is not lost. A pause of an hour or more is shown as space
 * before the message ([isPause]), and the time beside each name says how long
 * it was.
 *
 * Nothing before the first message: the top of the loaded window is not a gap
 * in the conversation, it is the edge of what has been fetched, and "Load
 * earlier" already says so.
 */
export function needsDivider(prev: GroupCandidate | null, cur: GroupCandidate): boolean {
  if (!prev) return false;
  if (elapsed(prev, cur) === null) return false;
  // A date that changes without saying so is the one case where a reader
  // silently misdates a message. Nothing else earns a rule across the page.
  return !sameDay(new Date(prev.created_at), new Date(cur.created_at));
}

/**
 * How long a silence has to be before the transcript shows it.
 *
 * An hour: past that, the next message starts a new stretch of conversation
 * rather than answering the last one, and a reader skimming should see that
 * without reading clock times.
 */
export const PAUSE_MS = 60 * 60 * 1000;

/**
 * Whether a long pause comes before [cur] on the same day.
 *
 * Shown as space, not a rule. A rule with a label for every hour-long gap was
 * tried and removed as too much furniture in a quiet room;
 * white space says "time passed here" without adding anything to
 * read, and the message's own clock time says how much. A change of date is
 * the divider's job, so it is not a pause as well.
 */
export function isPause(prev: GroupCandidate | null, cur: GroupCandidate): boolean {
  if (!prev || needsDivider(prev, cur)) return false;
  const ms = elapsed(prev, cur);
  return ms !== null && ms >= PAUSE_MS;
}

/**
 * Whether [cur] hangs under [prev]'s name instead of restating it.
 *
 * Every `false` here is a header being drawn, so each one is a case where the
 * name genuinely carries information:
 *
 * * a different author, obviously — or an unknown one, which must never
 *   silently inherit the name above it;
 * * a REPLY, which brings its own quoted header and reads as a new turn even
 *   when the same person just spoke;
 * * either side blocked, since that row has no name of its own;
 * * anything a divider separates, because a group cannot span a visible break.
 *
 * That last one is load-bearing and stays so even though a divider now means
 * only a day: a run that reaches across the rule leaves its first message
 * sitting under a date line with nobody's name on it.
 *
 * The two-minute window marks a long silence on its own: a message after an
 * hour's gap always starts a new group.
 *
 * Out-of-order timestamps start a new group rather than being folded in. A
 * negative gap means something is wrong with the clock, and the honest response
 * to that is a name and a time, not a silent continuation.
 */
export function continuesGroup(prev: GroupCandidate | null, cur: GroupCandidate): boolean {
  if (!prev || prev.blocked || cur.blocked) return false;
  if (cur.reply_to) return false;
  const author = cur.author?.id;
  if (!author || prev.author?.id !== author) return false;
  if (needsDivider(prev, cur)) return false;
  const ms = elapsed(prev, cur);
  return ms !== null && ms >= 0 && ms <= GROUP_WINDOW_MS;
}

/**
 * What a divider says: the DATE. No time.
 *
 * It fires once per day, so the date is the whole content; the time belongs
 * to the messages, every one of which shows its own.
 *
 * [now] is injectable so the relative half ("Today", "Yesterday") is testable
 * without freezing the clock.
 */
export function dividerLabel(iso: string, now: Date = new Date()): string {
  const at = new Date(iso);
  if (Number.isNaN(at.getTime())) return "";
  if (sameDay(at, now)) return "Today";
  const yesterday = new Date(now);
  yesterday.setDate(now.getDate() - 1);
  if (sameDay(at, yesterday)) return "Yesterday";
  return at.toLocaleDateString(
    undefined,
    at.getFullYear() === now.getFullYear()
      ? { month: "long", day: "numeric" }
      : { month: "long", day: "numeric", year: "numeric" },
  );
}
