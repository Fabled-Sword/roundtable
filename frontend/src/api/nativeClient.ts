/**
 * The Android app this instance is offering.
 *
 * An operator's image either bundles a signed APK or it doesn't — CI fetches it
 * from the roundtable-android release at build time (see client/routes.py). The
 * version endpoint 404s when there is none, and that 404 is the switch for every
 * mention of the app in the UI: no APK, no banner, no card, no dead link.
 *
 * Both endpoints need a session, which is why the offer belongs to signed-in
 * members rather than to the login screen — an APK is a lot of bytes to hand to
 * anyone who asks.
 */
import { api } from "./client";

export interface NativeClientRelease {
  /** versionName of the bundled build, e.g. "2026.08.28.1432". A label — it is
   *  never parsed or compared here. */
  version: string;
  /** The ordering key the PHONE decides on (minutes since 2020, stamped at
   *  build time). Declared because this interface is one of three readers of
   *  the same contract and the other two carry it; the web has no use for it,
   *  since nothing here asks whether a build is newer. Null on a build whose
   *  sidecar predates the field. */
  version_code: number | null;
  /** Which channel published it — `dev`, `stable`, or something unexpected.
   *  ABSENT, not blank, when the build cannot say, so read it
   *  as optional rather than defaulting it to a channel it never claimed. */
  channel?: string;
  /** Where to fetch it. Sent by the server rather than assumed here. */
  apk_url: string;
  size_bytes: number;
}

export const nativeClientApi = {
  release: () => api.get<NativeClientRelease>("/api/client/version"),
};
