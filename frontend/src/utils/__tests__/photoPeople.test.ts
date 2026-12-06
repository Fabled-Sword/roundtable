import { describe, expect, it } from "vitest";
import { ApiError } from "../../api/client";
import { addPersonMessage, removalWarning } from "../photoPeople";

describe("addPersonMessage", () => {
  it("explains the permanent refusal, and which kind it is", () => {
    // The only refusal worth distinguishing: "they took themselves out" and
    // "someone took them out" call for different things next.
    const self = addPersonMessage(new ApiError(409, { error: "removed_from_photo", self_removed: true }));
    const other = addPersonMessage(new ApiError(409, { error: "removed_from_photo", self_removed: false }));
    expect(self).toContain("took themselves out");
    expect(other).toContain("were removed");
    for (const msg of [self, other]) expect(msg).toContain("can’t be added back");
  });

  it("keeps 'no such person' and 'they can't see it' in one answer", () => {
    // Told apart, the endpoint would answer membership questions about private
    // rooms one name at a time. The copy must not undo what the API withholds.
    const msg = addPersonMessage(new ApiError(403, { error: "cannot_add" }));
    expect(msg).toBe("They can’t be added to this photo.");
    expect(msg).not.toMatch(/exist|member|room|group|channel/i);
  });

  it("names the harmless case plainly", () => {
    expect(addPersonMessage(new ApiError(409, { error: "already_added" }))).toContain("already in this photo");
  });

  it("degrades for anything else, including a network failure", () => {
    // A thrown TypeError from fetch isn't an ApiError and has no body.
    expect(addPersonMessage(new TypeError("network"))).toBe("Couldn’t add them. Try again.");
    expect(addPersonMessage(new ApiError(500, null))).toBe("Couldn’t add them. Try again.");
    expect(addPersonMessage(new ApiError(400, { error: "kind_from_the_future" }))).toBe(
      "Couldn’t add them. Try again.",
    );
  });
});

describe("removalWarning", () => {
  it("says the removal can't be undone, whoever is doing it", () => {
    // The tombstone is the entire consent model. Both warnings have to make
    // clear that nobody can put the name back — including the person clicking,
    // who might reasonably assume they can fix a mistake.
    for (const self of [true, false]) {
      expect(removalWarning(self)).toContain("won’t be able to be added back");
      expect(removalWarning(self)).toContain("anyone");
    }
    expect(removalWarning(true)).toMatch(/^You/);
    expect(removalWarning(false)).toMatch(/^They/);
  });
});
