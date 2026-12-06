import { api } from "./client";

// A clip on a board. `url` is the stored audio — one file, served from /media,
// which is public — so a client can play it without a second round trip.
export interface SoundClip {
  id: string;
  label: string;
  board: "personal" | "shared";
  ordinal: number;
  url: string | null;
  duration_ms: number | null;
}

export interface SoundboardPage {
  personal: SoundClip[];
  shared: SoundClip[];
  // Whether this member may add to or prune the shared board. Server-computed,
  // so the tab doesn't offer a control that would 403.
  can_curate: boolean;
}

export const soundboardApi = {
  list: () => api.get<SoundboardPage>("/api/soundboard"),
  add: (mediaAssetId: string, label: string, board: "personal" | "shared" = "personal") =>
    api.post<SoundClip>("/api/soundboard", {
      media_asset_id: mediaAssetId,
      label,
      board,
    }),
  remove: (id: string) => api.delete(`/api/soundboard/${id}`),
  // Fires for everyone in the room, including the caller: the sound arrives by
  // the realtime frame, not from here, so the person who pressed it hears it by
  // the same path as everyone else rather than a second local one.
  play: (id: string, roomId: string) =>
    api.post(`/api/soundboard/${id}/play`, { room_id: roomId }),
};

// Multipart, like every other upload — `kind=audio` selects the audio validator
// server-side rather than leaving it to be sniffed.
export async function uploadClip(file: File): Promise<{ id: string }> {
  const form = new FormData();
  form.append("file", file);
  form.append("kind", "audio");
  const res = await fetch("/api/media/upload", {
    method: "POST",
    credentials: "same-origin",
    body: form,
  });
  const text = await res.text();
  const parsed = text ? JSON.parse(text) : null;
  if (!res.ok) throw new Error(parsed?.detail ?? parsed?.error ?? "upload failed");
  return parsed as { id: string };
}
