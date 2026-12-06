import { describe, it, expect } from "vitest";
import { buildLine, UNKNOWN_VERSION } from "../buildLine";

describe("before config has arrived", () => {
  it("renders nothing rather than a guess", () => {
    // The distinction the whole util exists for: not having asked yet is not
    // the same claim as having asked and been told nothing. Flashing "unknown"
    // mid-fetch would be the app reporting a fault it has not found.
    expect(buildLine(null)).toBe("");
    expect(buildLine(undefined)).toBe("");
  });
});

describe("a build that names itself", () => {
  it("shows the version and the channel", () => {
    expect(buildLine({ version: "2026.08.28.1634", channel: "dev" })).toBe("2026.08.28.1634 · dev");
  });

  it("shows the version alone when no channel is claimed", () => {
    // Absent means "cannot say". Inventing "stable" for a build that
    // never said it is worse than saying nothing about the channel.
    expect(buildLine({ version: "2026.08.28.1634" })).toBe("2026.08.28.1634");
  });

  it("passes an unexpected channel through verbatim", () => {
    // Not validated against a list of known channels. A build claiming
    // something surprising is more useful shown than silently dropped — every
    // bug in this area has been something going quiet.
    expect(buildLine({ version: "2026.08.28.1634", channel: "canary" })).toBe("2026.08.28.1634 · canary");
  });
});

describe("a build that cannot say", () => {
  it("says so, rather than rendering an empty line", () => {
    // With no version image tags, this self-report is the ONLY answer to "which
    // build is this". A blank would read as "nothing to report" when the real
    // content is "I don't know".
    expect(buildLine({})).toBe(UNKNOWN_VERSION);
  });

  it("treats a blank or whitespace version as unknown", () => {
    expect(buildLine({ version: "" })).toBe(UNKNOWN_VERSION);
    expect(buildLine({ version: "   " })).toBe(UNKNOWN_VERSION);
  });

  it("still reports the channel it does know", () => {
    // Half an answer beats none: "unknown · dev" at least says which lane built
    // the thing that cannot name itself.
    expect(buildLine({ channel: "dev" })).toBe("unknown · dev");
  });

  it("ignores a blank channel rather than trailing a separator", () => {
    expect(buildLine({ version: "2026.08.28.1634", channel: "  " })).toBe("2026.08.28.1634");
  });
});
