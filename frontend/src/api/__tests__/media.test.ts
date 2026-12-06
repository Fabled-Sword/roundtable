import { describe, expect, it } from "vitest";
import { describePhoto, renditionUrl, type MediaAsset } from "../media";

function asset(over: Partial<MediaAsset> = {}): MediaAsset {
  return {
    id: "a1",
    kind: "image",
    mime: "image/webp",
    width: 2000,
    height: 1000,
    renditions: { "320": "/media/a_320.webp", "800": "/media/a_800.webp", "1600": "/media/a_1600.webp" },
    source: "shared",
    visibility: "members",
    created_at: "2026-08-05T12:00:00+00:00",
    ...over,
  };
}

describe("renditionUrl", () => {
  it("picks the smallest rendition at or above what was asked for", () => {
    expect(renditionUrl(asset(), 320)).toBe("/media/a_320.webp");
    expect(renditionUrl(asset(), 800)).toBe("/media/a_800.webp");
  });

  it("rounds up rather than serving something too small", () => {
    expect(renditionUrl(asset(), 400)).toBe("/media/a_800.webp");
  });

  // A photo smaller than the largest target has fewer renditions, so asking for
  // 1600 has to degrade instead of returning undefined and rendering a broken
  // image.
  it("falls back to the largest available when the ask is too big", () => {
    const small = asset({ renditions: { "320": "/media/s_320.webp" } });
    expect(renditionUrl(small, 1600)).toBe("/media/s_320.webp");
  });

  it("returns empty string when there are no renditions at all", () => {
    expect(renditionUrl(asset({ renditions: {} }), 320)).toBe("");
  });
});

describe("describePhoto", () => {
  it("names where a photo came from", () => {
    expect(describePhoto(asset({ source: "direct" }))).toMatch(/^Uploaded /);
    expect(describePhoto(asset({ source: "shared" }))).toMatch(/^Shared /);
  });

  it("drops the date when there isn't one", () => {
    expect(describePhoto(asset({ source: "direct", created_at: null }))).toBe("Uploaded");
  });
});
