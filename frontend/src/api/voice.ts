import { api } from "./client";

// Voice API + wire types (P2P WebRTC mesh).
//
// There is no media token to fetch: signaling rides the realtime WebSocket
// (see composables/useRealtime.ts + the backend relay in chat/ws.py), and media
// flows browser-to-browser. This module just types the signaling envelope and
// the server→client voice events so the store and the socket agree on shapes.
//
// ICE config (STUN, plus ephemeral TURN credentials) becomes fetchable here once
// the admin settings and the credential endpoint land; until
// then the store defaults to public STUN.

// The opaque blob the server relays between two peers. The server never parses
// it — so peers piggyback their own identity (name/avatar) alongside the SDP,
// sparing a separate lookup, and propagate mute state the same way. ICE
// candidates carry no identity.
export interface VoiceSignalData {
  sdp?: RTCSessionDescriptionInit;
  candidate?: RTCIceCandidateInit;
  name?: string;
  avatarPath?: string | null;
  muted?: boolean;
}

// Short-lived TURN credentials minted per join (coturn use-auth-secret). The
// shared secret stays on the server; we only ever receive this expiring pair.
export interface TurnCredentials {
  username: string;
  credential: string;
  ttl: number;
  urls: string[];
}

// Fetch ephemeral TURN creds. Returns null when the server has no relay
// configured (204) or the response is unusable — the mesh then runs on STUN.
export async function fetchTurnCredentials(): Promise<TurnCredentials | null> {
  try {
    const res = await api.get<TurnCredentials | "">("/api/voice/turn-credentials");
    const d = res.data;
    if (d && typeof d === "object" && Array.isArray(d.urls) && d.urls.length && d.username && d.credential) {
      return d;
    }
  } catch {
    /* not configured / network — fall back to STUN */
  }
  return null;
}

// One participant as the server sees them, for the presence roster (below).
//
// The roster is the ONLY authoritative identity in a call: everything else a
// peer knows about another peer arrives piggybacked on SDP, where it is
// self-asserted. That is tolerable for a name or an avatar and not for
// `handle`, which is the address the client opens a profile at — so the handle
// travels here, from the server, and never over the signalling blob.
export interface VoicePresencePeer {
  id: string;
  name: string;
  handle: string;
  avatarPath: string | null;
}

// Voice events the server pushes over /api/chat/ws (see chat/ws.py).
export type VoiceServerEvent =
  | { type: "voice-peers"; room_id: string; peers: string[] }
  | { type: "voice-peer-joined"; room_id: string; user_id: string }
  | { type: "voice-peer-left"; room_id: string; user_id: string }
  | { type: "voice-signal"; room_id: string; from: string; data: VoiceSignalData }
  // Roster of who's in a room's call, pushed to every room member (in-call or
  // not) so the call surfaces even before you join. Empty = call ended.
  | { type: "voice-presence"; room_id: string; participants: VoicePresencePeer[] }
  // Moderation (signaling-gated, server-enforced — see chat/ws.py). `voice-kicked`
  // tells us a moderator dropped us from the call (peers also get voice-peer-left);
  // `voice-force-muted` asks us to mute ourselves (client-honored; kick is the
  // hard fallback). `by` is the moderator's user id.
  | { type: "voice-kicked"; room_id: string; by: string }
  | { type: "voice-force-muted"; room_id: string; by: string }
  // Who is sharing their screen, or null when the share ended. Sent to everyone
  // in the call, INCLUDING a newcomer — a share already running predates their
  // connection to any peer, so no peer can tell them about it.
  | {
      type: "voice-share";
      room_id: string;
      user_id: string | null;
      // Which media stream is the screen. A receiver cannot tell a shared
      // screen from the same person's camera without it.
      stream_id: string | null;
      max_viewers: number;
    }
  // Sent to the SHARER when a viewer is admitted or leaves. The tracks already
  // reach every peer in the mesh; this is the server having counted, which is
  // the whole of what the cap is.
  | { type: "voice-watch"; room_id: string; user_id: string }
  | { type: "voice-unwatch"; room_id: string; user_id: string }
  // The presenter stopped sending to US specifically. Said rather than letting
  // the picture stop: a stream that dies without explanation reads as a fault,
  // and this one was a choice somebody made.
  | { type: "voice-dropped"; room_id: string }
  // `limit` rides along on `share_full` so the message can name the number
  // rather than say "full" and leave somebody guessing at a fault.
  | { type: "voice-error"; room_id: string; error: string; limit?: number };
