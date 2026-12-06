/**
 * Whether this instance has an Android app to offer, and whether to offer it.
 *
 * Shared module state rather than per-component: the banner and the settings
 * card ask the same question, and asking it twice would fetch twice and could
 * leave the two disagreeing about a dismissal.
 */
import { computed, ref } from "vue";
import { nativeClientApi, type NativeClientRelease } from "../api/nativeClient";
import { readJson, writeJson } from "../utils/localStore";

// Per-device and per-browser, with no server meaning — exactly what localStore
// is for, rather than a cookie. The one thing a cookie can do that this can't
// is be read server-side, and nothing on the server renders this banner. A
// cookie would ride on every request forever to buy that nothing.
const DISMISS_KEY = "rt:android-app-offer-dismissed";

const release = ref<NativeClientRelease | null>(null);
const dismissed = ref(readJson(DISMISS_KEY, false));
// One attempt per page load. A 404 here is the normal answer on an instance
// that bundled no APK, so retrying it would be pure noise in the log.
let asked = false;

/** True on Android phones and tablets. Not a security boundary — it decides
 *  whether an offer is useful, and being wrong costs a banner nobody wanted. */
export function isAndroid(): boolean {
  return /android/i.test(navigator.userAgent);
}

export function useNativeApp() {
  async function load(): Promise<void> {
    if (asked) return;
    asked = true;
    try {
      release.value = (await nativeClientApi.release()).data;
    } catch {
      // 404 = this image bundles no APK; 401 = signed out. Both mean "there is
      // nothing to offer", and neither is worth a word to anyone.
      release.value = null;
    }
  }

  function dismiss(): void {
    dismissed.value = true;
    writeJson(DISMISS_KEY, true);
  }

  return {
    /** The bundled build, or null when this instance has none. A null here is
     *  the single switch for every mention of the app: the settings card keys
     *  straight off it, on any platform, because people do sideload from a
     *  desktop. */
    release,
    /** …and this is a phone that could run it, and nobody has waved it away. */
    shouldOffer: computed(() => release.value !== null && !dismissed.value && isAndroid()),
    load,
    dismiss,
  };
}
