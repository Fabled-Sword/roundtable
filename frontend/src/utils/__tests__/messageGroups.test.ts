import { describe, it, expect } from "vitest";
import {
  continuesGroup,
  needsDivider,
  dividerLabel,
  isPause,
  GROUP_WINDOW_MS,
  PAUSE_MS,
} from "../messageGroups";

const at = (iso: string, authorId: string | null = "ana", extra: Record<string, unknown> = {}) => ({
  created_at: iso,
  author: authorId ? { id: authorId } : null,
  ...extra,
});

// A fixed base so the arithmetic below is readable: 2026-08-20, 14:00 UTC.
const BASE = Date.parse("2026-08-20T14:00:00Z");
const plus = (ms: number, authorId: string | null = "ana", extra: Record<string, unknown> = {}) =>
  at(new Date(BASE + ms).toISOString(), authorId, extra);

// Midnight is a LOCAL boundary, and so is the rule under test. Building these
// from local components keeps the crossing real wherever the suite runs — a
// fixed UTC instant is only near midnight in one timezone.
const local = (y: number, mo: number, d: number, h: number, mi: number, s = 0) =>
  at(new Date(y, mo - 1, d, h, mi, s).toISOString());

describe("continuesGroup", () => {
  it("groups the same person speaking twice inside the window", () => {
    expect(continuesGroup(plus(0), plus(30_000))).toBe(true);
  });

  it("breaks once the window is past", () => {
    expect(continuesGroup(plus(0), plus(GROUP_WINDOW_MS + 1))).toBe(false);
  });

  it("keeps the exact boundary inside the group", () => {
    expect(continuesGroup(plus(0), plus(GROUP_WINDOW_MS))).toBe(true);
  });

  it("breaks when somebody else speaks", () => {
    expect(continuesGroup(plus(0, "ana"), plus(1000, "boris"))).toBe(false);
  });

  it("never groups under the first message in the window", () => {
    expect(continuesGroup(null, plus(0))).toBe(false);
  });

  // A reply brings its own quoted header and reads as a new turn, even when the
  // same person just spoke.
  it("breaks on a reply", () => {
    expect(continuesGroup(plus(0), plus(1000, "ana", { reply_to: { id: "x" } }))).toBe(false);
  });

  // The placeholder row has no name of its own, so it can neither join a group
  // nor lend its name to the next message.
  it("breaks on either side of a blocked author", () => {
    expect(continuesGroup(plus(0, "ana", { blocked: true }), plus(1000))).toBe(false);
    expect(continuesGroup(plus(0), plus(1000, "ana", { blocked: true }))).toBe(false);
  });

  // An unknown author must never silently inherit the name above it — that
  // would attribute a system message to whoever last spoke.
  it("breaks when the author is unknown, even twice in a row", () => {
    expect(continuesGroup(plus(0, null), plus(1000, null))).toBe(false);
  });

  it("does not group across a divider, even well inside the window", () => {
    // Forty seconds apart, but across midnight: the divider wins.
    expect(continuesGroup(local(2026, 8, 20, 23, 59, 30), local(2026, 8, 21, 0, 0, 10))).toBe(false);
  });

  // Clock skew: the honest response is a name and a time, not a silent
  // continuation under a message that claims to be newer.
  it("breaks on an out-of-order pair", () => {
    expect(continuesGroup(plus(30_000), plus(0))).toBe(false);
  });

  it("breaks rather than guessing when a timestamp is unparseable", () => {
    expect(continuesGroup(at("not a date"), plus(0))).toBe(false);
    expect(continuesGroup(plus(0), at("not a date"))).toBe(false);
  });
});

describe("needsDivider", () => {
  it("says nothing before the first message — that edge is the fetch, not a gap", () => {
    expect(needsDivider(null, plus(0))).toBe(false);
  });

  it("stays quiet through an ordinary back-and-forth", () => {
    expect(needsDivider(plus(0), plus(5 * 60_000))).toBe(false);
  });

  // A divider here would draw several rules a day in a quiet room, each
  // labelled with a full date and time, to say "still Wednesday". The pause is
  // legible from the messages' own clock times.
  it("stays quiet through a long silence inside one day", () => {
    expect(needsDivider(local(2026, 8, 20, 9, 0), local(2026, 8, 20, 21, 30))).toBe(false);
  });

  // The one case where a reader silently misdates a message.
  it("marks a short gap that crosses midnight", () => {
    expect(needsDivider(local(2026, 8, 20, 23, 59, 30), local(2026, 8, 21, 0, 0, 10))).toBe(true);
  });
});

describe("dividerLabel", () => {
  const now = new Date(BASE);

  // The DATE, with no time on it: one divider per day now, and the time of day
  // lives on every message instead.
  it("names the day and nothing else", () => {
    expect(dividerLabel(new Date(BASE).toISOString(), now)).toBe("Today");
  });

  it("names yesterday", () => {
    expect(dividerLabel(new Date(BASE - 24 * 3600_000).toISOString(), now)).toBe("Yesterday");
  });

  it("carries no clock time, which is the message's job", () => {
    const label = dividerLabel(new Date(2026, 2, 4, 14, 30).toISOString(), now);
    expect(label).not.toMatch(/\d:\d\d/);
    expect(label).not.toMatch(/\bat\b/);
  });

  it("drops the year within this year and keeps it beyond", () => {
    const thisYear = dividerLabel(new Date(2026, 2, 4, 14, 0).toISOString(), now);
    const lastYear = dividerLabel(new Date(2025, 2, 4, 14, 0).toISOString(), now);
    expect(thisYear).not.toMatch(/2026/);
    expect(lastYear).toMatch(/2025/);
  });

  it("is empty rather than 'Invalid Date' when the timestamp is junk", () => {
    expect(dividerLabel("not a date", now)).toBe("");
  });
});

describe("isPause", () => {
  it("marks an hour's silence on the same day", () => {
    expect(isPause(local(2026, 8, 20, 9, 0), local(2026, 8, 20, 10, 0))).toBe(true);
  });

  it("leaves a shorter silence alone", () => {
    expect(isPause(plus(0), plus(PAUSE_MS - 60_000))).toBe(false);
  });

  it("leaves a change of date to the divider", () => {
    expect(isPause(local(2026, 8, 20, 22, 0), local(2026, 8, 21, 9, 0))).toBe(false);
  });

  it("has nothing to say about the first message loaded", () => {
    expect(isPause(null, plus(0))).toBe(false);
  });
});
