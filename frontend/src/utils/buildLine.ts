/**
 * What the rail's foot says about the build that is answering.
 *
 * A util rather than three lines inside ChannelSidebar, for the reason
 * `autoplayWindow` and `diskWarning` are utils: it is a policy with edges — two
 * optional fields and a genuine "cannot say" — and edges belong somewhere they
 * can be pinned.
 *
 * The edge that matters is that there are THREE states, not two. "Config has not
 * arrived" and "config arrived and this build cannot say" look identical if you
 * only check for a falsy version, and they are not the same claim: the first is
 * ignorance about the answer, the second IS the answer.
 */

/** What a build that cannot name itself is called. Rendered rather than hidden:
 *  with no version image tags, this self-report is the only answer to "which
 *  build is this", so a build that cannot say should say so. */
export const UNKNOWN_VERSION = "unknown";

export interface BuildIdentity {
  version?: string;
  channel?: string;
}

/**
 * The line to render, or "" to render nothing at all.
 *
 * Pass `null` before config has loaded — the result is empty, because flashing
 * "unknown" during a fetch would be the app reporting a fault it has not found.
 *
 * Once [config] is present the version is always shown, falling back to
 * [UNKNOWN_VERSION]. The channel is appended only when the build actually
 * claims one: absent means "cannot say", and inventing
 * "stable" for a build that never said it is worse than saying nothing.
 * Whatever it does claim is passed through verbatim rather than checked against
 * a list, so a surprising channel is visible instead of quietly dropped.
 */
export function buildLine(config: BuildIdentity | null | undefined): string {
  if (!config) return "";
  const version = config.version?.trim() || UNKNOWN_VERSION;
  const channel = config.channel?.trim();
  return channel ? `${version} · ${channel}` : version;
}
