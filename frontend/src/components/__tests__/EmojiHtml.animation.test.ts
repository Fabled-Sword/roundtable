import { describe, it, expect, vi, beforeEach } from "vitest";
import { mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";

// EmojiHtml reaches for a router and two API modules on import. None of them
// participate in what is under test here — the animation affordance is pure DOM
// decoration over server-rendered markup — so they are stubbed rather than
// stood up.
vi.mock("vue-router", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("../../api/links", () => ({ fetchLinkEmbed: vi.fn() }));
vi.mock("../../api/media", () => ({
  transcodeApi: {
    retry: vi.fn(),
    discard: vi.fn(),
    // The owner's disclosure fetches this. Resolved rather than left undefined
    // so the reason pass runs its real path — a rejection would exercise only
    // the branch that adds nothing.
    reason: vi.fn(async () => ({
      data: { id: "c1", state: "failed", error: "The file could not be read as an animation.", retryable: true },
    })),
  },
}));

import EmojiHtml from "../EmojiHtml.vue";

/** The markup posts/render.py emits for a picture that has an animation. */
const ANIMATED =
  '<span class="rt-anim" data-animated="1">' +
  '<img src="/media/2026/08/a_800.webp" alt="a cat" data-animated="/media/2026/08/a_anim.webp">' +
  "</span>";

/** A picture with no animation at all — the overwhelmingly common case. */
const STILL = '<img src="/media/2026/08/b_800.webp" alt="a hill">';

/** An upload whose animation could not be produced.
 *
 * Note what is NOT in it: an `<img>`. A failed transcode is a failed upload and
 * the still is withheld, because showing it would imply something went right.
 * This is
 * the exact markup posts/render.py emits in its place. */
const FAILED =
  '<span class="rt-hold" data-transcode="failed" data-media-id="c1">' +
  '<span class="rt-hold-mark" aria-hidden="true"></span>' +
  '<span class="rt-hold-label">This animation could not be prepared</span>' +
  "</span>";

/** One still being converted. Also no picture — a spinner holding its shape. */
const PENDING =
  '<span class="rt-hold" data-transcode="pending" data-media-id="p1" style="aspect-ratio:4/3;width:320px">' +
  '<span class="rt-hold-mark" aria-hidden="true"></span>' +
  '<span class="rt-hold-label">Preparing this animation…</span>' +
  "</span>";

/** An animation nobody has agreed to look at yet. */
const COVERED =
  '<span class="rt-anim" data-animated="1">' +
  '<img src="/media/2026/08/d_800.webp" alt="a twist" class="spoiler" role="button" tabindex="0"' +
  ' data-animated="/media/2026/08/d_anim.webp">' +
  "</span>";

/** Mount one body. `own` and `autoplay` are the two per-viewer facts the
 *  server cannot put in `body_html`, so they are what these tests vary. */
const mountBody = (html: string, extra: { own?: boolean; autoplay?: boolean } = {}) =>
  mount(EmojiHtml, {
    props: { html, ...extra },
    global: { plugins: [createPinia()] },
  });

beforeEach(() => setActivePinia(createPinia()));

/** Let the owner-only reason fetch settle — it is fired from `onMounted` and
 *  awaited, so its DOM lands several microtasks later. Counted generously
 *  rather than exactly: the number depends on how many awaits the request path
 *  happens to have, which is not what any of these tests are about. */
const flush = async () => {
  for (let i = 0; i < 6; i++) await Promise.resolve();
};

describe("a still picture", () => {
  it("gets no badge and no button — nothing is being withheld from it", () => {
    const w = mountBody(STILL);
    expect(w.find(".rt-anim").exists()).toBe(false);
    expect(w.find(".rt-anim-play").exists()).toBe(false);
  });

  it("stays still even inside the autoplay window", () => {
    const w = mountBody(STILL, { autoplay: true });
    expect(w.find(".rt-anim-play").exists()).toBe(false);
    expect(w.find("img").attributes("src")).toContain("b_800.webp");
  });
});

describe("a paused animation", () => {
  it("offers a real button, labelled for someone who cannot see the glyph", () => {
    const btn = mountBody(ANIMATED).find(".rt-anim-play");
    expect(btn.exists()).toBe(true);
    expect(btn.attributes("type")).toBe("button");
    expect(btn.attributes("aria-label")).toBe("Play this animation");
    // The glyph is decoration next to that label, not a second reading of it.
    expect(btn.find("[aria-hidden='true']").text()).toBe("▶ GIF");
  });

  it("does not start on its own outside the window", () => {
    const w = mountBody(ANIMATED);
    expect(w.find("img").attributes("src")).toContain("a_800.webp");
    expect(w.find(".rt-anim").classes()).not.toContain("is-playing");
  });

  it("plays when the picture is clicked, not only the button", async () => {
    // The gesture rule: on a phone the badge is a small target inside a large
    // one, so the whole paused picture plays.
    const w = mountBody(ANIMATED);
    await w.find("img").trigger("click");
    expect(w.find("img").attributes("src")).toContain("a_anim.webp");
    expect(w.find(".rt-anim").classes()).toContain("is-playing");
  });

  it("takes its button away once it is playing", async () => {
    const w = mountBody(ANIMATED);
    await w.find("img").trigger("click");
    expect(w.find(".rt-anim-play").exists()).toBe(false);
  });
});

describe("the autoplay window", () => {
  it("starts the animation without being asked", async () => {
    const w = mountBody(ANIMATED, { autoplay: true });
    await w.vm.$nextTick();
    expect(w.find("img").attributes("src")).toContain("a_anim.webp");
    expect(w.find(".rt-anim").classes()).toContain("is-playing");
  });

  it("shows no play button for something already playing", async () => {
    const w = mountBody(ANIMATED, { autoplay: true });
    await w.vm.$nextTick();
    expect(w.find(".rt-anim-play").exists()).toBe(false);
  });
});

describe("an upload that could not be converted", () => {
  it("lands no picture at all, so nothing implies it worked", () => {
    const w = mountBody(FAILED, { autoplay: true });
    expect(w.find("img").exists()).toBe(false);
    expect(w.find(".rt-hold").attributes("data-transcode")).toBe("failed");
    expect(w.find(".rt-anim-play").exists()).toBe(false);
  });

  it("keeps the owner's controls to the owner", () => {
    expect(mountBody(FAILED).find(".rt-anim-actions").exists()).toBe(false);
    expect(mountBody(FAILED, { own: true }).find(".rt-anim-actions").exists()).toBe(true);
  });

  it("shows the owner why, and nobody else", async () => {
    // The reason is a separate owner-only fetch precisely because body_html is
    // built once for the whole room. A reader who is not the owner must not
    // even ASK for it — so the assertion is on the call, not just the DOM.
    const { transcodeApi } = await import("../../api/media");
    vi.mocked(transcodeApi.reason).mockClear();

    const other = mountBody(FAILED);
    await flush();
    expect(transcodeApi.reason).not.toHaveBeenCalled();
    expect(other.find(".rt-hold-why").exists()).toBe(false);

    const owner = mountBody(FAILED, { own: true });
    await flush();
    expect(transcodeApi.reason).toHaveBeenCalledWith("c1");
    expect(owner.find(".rt-hold-reason").text()).toContain("could not be read");
    // The half that is actionable for somebody the decoder's words mean
    // nothing to.
    expect(owner.find(".rt-hold-why").text()).toContain("ask an admin");
  });

  it("offers to remove it — the upload, not just the offer to animate", async () => {
    const { transcodeApi } = await import("../../api/media");
    const w = mountBody(FAILED, { own: true });
    await flush();

    const buttons = w.findAll(".rt-anim-actions button");
    expect(buttons.map((b) => b.text())).toEqual(["Try again", "Remove"]);
    await buttons[1].trigger("click");
    await flush();

    expect(transcodeApi.discard).toHaveBeenCalledWith("c1");
    // Gone from the transcript on the spot. The server's re-render drops the
    // node from the body, but that arrives later and the member pressed a
    // button now.
    expect(w.find(".rt-hold").exists()).toBe(false);
  });
});

describe("an upload still being converted", () => {
  it("holds a spinner rather than shipping the still", () => {
    const w = mountBody(PENDING, { own: true, autoplay: true });
    expect(w.find("img").exists()).toBe(false);
    expect(w.find(".rt-hold-mark").exists()).toBe(true);
    // No controls: there is nothing to retry or remove until it has finished
    // failing, and a button offering either would be guessing.
    expect(w.find(".rt-anim-actions").exists()).toBe(false);
  });
});

describe("a spoilered animation", () => {
  it("offers nothing to press while it is still covered", () => {
    // The cover is on the <img>; a play button would be its SIBLING, so a
    // reader could start it without ever uncovering it. Withheld until then.
    const w = mountBody(COVERED);
    expect(w.find(".rt-anim-play").exists()).toBe(false);
  });

  it("does not autoplay inside the window either", async () => {
    const w = mountBody(COVERED, { autoplay: true });
    await w.vm.$nextTick();
    expect(w.find("img").attributes("src")).toContain("d_800.webp");
    expect(w.find(".rt-anim").classes()).not.toContain("is-playing");
  });

  it("earns its button on the click that uncovers it", async () => {
    const w = mountBody(COVERED);
    await w.find("img").trigger("click");
    expect(w.find("img").classes()).toContain("revealed");
    // Uncovering is the whole of that first click — it does not also play.
    expect(w.find(".rt-anim").classes()).not.toContain("is-playing");
    expect(w.find(".rt-anim-play").exists()).toBe(true);
  });

  it("plays on the click after that", async () => {
    const w = mountBody(COVERED);
    await w.find("img").trigger("click");
    await w.find("img").trigger("click");
    expect(w.find("img").attributes("src")).toContain("d_anim.webp");
  });
});
