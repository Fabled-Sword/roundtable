import { describe, expect, it } from "vitest";
import { docHasContent } from "../docContent";

describe("docHasContent", () => {
  it("rejects the docs that render as a blank message", () => {
    // The middle case is the one that shipped blank messages: TipTap's own
    // isEmpty says a lone space is not empty, and it renders as nothing.
    expect(docHasContent({ type: "doc", content: [] })).toBe(false);
    expect(docHasContent({ type: "doc", content: [{ type: "paragraph" }] })).toBe(false);
    expect(
      docHasContent({
        type: "doc",
        content: [{ type: "paragraph", content: [{ type: "text", text: "   \n" }] }],
      }),
    ).toBe(false);
  });

  it("accepts text, and nodes that are content without any text", () => {
    const doc = (child: unknown) => ({ type: "doc", content: [child] });
    expect(docHasContent(doc({ type: "paragraph", content: [{ type: "text", text: "hi" }] }))).toBe(true);
    // An image with no caption IS the message.
    expect(docHasContent(doc({ type: "image", attrs: { mediaId: "m1" } }))).toBe(true);
    expect(docHasContent(doc({ type: "linkCard", attrs: { url: "https://example.com" } }))).toBe(true);
    expect(docHasContent(doc({ type: "mention", attrs: { id: "u1" } }))).toBe(true);
  });

  it("survives junk instead of a doc", () => {
    expect(docHasContent(null)).toBe(false);
    expect(docHasContent("doc")).toBe(false);
    expect(docHasContent({ type: "doc", content: "not an array" })).toBe(false);
  });
});
