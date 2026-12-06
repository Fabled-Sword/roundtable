import { beforeEach, describe, expect, it, vi } from "vitest";

// Every case here is a way the app offer becomes a nuisance instead of a
// courtesy: nagging someone who said no, offering an Android build to a
// desktop, or — the worst one — advertising an app on an instance that doesn't
// bundle a build, where the button leads nowhere.

const get = vi.fn();
vi.mock("../../api/client", () => ({ api: { get: (...args: unknown[]) => get(...args) } }));

const RELEASE = { version: "2026.08.10.412", apk_url: "/api/client/apk", size_bytes: 24_000_000 };

function pretendUserAgent(ua: string) {
  Object.defineProperty(navigator, "userAgent", { value: ua, configurable: true });
}

// The composable holds module state on purpose — one fetch shared by the banner
// and the settings card — so each case needs a fresh module, not a fresh call.
async function freshModule() {
  vi.resetModules();
  return import("../useNativeApp");
}

const ANDROID = "Mozilla/5.0 (Linux; Android 14; Pixel) AppleWebKit/537.36";
const DESKTOP = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36";

describe("useNativeApp", () => {
  beforeEach(() => {
    localStorage.clear();
    get.mockReset();
    get.mockResolvedValue({ data: RELEASE });
    pretendUserAgent(ANDROID);
  });

  it("offers the app on an Android phone once it knows there is one", async () => {
    const { useNativeApp } = await freshModule();
    const app = useNativeApp();

    expect(app.shouldOffer.value).toBe(false); // nothing known yet — no flash
    await app.load();

    expect(app.shouldOffer.value).toBe(true);
    expect(app.release.value).toEqual(RELEASE);
  });

  it("says nothing at all when the instance bundles no build", async () => {
    // The 404 this endpoint returns on an image without an APK. Every mention of
    // the app keys off `release`, so this has to leave it null.
    get.mockRejectedValue(new Error("no_client_apk"));
    const { useNativeApp } = await freshModule();
    const app = useNativeApp();

    await app.load();

    expect(app.release.value).toBeNull();
    expect(app.shouldOffer.value).toBe(false);
  });

  it("doesn't offer an Android build to a desktop browser", async () => {
    pretendUserAgent(DESKTOP);
    const { useNativeApp } = await freshModule();
    const app = useNativeApp();

    await app.load();

    expect(app.shouldOffer.value).toBe(false);
    // …but the release is still known, which is what lets the settings card
    // offer a download to someone who sideloads from their desk.
    expect(app.release.value).toEqual(RELEASE);
  });

  it("stops offering once, and stays stopped on the next visit", async () => {
    const first = await freshModule();
    const app = first.useNativeApp();
    await app.load();
    app.dismiss();
    expect(app.shouldOffer.value).toBe(false);

    // A new page load: fresh module, same browser storage.
    const second = await freshModule();
    const later = second.useNativeApp();
    await later.load();

    expect(later.shouldOffer.value).toBe(false);
  });

  it("asks the server once however many components ask it", async () => {
    const { useNativeApp } = await freshModule();

    await Promise.all([useNativeApp().load(), useNativeApp().load(), useNativeApp().load()]);

    expect(get).toHaveBeenCalledTimes(1);
  });

  it("shares one answer between callers", async () => {
    const { useNativeApp } = await freshModule();
    const banner = useNativeApp();
    const card = useNativeApp();

    await banner.load();
    banner.dismiss();

    expect(card.release.value).toEqual(RELEASE);
    expect(card.shouldOffer.value).toBe(false);
  });
});
