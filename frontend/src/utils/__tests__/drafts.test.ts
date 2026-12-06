import { beforeEach, describe, expect, it } from "vitest";
import { clearDraft, loadDraft, pruneDrafts, saveDraft } from "../drafts";
import type { TipTapDoc } from "../../api/posts";

// A draft is a promise that leaving a room doesn't throw away what you typed.
// Every case here is one that breaks that promise quietly.

function doc(text: string): TipTapDoc {
  return {
    type: "doc",
    content: [{ type: "paragraph", content: text ? [{ type: "text", text }] : [] }],
  } as unknown as TipTapDoc;
}

describe("drafts", () => {
  beforeEach(() => localStorage.clear());

  it("keeps a half-written message and hands it back", () => {
    saveDraft("room-1", doc("half a thought"));
    expect(loadDraft("room-1")).toEqual(doc("half a thought"));
  });

  it("keeps them apart per room", () => {
    saveDraft("room-1", doc("for one"));
    saveDraft("room-2", doc("for two"));
    expect(loadDraft("room-1")).toEqual(doc("for one"));
    expect(loadDraft("room-2")).toEqual(doc("for two"));
  });

  it("stores nothing for an empty composer", () => {
    // Otherwise every room ever opened keeps a draft forever, and restoring one
    // is a no-op that still costs a read on every open.
    saveDraft("room-1", doc(""));
    expect(loadDraft("room-1")).toBeNull();
  });

  it("clears what was there when the composer empties", () => {
    saveDraft("room-1", doc("typed then deleted"));
    saveDraft("room-1", doc(""));
    expect(loadDraft("room-1")).toBeNull();
  });

  it("forgets a draft once it has been sent", () => {
    saveDraft("room-1", doc("sent"));
    clearDraft("room-1");
    expect(loadDraft("room-1")).toBeNull();
  });

  it("survives storage holding something that isn't a draft", () => {
    localStorage.setItem("rt.draft.room-1", "{not json");
    expect(loadDraft("room-1")).toBeNull();
  });

  it("drops drafts for rooms you are no longer in, and only those", () => {
    saveDraft("stays", doc("still a member"));
    saveDraft("left", doc("wrote this then left"));
    localStorage.setItem("rt_theme", "dark");

    pruneDrafts(["stays"]);

    expect(loadDraft("stays")).toEqual(doc("still a member"));
    expect(loadDraft("left")).toBeNull();
    // Prefix-scoped: it must not sweep somebody else's key.
    expect(localStorage.getItem("rt_theme")).toBe("dark");
  });
});
