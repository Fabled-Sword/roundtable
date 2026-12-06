import { defineStore } from "pinia";
import { ref } from "vue";
import { api } from "../api/client";

export interface PublicConfig {
  // Enabled external OIDC login providers, in button order.
  providers: { slug: string; label: string }[];
  registration_mode: "invite" | "open" | "closed";
  members_can_invite: boolean;
  // Whether members may create groups: off hides the affordance entirely,
  // approval sends new ones to a review queue, open creates them live.
  group_creation: "off" | "open" | "approval";
  // When true, voice/huddle calls are enabled (admin-toggleable). Gates the
  // "Call" affordance + in-call bar across chat.
  voice_enabled: boolean;
  // Resolved STUN ICE servers for the mesh (admin-configured or public default).
  // TURN isn't here — it needs per-user ephemeral creds from the mint endpoint.
  ice_servers?: RTCIceServer[];
  // True when a TURN relay is configured server-side (client may fetch creds).
  voice_turn_available?: boolean;
  // Video and screen share ride the voice call, so the server sends these
  // already ANDed with voice_enabled — a camera button on a call that cannot
  // happen is a button that lies.
  video_enabled?: boolean;
  screenshare_enabled?: boolean;
  // The caps. Carried publicly so the UI can state them BEFORE somebody hits
  // one: in a mesh the presenter uploads once per viewer, and discovering that
  // ceiling as a stutter reads as the app being broken.
  video_max_participants?: number;
  screenshare_max_viewers?: number;
  // True when no accounts exist yet — the first signup is always allowed and
  // becomes admin, so the Register view shows the form regardless of mode.
  bootstrap: boolean;
  // What this community calls itself. Heads the rail and names the group its
  // own channels sit under. Never blank — the server refuses an empty one.
  site_name: string;
  // Per-instance brand colors overriding --fs-accent / --fs-secondary. null =
  // use the shipped theme default.
  brand_accent: string | null;
  brand_secondary: string | null;
  // What may be attached, and how big. Carried publicly so the composer can
  // refuse a file BEFORE uploading it — telling someone the rule after a 40MB
  // upload finishes is telling them at the worst possible moment.
  attachment_extensions: string[];
  attachment_max_mb: number;
  // The gold star (utils/goldStar.ts): off until the site owner turns it on.
  // Off hides the button, the 🌟 chip and the star tracks everywhere.
  gold_stars_enabled?: boolean;
  gold_stars_per_week?: number;
  // Which build is answering, and which lane published it. Both ABSENT rather
  // than blank when the build cannot say — an image made by hand, or one from
  // before the derivation existed. Optional here for that reason, and the shell
  // renders a missing version as "unknown" rather than defaulting it to
  // something that reads like a real answer.
  version?: string;
  channel?: string;
}

// Public bootstrap config (/api/config). Cached once per session; refresh() after
// an admin changes settings so the nav/register reflect it without a reload.
export const useConfigStore = defineStore("config", () => {
  const config = ref<PublicConfig | null>(null);

  async function ensure(): Promise<PublicConfig | null> {
    if (config.value) return config.value;
    try {
      const res = await api.get<PublicConfig>("/api/config");
      config.value = res.data;
    } catch {
      config.value = null;
    }
    return config.value;
  }

  async function refresh(): Promise<PublicConfig | null> {
    config.value = null;
    return ensure();
  }

  return { config, ensure, refresh };
});
