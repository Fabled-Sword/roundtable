/**
 * What a camera and a shared screen are asked to produce.
 *
 * **These are two different features wearing one word.** A face in a sidebar
 * tile and somebody's screen while they play a game have opposite requirements,
 * and asking for one profile for both is how a call ends up either unreadably
 * soft or too expensive to hold:
 *
 * | | resolution | fps | per viewer |
 * |---|---|---|---|
 * | face | 360p | 15 | 0.25–0.35 Mbps |
 * | screen, still (slides, code) | source | 5 | 0.3–0.8 Mbps |
 * | screen, moving (gameplay) | 720p | 30 | 1.5–3 Mbps |
 *
 * **In a mesh every one of those is paid once PER VIEWER.** That is the whole
 * reason the numbers are conservative and the reason the caps exist: the
 * presenter's uplink, not the server's, is what runs out.
 *
 * The browser adapts DOWN from here on its own — WebRTC's congestion control
 * continuously re-estimates each connection and drops the encode to fit, which
 * is why fluctuating bandwidth needs no transcoding and no special handling.
 * These values are the CEILING, not a promise.
 */

/** What the screen being shared is mostly doing. Picked by the sharer, because
 *  only they know whether they are showing a spreadsheet or a boss fight. */
export type ShareContent = "detail" | "motion";

/** A face in a tile. 360p15 rather than 720p30: on a tile this size nobody can
 *  tell, and it is a quarter of the bitrate — which in a mesh is a quarter
 *  paid N times over. */
export const CAMERA_CONSTRAINTS: MediaTrackConstraints = {
  width: { ideal: 640 },
  height: { ideal: 360 },
  frameRate: { ideal: 15, max: 24 },
};

/**
 * Screen capture, by what is on the screen.
 *
 * Still content keeps the source resolution and drops to 5fps — text has to
 * stay readable and a slide that changes twice a minute wastes every other
 * frame. Moving content caps resolution at 720p and keeps 30fps, because a
 * game at 10fps reads as broken in a way a soft one does not.
 */
export function shareConstraints(content: ShareContent): MediaTrackConstraints {
  return content === "detail"
    ? { frameRate: { ideal: 5, max: 10 } }
    : { width: { max: 1280 }, height: { max: 720 }, frameRate: { ideal: 30, max: 30 } };
}

/** The hint that tells the encoder which trade to make. Without it the browser
 *  guesses, and it guesses "detail" — which is why an unhinted game share looks
 *  like a slideshow. */
export function shareHint(content: ShareContent): "detail" | "motion" {
  return content;
}

/** Upper bounds handed to the sender, in bits per second. The encoder stays
 *  under these and drops further whenever the connection says so. */
export const MAX_BITRATE = {
  camera: 400_000,
  detail: 800_000,
  motion: 2_500_000,
} as const;

/**
 * Cap what a sender will spend on a track.
 *
 * Applied per RTCRtpSender, so in a mesh the ceiling is per PEER and the total
 * is this times the number of people watching. Which is the arithmetic the
 * viewer cap exists to bound.
 *
 * Silently does nothing where `setParameters` is unsupported or the sender has
 * gone away mid-call — a bitrate ceiling is an optimisation, and failing to
 * apply one is not a reason to fail the call.
 */
export async function limitBitrate(sender: RTCRtpSender, bps: number): Promise<void> {
  try {
    const params = sender.getParameters();
    if (!params.encodings?.length) params.encodings = [{}];
    for (const encoding of params.encodings) encoding.maxBitrate = bps;
    await sender.setParameters(params);
  } catch {
    // See above: best-effort by design.
  }
}

/**
 * How many people may watch a share, and what to say when that is reached.
 *
 * The message names the limit and why it exists. "Couldn't watch" would send
 * somebody looking for a fault; the truth is that a person's home connection is
 * carrying every viewer at once, and there is no fault to find.
 */
export function shareFullMessage(limit: number): string {
  const people = limit === 1 ? "1 person" : `${limit} people`;
  return `${people} can watch at once — that's all the presenter's connection can carry.`;
}
