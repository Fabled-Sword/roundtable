import { describe, expect, it } from "vitest";
import type { RosterUser } from "../../api/presence";
import { lastSeenLabel, lastSeenMs } from "../presence";

// The label is now drawn in four places instead of two, so the
// boundaries are worth pinning down rather than eyeballing in one of them.

const NOW = Date.parse("2026-08-24T12:00:00Z");

function seen(at: string | null): RosterUser {
  return { last_seen_at: at } as RosterUser;
}

describe("lastSeenLabel", () => {
  it("reads as minutes, then hours, then a date", () => {
    expect(lastSeenLabel(seen("2026-08-24T11:52:00Z"), NOW)).toBe("Away 8m");
    expect(lastSeenLabel(seen("2026-08-24T09:00:00Z"), NOW)).toBe("Away 3h");
    expect(lastSeenLabel(seen("2026-08-20T09:00:00Z"), NOW)).toMatch(/^Last seen /);
  });

  it("crosses each boundary at the right moment", () => {
    // 59 minutes is still minutes; 60 is an hour. The off-by-one here shows
    // somebody "Away 60m" for a whole minute.
    expect(lastSeenLabel(seen("2026-08-24T11:01:00Z"), NOW)).toBe("Away 59m");
    expect(lastSeenLabel(seen("2026-08-24T11:00:00Z"), NOW)).toBe("Away 1h");
    // Past 12 hours it stops counting up and names the moment instead.
    expect(lastSeenLabel(seen("2026-08-24T01:00:00Z"), NOW)).toBe("Away 11h");
    expect(lastSeenLabel(seen("2026-08-24T00:00:00Z"), NOW)).toMatch(/^Last seen /);
  });

  it("says something definite when there is nothing to say", () => {
    expect(lastSeenLabel(seen(null), NOW)).toBe("Never seen");
    expect(lastSeenLabel(seen("2026-08-24T11:59:40Z"), NOW)).toBe("Just now");
  });

  it("ages as the clock moves rather than freezing at first render", () => {
    // `now` is a parameter for this reason — the same property the phone's
    // frozen timestamps turned on.
    const u = seen("2026-08-24T11:52:00Z");
    expect(lastSeenLabel(u, NOW)).toBe("Away 8m");
    expect(lastSeenLabel(u, NOW + 60 * 60 * 1000)).toBe("Away 1h");
  });
});

describe("lastSeenMs", () => {
  it("sorts the never-seen last rather than first", () => {
    // 0 for null is load-bearing: a large fallback would float accounts that
    // have never signed in to the top of the offline list.
    expect(lastSeenMs(seen(null))).toBe(0);
    expect(lastSeenMs(seen("2026-08-24T09:00:00Z"))).toBeGreaterThan(0);
  });
});
