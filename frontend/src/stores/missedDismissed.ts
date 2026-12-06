import { ref } from "vue";
import { readJson, writeJson } from "../utils/localStore";

// Bursts the viewer has waved off. Per-user, per-device and with no server
// meaning — the same call as voicePrefs.ts, so localStorage rather than a table
// (it is the member's choice, not server config).
//
// Shared module-level state so a burst dismissed from the in-room nudge is also
// gone from the catch-up list, and the other way round: it is one judgement
// about one conversation, made in two places.
const KEY = "roundtable.missed.dismissed";
// Bursts fall out of the detection window after about a week, so the list only
// needs to outlive that; the cap keeps it from growing without bound.
const MAX = 200;

function read(): string[] {
  const raw = readJson<unknown>(KEY, []);
  return Array.isArray(raw) ? raw.filter((v): v is string => typeof v === "string") : [];
}

export const dismissedBursts = ref<string[]>(read());

export function isDismissed(id: string): boolean {
  return dismissedBursts.value.includes(id);
}

export function dismissBurst(id: string): void {
  dismissedBursts.value = [id, ...dismissedBursts.value.filter((d) => d !== id)].slice(0, MAX);
  // Private mode or quota — the dismissal still holds for this session.
  writeJson(KEY, dismissedBursts.value);
}
