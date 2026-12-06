import type { ChatEvent } from "../api/chat";
import type { VoiceServerEvent } from "../api/voice";

// Single shared WebSocket for the whole session (chat, presence, live-feed, and
// voice signaling all ride one connection). Components subscribe to the event
// stream; the socket stays open while anyone is subscribed, auto-reconnects, and
// heartbeats so the server can track presence. The session cookie rides the
// handshake.
// Somebody reacted to a message or a post. Counts only, plus who toggled what:
// `you` is per viewer and this frame goes to a whole room at once, so each
// client works out its own from `user_id` (see utils/reactions).
export type ReactionEvent = {
  type: "reaction";
  target_type: "post" | "message";
  target_id: string;
  // Present for messages; a post's frame is addressed to people, not a room.
  room_id?: string;
  emoji: string;
  user_id: string;
  reacted: boolean;
  reactions: { emoji: string; count: number }[];
};

export type RealtimeEvent =
  | ChatEvent
  | VoiceServerEvent
  | ReactionEvent
  | { type: "presence"; user_id: string; online: boolean }
  | { type: "status"; user_id: string; status_text: string | null }
  | { type: "feed_post"; author_id: string }
  // "Something was addressed to you" — sent per RECIPIENT, not per room, which
  // is what makes it usable where a room broadcast isn't: one message reaches
  // everyone in a channel, but only some of them were named in it, and a frame
  // shared by the whole room can't say which. Contentless by design
  // (notifications/emit.py): the row is the notification, this is the nudge to
  // go and look.
  | { type: "notification" }
  // Somebody tapped a soundboard clip. There is no server in the voice media
  // path (P2P mesh), so this IS the delivery: every client in the room plays
  // the file itself. The url rides along so there's no round trip before the
  // punchline.
  | {
      type: "soundboard";
      room_id: string;
      clip_id: string;
      label: string;
      url: string | null;
      by: string | null;
    };

type Handler = (ev: RealtimeEvent) => void;

const HEARTBEAT_MS = 30000;
// Cap on messages buffered while the socket is mid-connect, so a long outage
// can't grow this without bound (stale typing pings are the common case).
const MAX_PENDING = 32;

let ws: WebSocket | null = null;
let reconnectTimer: ReturnType<typeof setTimeout> | undefined;
let heartbeatTimer: ReturnType<typeof setInterval> | undefined;
const handlers = new Set<Handler>();
// Fired on every socket (re)connect — lets a subscriber re-sync state that only
// the server holds (e.g. which calls are live) without coupling that logic here.
const openHandlers = new Set<() => void>();
let refs = 0;
// Outbound messages sent before the socket is OPEN — flushed (in order) on open.
// Without this a voice-join fired right after connect would be silently dropped.
let pending: unknown[] = [];

function flushPending() {
  if (!ws || ws.readyState !== WebSocket.OPEN) return;
  const queued = pending;
  pending = [];
  for (const obj of queued) ws.send(JSON.stringify(obj));
}

function connect() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  ws = new WebSocket(`${proto}://${location.host}/api/chat/ws`);
  ws.onmessage = (e) => {
    try {
      const ev = JSON.parse(e.data) as RealtimeEvent;
      handlers.forEach((h) => h(ev));
    } catch {
      // ignore malformed frames
    }
  };
  ws.onopen = () => {
    if (heartbeatTimer) clearInterval(heartbeatTimer);
    heartbeatTimer = setInterval(heartbeat, HEARTBEAT_MS);
    flushPending();
    heartbeat();
    openHandlers.forEach((h) => h());
  };
  ws.onclose = () => {
    if (heartbeatTimer) clearInterval(heartbeatTimer);
    // Reconnect only while something still cares about the stream.
    if (refs > 0) reconnectTimer = setTimeout(connect, 2000);
  };
}

// Presence is "a person is looking at this", not "a socket is open": a hidden
// tab keeps its socket and keeps pinging, but only a visible one marks the
// member online and counts today as a visit (see chat/presence.py).
function isLooking(): boolean {
  return document.visibilityState === "visible";
}

function heartbeat() {
  send({ type: "ping", active: isLooking() });
}

// Coming back to the tab is a visit straight away, not up to 30s later.
document.addEventListener("visibilitychange", () => {
  if (isLooking() && ws && ws.readyState === WebSocket.OPEN) heartbeat();
});

function ensureConnected() {
  if (!ws) connect();
}

function send(obj: unknown) {
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify(obj));
  } else {
    // Connecting (or reconnecting) — buffer and flush on open.
    pending.push(obj);
    if (pending.length > MAX_PENDING) pending.shift();
  }
}

function subscribe(handler: Handler): () => void {
  handlers.add(handler);
  refs += 1;
  ensureConnected();
  return () => {
    handlers.delete(handler);
    refs = Math.max(0, refs - 1);
    if (refs === 0 && ws) {
      // No subscribers left (e.g. after logout) — close and stop reconnecting.
      if (reconnectTimer) clearTimeout(reconnectTimer);
      if (heartbeatTimer) clearInterval(heartbeatTimer);
      pending = [];
      const old = ws;
      ws = null;
      old.onclose = null;
      old.close();
    }
  };
}

// Register a callback fired on each socket open (and immediately if already
// open, so a late registrant doesn't miss the current connection). Returns an
// unsubscribe fn.
function onOpen(cb: () => void): () => void {
  openHandlers.add(cb);
  if (ws && ws.readyState === WebSocket.OPEN) cb();
  return () => openHandlers.delete(cb);
}

export function useRealtime() {
  return {
    subscribe,
    ensureConnected,
    send,
    onOpen,
    sendTyping: (roomId: string) => send({ type: "typing", room_id: roomId }),
  };
}
