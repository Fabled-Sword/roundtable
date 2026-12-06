import { describe, expect, it, vi } from "vitest";
import {
  CAMERA_CONSTRAINTS,
  MAX_BITRATE,
  limitBitrate,
  shareConstraints,
  shareFullMessage,
  shareHint,
} from "../voiceMedia";

// These numbers are the only thing standing between a mesh call and somebody's
// home connection, so the tests are about the RELATIONSHIPS between them rather
// than the literals — a future tune should be free to move a value and not free
// to invert the trade.

describe("camera", () => {
  it("asks for a tile, not a broadcast", () => {
    // 360p15 is a quarter of 720p30's bitrate, and in a mesh that quarter is
    // paid once per viewer.
    expect(CAMERA_CONSTRAINTS.height).toEqual({ ideal: 360 });
    expect(CAMERA_CONSTRAINTS.frameRate).toMatchObject({ ideal: 15 });
  });
});

describe("screen share", () => {
  it("keeps the source resolution for still content", () => {
    // Text has to stay readable; a slide deck has no motion to spend frames on.
    const still = shareConstraints("detail");
    expect(still.width).toBeUndefined();
    expect(still.height).toBeUndefined();
    expect(still.frameRate).toMatchObject({ ideal: 5 });
  });

  it("caps resolution and keeps the framerate for moving content", () => {
    // A game at 10fps reads as broken in a way a soft one does not.
    const moving = shareConstraints("motion");
    expect(moving.height).toEqual({ max: 720 });
    expect(moving.frameRate).toMatchObject({ ideal: 30 });
  });

  it("trades resolution against framerate rather than raising both", () => {
    const still = shareConstraints("detail") as { frameRate: { ideal: number } };
    const moving = shareConstraints("motion") as { frameRate: { ideal: number } };
    // Still content keeps size and spends fewer frames; moving content does the
    // reverse. Raising both is the combination that melts an uplink.
    expect(still.frameRate.ideal).toBeLessThan(moving.frameRate.ideal);
    expect(shareConstraints("detail").height).toBeUndefined();
    expect(shareConstraints("motion").height).toBeDefined();
  });

  it("tells the encoder which trade to make", () => {
    // Unhinted, browsers assume detail — which is why an unhinted game share
    // looks like a slideshow.
    expect(shareHint("motion")).toBe("motion");
    expect(shareHint("detail")).toBe("detail");
  });
});

describe("bitrate ceilings", () => {
  it("rank camera cheapest and moving screen dearest", () => {
    expect(MAX_BITRATE.camera).toBeLessThan(MAX_BITRATE.detail);
    expect(MAX_BITRATE.detail).toBeLessThan(MAX_BITRATE.motion);
  });

  it("keep a face tile under half a megabit", () => {
    // Six of these in a mesh is ~2 Mbps up, which a domestic line survives.
    expect(MAX_BITRATE.camera).toBeLessThanOrEqual(500_000);
  });

  it("are applied to every encoding of a sender", () => {
    const setParameters = vi.fn().mockResolvedValue(undefined);
    const sender = {
      getParameters: () => ({ encodings: [{}, {}] }),
      setParameters,
    } as unknown as RTCRtpSender;

    return limitBitrate(sender, 123).then(() => {
      expect(setParameters).toHaveBeenCalledWith({
        encodings: [{ maxBitrate: 123 }, { maxBitrate: 123 }],
      });
    });
  });

  it("invent an encoding when the sender reports none", () => {
    const setParameters = vi.fn().mockResolvedValue(undefined);
    const sender = {
      getParameters: () => ({}),
      setParameters,
    } as unknown as RTCRtpSender;

    return limitBitrate(sender, 99).then(() => {
      expect(setParameters).toHaveBeenCalledWith({ encodings: [{ maxBitrate: 99 }] });
    });
  });

  it("never fail a call over a ceiling that could not be set", () => {
    // Best-effort by design: an unapplied optimisation is not a reason to drop
    // somebody out of a conversation.
    const sender = {
      getParameters: () => {
        throw new Error("unsupported");
      },
    } as unknown as RTCRtpSender;

    return expect(limitBitrate(sender, 1)).resolves.toBeUndefined();
  });
});

describe("the full message", () => {
  it("names the limit and why it exists", () => {
    // "Couldn't watch" sends somebody looking for a fault. There isn't one —
    // the presenter's connection is carrying every viewer at once.
    expect(shareFullMessage(3)).toContain("3 people");
    expect(shareFullMessage(3)).toContain("presenter's connection");
  });

  it("counts one person as a person", () => {
    expect(shareFullMessage(1)).toContain("1 person can watch");
  });
});
