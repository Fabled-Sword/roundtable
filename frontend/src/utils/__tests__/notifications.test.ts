import { describe, expect, it } from "vitest";
import type { Notification } from "../../api/notifications";
import { isSelfContained, notificationDetail, notificationPhrase } from "../notifications";

// One map serves both the bell and the notifications page. These tests keep
// it honest rather than check English.
describe("notificationPhrase", () => {
  it("avoids the word tag, which already means something else here", () => {
    // `tags` are the purpose labels on threads. A photo names a PERSON, and
    // borrowing the word would collide on screens that show both.
    const phrase = notificationPhrase("photo_tag");
    expect(phrase).not.toMatch(/tag/i);
    expect(phrase).toBe("said you're in a photo");
  });

  it("covers the group and handle kinds rather than falling through", () => {
    for (const kind of ["group_invite", "group_join_approved", "handle_approved"]) {
      expect(notificationPhrase(kind)).not.toBe("sent you a notification");
    }
  });

  it("degrades to something true for a kind it has never heard of", () => {
    // Server kinds outlive client deploys, so an unknown one must read as a
    // plain notification rather than an empty line.
    expect(notificationPhrase("kind_from_the_future")).toBe("sent you a notification");
  });
});

describe("isSelfContained", () => {
  it("suppresses the actor name only where the phrase is a whole sentence", () => {
    // "You earned a new badge" has no actor; prefixing it with a name would
    // read as somebody else having earned it.
    expect(isSelfContained("achievement")).toBe(true);
    expect(isSelfContained("level_up")).toBe(true);
    expect(isSelfContained("photo_tag")).toBe(false);
    expect(isSelfContained("mention")).toBe(false);
  });
});

describe("a reaction", () => {
  it("says what happened without naming the emoji", () => {
    // The list shows one line per item: WHICH emoji is a detail you get by
    // following it, while WHO reacted is what decides whether you bother.
    expect(notificationPhrase("reaction")).toBe("reacted to what you wrote");
    expect(notificationPhrase("gold_star")).toBe("gave you a gold star 🌟");
  });

  it("still needs the actor's name in front of it", () => {
    expect(isSelfContained("reaction")).toBe(false);
  });
});

describe("notificationDetail", () => {
  const row = (kind: string, context?: Notification["context"]): Notification => ({
    id: "n1",
    kind,
    actor: null,
    source_type: "badge",
    source_id: "b1",
    link: "/profile",
    context,
    read: false,
    created_at: "2026-10-17T00:00:00Z",
  });

  it("names the badge that was earned", () => {
    // "You earned a new badge" alone left the reader not knowing what they had
    // achieved.
    const n = row("achievement", { badge: { name: "Novel", icon: "📚", description: "Wrote 100,000 characters" } });
    expect(notificationDetail(n)).toBe("📚 Novel — Wrote 100,000 characters");
    expect(notificationDetail(row("achievement", { badge: { name: "Novel", icon: "📚", description: "" } }))).toBe(
      "📚 Novel",
    );
  });

  it("says the level as the one held now, not the one this row was for", () => {
    expect(notificationDetail(row("level_up", { level: 14 }))).toBe("You're level 14 now");
  });

  it("names the space a Patreon pledge opened or closed", () => {
    const space = { space: { id: "g1", name: "Supporters" } };
    expect(isSelfContained("pledge_granted")).toBe(true);
    expect(notificationDetail(row("pledge_granted", space))).toBe("Supporters");
    expect(notificationDetail(row("pledge_lapsed", space))).toBe("Supporters — no longer one of your spaces");
  });

  it("adds nothing when the server sent no context, such as a deleted badge", () => {
    expect(notificationDetail(row("achievement"))).toBeNull();
  });
});
