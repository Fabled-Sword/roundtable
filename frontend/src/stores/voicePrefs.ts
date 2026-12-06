import { reactive, watch } from "vue";

// Per-user, per-device voice preferences — NOT operator/server config, so these live in localStorage and
// never round-trip to the backend. The voice mesh (voiceCall.ts) reads them; the
// settings popover (VoiceSettingsPanel.vue) writes them.
//
// The full shape is declared up front so the later niceties (push-to-talk,
// per-peer volume) just consume fields that already persist — only the device
// selection is wired in this first pass.

export type InputMode = "open-mic" | "voice-activity" | "ptt";

export interface VoicePrefs {
  // open-mic = always transmit (gated only by mute); voice-activity = transmit
  // only above an auto-adapting noise floor; ptt = transmit only while the bound
  // key is held.
  inputMode: InputMode;
  // KeyboardEvent.code of the push-to-talk key (code, not key, so it's
  // layout-stable). (Consumed by the push-to-talk step.)
  pttKey: string;
  // Empty string = system default device. Stored as deviceId from
  // enumerateDevices(); applied live when in a call, else on the next join.
  micDeviceId: string;
  speakerDeviceId: string;
  // peer user id -> output gain (1 = 100%). (Consumed by the per-peer volume step.)
  peerVolume: Record<string, number>;
}

const STORAGE_KEY = "rt.voicePrefs.v1";

const DEFAULTS: VoicePrefs = {
  inputMode: "open-mic",
  pttKey: "Backquote",
  micDeviceId: "",
  speakerDeviceId: "",
  peerVolume: {},
};

function load(): VoicePrefs {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return { ...DEFAULTS, peerVolume: {} };
    const parsed = JSON.parse(raw) as Partial<VoicePrefs>;
    // Merge over defaults so a prefs blob written by an older build (missing a
    // field) still yields a complete, valid object.
    return {
      ...DEFAULTS,
      ...parsed,
      peerVolume: { ...(parsed.peerVolume ?? {}) },
    };
  } catch {
    return { ...DEFAULTS, peerVolume: {} };
  }
}

export const voicePrefs = reactive<VoicePrefs>(load());

watch(
  voicePrefs,
  () => {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(voicePrefs));
    } catch {
      /* private mode / quota / denied — prefs just don't persist this session */
    }
  },
  { deep: true },
);

// Whether the browser lets us route audio to a chosen output device. Chromium
// supports HTMLMediaElement.setSinkId; Firefox historically does not, so the
// speaker picker is hidden there rather than shown broken.
export const speakerSelectionSupported =
  typeof HTMLMediaElement !== "undefined" &&
  typeof (HTMLMediaElement.prototype as unknown as { setSinkId?: unknown }).setSinkId ===
    "function";

// Human-readable label for a KeyboardEvent.code, for the push-to-talk hint and
// the key-binding control. Codes are layout-position names; map the common ones
// to something a user recognizes and strip the noisy prefixes off the rest.
export function keyLabel(code: string): string {
  if (!code) return "—";
  const named: Record<string, string> = {
    Backquote: "`",
    Space: "Space",
    ControlLeft: "Ctrl",
    ControlRight: "Ctrl",
    ShiftLeft: "Shift",
    ShiftRight: "Shift",
    AltLeft: "Alt",
    AltRight: "Alt",
    Escape: "Esc",
  };
  if (named[code]) return named[code];
  if (code.startsWith("Key")) return code.slice(3);
  if (code.startsWith("Digit")) return code.slice(5);
  if (code.startsWith("Arrow")) return code.slice(5);
  return code;
}

export function getPeerVolume(peerId: string): number {
  const v = voicePrefs.peerVolume[peerId];
  return typeof v === "number" ? v : 1;
}

export function setPeerVolume(peerId: string, vol: number): void {
  voicePrefs.peerVolume[peerId] = vol;
}
