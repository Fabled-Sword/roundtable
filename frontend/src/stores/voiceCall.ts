import { ref } from "vue";
import { useRealtime, type RealtimeEvent } from "../composables/useRealtime";
import type { VoiceSignalData, VoicePresencePeer } from "../api/voice";
import { fetchTurnCredentials } from "../api/voice";
import { voicePrefs, getPeerVolume, setPeerVolume, type InputMode } from "./voicePrefs";
import { useConfigStore } from "./config";
import {
  CAMERA_CONSTRAINTS,
  MAX_BITRATE,
  limitBitrate,
  shareConstraints,
  shareFullMessage,
  shareHint,
  type ShareContent,
} from "./voiceMedia";

// Huddle "call on a channel" — a full-mesh WebRTC call. Each browser opens one
// RTCPeerConnection per other participant; audio flows peer-to-peer (the server
// only relays signaling, see chat/ws.py). You can be in one call at a time
// (joining another leaves the first). The exported surface is unchanged from the
// earlier stub, so the components (ChannelCallBar, RoomView) are
// untouched.
//
// Handshake (server-orchestrated, glare-free): on join the server sends us the
// peers already present (voice-peers) and we OFFER to each; anyone who joins
// after us gets told we're here (voice-peer-joined) and offers to US. So for any
// pair, exactly one side offers — no negotiation collision.
//
// Presence: separately from the in-call handshake, the server pushes a
// `voice-presence` roster to every room member (in-call or not) whenever a call
// changes, so a channel shows "a call is live here" before you join. We consume
// that into `livePresence`; once you're connected, the live mesh is the richer
// truth and supersedes it for that room.
//
// Connectivity tier: STUN comes from admin-configured ICE servers in /api/config
// (the config store), falling back to public STUN if the server didn't supply
// any. This
// fallback only matters before the config has loaded.
const FALLBACK_ICE: RTCIceServer[] = [
  { urls: ["stun:stun.l.google.com:19302", "stun:stun1.l.google.com:19302"] },
];

// Ephemeral TURN relay, fetched once per join (null = STUN-only). Appended to
// the STUN list so peers behind strict/symmetric NATs can still connect.
let turnIce: RTCIceServer | null = null;

function iceServers(): RTCIceServer[] {
  const configured = useConfigStore().config?.ice_servers;
  const base = configured && configured.length ? configured : FALLBACK_ICE;
  return turnIce ? [...base, turnIce] : base;
}

async function loadTurnCreds(): Promise<void> {
  turnIce = null;
  if (!useConfigStore().config?.voice_turn_available) return;
  const creds = await fetchTurnCredentials();
  if (creds) {
    turnIce = { urls: creds.urls, username: creds.username, credential: creds.credential };
  }
}

// Speaking detection: sample each track's audio level on a throttled timer and
// flag "speaking" above a small RMS floor. Cheap, client-only, no server media
// visibility — mirrors the chat circle's accent ring.
const LEVEL_INTERVAL_MS = 250;
const SPEAKING_RMS = 0.02;

// Voice-activity gate (the automatic "transmit only when you speak" input mode).
// Runs faster than the ring timer so speech onset isn't clipped. The floor
// auto-adapts to ambient noise while the gate is closed; open/close use
// different multipliers (hysteresis) so a level hovering near the threshold
// can't chatter the mic, and a hangover keeps the gate open across word gaps.
const VAD_INTERVAL_MS = 75;
const VAD_ABS_FLOOR = 0.008; // hard gate — never open below this, however quiet ambient is
const VAD_OPEN_MULT = 2.2; // open when level > floor * this
const VAD_CLOSE_MULT = 1.5; // close when level < floor * this
const VAD_HANGOVER_MS = 250; // keep transmitting this long after the last over-threshold sample
const VAD_ADAPT = 0.06; // EMA weight for tracking ambient noise while closed
const VAD_FLOOR_MIN = 0.004;
const VAD_FLOOR_MAX = 0.2;

// Connection-quality sampling: poll each peer's WebRTC stats on a slow timer and
// derive a coarse good/fair/poor from packet loss + round-trip time. Client-only
// (the server sees no media), at a relaxed cadence since it's an at-a-glance hint.
const STATS_INTERVAL_MS = 3000;
// Thresholds (loss %, RTT ms): below fair = good; at/above poor = poor.
// A two-note rise for "somebody started sharing". Quiet: it interrupts a
// conversation people are already having.
const SHARE_TONE_LOW = 660;
const SHARE_TONE_HIGH = 880;
const SHARE_TONE_GAIN = 0.04;
const SHARE_TONE_STEP = 0.09;
const SHARE_TONE_CLEANUP_MS = 500;

const FAIR_LOSS = 1.5;
const POOR_LOSS = 5;
const FAIR_RTT = 150;
const POOR_RTT = 300;

// Mic capture constraints. We ask for the browser's built-in voice DSP
// explicitly rather than inheriting the `audio: true` defaults — the defaults
// happen to enable these on Chromium/Firefox but aren't guaranteed across
// browsers, versions, or embedded webviews, and being explicit is what lets a
// quiet talker, a noisy room, or a speaker-induced echo sound the same as it
// would on Discord. These are the same WebRTC primitives Discord's web client
// leans on; per-user toggles (push-to-talk, etc.) can ride on top later.
const AUDIO_CONSTRAINTS: MediaTrackConstraints = {
  echoCancellation: true,
  noiseSuppression: true,
  autoGainControl: true,
};

// Merge the chosen mic into the DSP constraints. `exact` so we get the device
// the user picked (or a clear failure to fall back from), never a silent
// substitution; empty id = system default.
function audioConstraints(): MediaTrackConstraints {
  const id = voicePrefs.micDeviceId;
  return id ? { ...AUDIO_CONSTRAINTS, deviceId: { exact: id } } : { ...AUDIO_CONSTRAINTS };
}

// Route an audio element to the chosen output device, if the browser supports
// it (Chromium) and a device is selected. Best-effort: a revoked/again-default
// device just throws and we leave it on the system default.
function applySink(el: HTMLAudioElement): void {
  const id = voicePrefs.speakerDeviceId;
  const sink = el as unknown as { setSinkId?: (id: string) => Promise<void> };
  if (id && typeof sink.setSinkId === "function") {
    sink.setSinkId(id).catch(() => {
      /* device gone/unsupported — stay on default */
    });
  }
}

export interface CallParticipant {
  id: string;
  name: string;
  // Their @handle, or null while the server roster for this room hasn't landed
  // yet. Always taken from that roster and never from the peer's own signalling
  // (see VoicePresencePeer): a handle is a route to a profile, and a peer that
  // could assert one could send a viewer to somebody else's page.
  handle: string | null;
  avatarPath: string | null;
  muted: boolean;
  speaking: boolean;
  isSelf: boolean;
  // Their camera, or null when they have none on. A call where most people are
  // audio-only is the normal case, not a degraded one.
  videoStream: MediaStream | null;
  // Their shared screen, separately — it is the thing you are looking at rather
  // than a face in a row, and the UI gives it different room.
  shareStream: MediaStream | null;
}

export type QualityLevel = "good" | "fair" | "poor";

export interface ConnectionQuality {
  level: QualityLevel;
  lossPct: number; // interval packet loss, percent
  rttMs: number | null; // round-trip time, ms (null if the browser omits it)
  jitterMs: number | null;
}

export interface CallSelf {
  id: string;
  name: string;
  avatarPath: string | null;
}

interface LevelMeter {
  node: AnalyserNode;
  buf: Uint8Array;
}

interface Peer {
  pc: RTCPeerConnection;
  audioEl: HTMLAudioElement | null;
  name: string;
  avatarPath: string | null;
  muted: boolean;
  speaking: boolean;
  meter: LevelMeter | null;
  // Previous cumulative RTP counters, to turn getStats' running totals into a
  // per-interval loss ratio.
  lastStats: { lost: number; recv: number } | null;
  // Perfect-negotiation state. Audio needed none of this: the server decided
  // who offers (the newcomer) and nobody ever re-offered. A camera or a share
  // can be switched on at any moment by either side, so two peers CAN offer at
  // once — and without a rule for that, one of them throws and the connection
  // wedges half-negotiated.
  //
  // The rule is the join relationship, which already gives a stable opposite
  // answer on the two sides: whoever dialled is impolite and ignores a colliding
  // offer; whoever was already there is polite and rolls back to accept it.
  polite: boolean;
  makingOffer: boolean;
  // The sender carrying our screen to THIS peer, when they are watching.
  // Per-peer because a share goes only to people who asked for it — see
  // startShare. Null for everyone who hasn't.
  shareSender: RTCRtpSender | null;
  // Their CAMERA, if they have one on. Kept per peer rather than in one stream
  // because the UI draws a tile each and has to know whose is whose.
  videoStream: MediaStream | null;
  // Their SHARED SCREEN, separately. Two slots rather than one because a person
  // can send both at once — with a single slot the second track to arrive
  // overwrote the first, and ending a share blanked the sender's camera tile
  // along with it.
  shareIncoming: MediaStream | null;
}

const participants = ref<CallParticipant[]>([]);
const connectedRoomId = ref<string | null>(null);
const muted = ref(false);
// peer user id -> latest sampled connection quality. A ref-backed Map so the UI
// (chip dot + participant menu) updates live; absent key = not yet measured.
const connQuality = ref<Map<string, ConnectionQuality>>(new Map());
// room_id -> server-reported roster. Populated for EVERY room we're a member of
// (including ones we haven't joined) — this is how a live call surfaces in a
// channel we're only watching. Empty/absent => no call live there.
const livePresence = ref<Map<string, VoicePresencePeer[]>>(new Map());

let self: CallSelf | null = null;
let localStream: MediaStream | null = null;
// The camera and the shared screen are separate tracks on the same connections.
// Held apart from `localStream` (the mic) because each is switched on and off
// independently, and stopping the wrong one ends the call's audio.
let cameraStream: MediaStream | null = null;
let shareStream: MediaStream | null = null;
const cameraOn = ref(false);
// Who is sharing in the room we're in, per the server — including a share that
// started before we joined, which is state no peer can tell us.
const shareOwner = ref<string | null>(null);
const watchingShare = ref(false);
// Set when the server refuses a watch because the presenter's uplink is full.
const shareError = ref<string | null>(null);
// Who is watching OUR share, so the presenter can see and remove them.
const shareWatchers = ref<string[]>([]);
// Which media stream carries the room's shared screen. Told to us by the
// server, because only the sharer knows and a receiver cannot infer it.
const shareStreamId = ref<string | null>(null);
// The ceiling for the share track, chosen once from the still-or-moving
// answer and reused for every viewer admitted later.
// Annotated, not inferred: MAX_BITRATE is `as const`, so the initialiser's
// type is the literal 2500000 and the detail ceiling would not assign to it.
let shareBitrate: number = MAX_BITRATE.motion;
const peers = new Map<string, Peer>(); // keyed by peer user_id
let rt: ReturnType<typeof useRealtime> | null = null;

// -- speaking detection (AudioContext analysers) -------------------------

let audioCtx: AudioContext | null = null;
let selfMeter: LevelMeter | null = null;
let selfSpeaking = false;
let levelTimer: ReturnType<typeof setInterval> | null = null;
let statsTimer: ReturnType<typeof setInterval> | null = null;
// The self meter analyses a *clone* of the mic track, kept permanently enabled,
// so it keeps reading levels even while voice-activity / mute disables the track
// we actually send. Without this the gate would go deaf the instant it closed
// and could never decide to reopen.
let analysisTrack: MediaStreamTrack | null = null;
// Voice-activity gate state.
let vadTimer: ReturnType<typeof setInterval> | null = null;
let vadOpen = false;
let noiseFloor = 0.01;
let vadHangoverUntil = 0;

function ensureAudioCtx(): AudioContext | null {
  if (audioCtx) return audioCtx;
  try {
    const Ctx = window.AudioContext ?? (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    audioCtx = new Ctx();
  } catch {
    audioCtx = null; // no Web Audio (rare) — call still works, just no rings
  }
  return audioCtx;
}

function makeMeter(stream: MediaStream): LevelMeter | null {
  const ctx = ensureAudioCtx();
  if (!ctx) return null;
  try {
    const src = ctx.createMediaStreamSource(stream);
    const node = ctx.createAnalyser();
    node.fftSize = 512;
    src.connect(node); // analyser only; never connected to destination (no echo)
    return { node, buf: new Uint8Array(node.fftSize) };
  } catch {
    return null;
  }
}

function level(m: LevelMeter): number {
  m.node.getByteTimeDomainData(m.buf);
  let sum = 0;
  for (let i = 0; i < m.buf.length; i++) {
    const v = (m.buf[i] - 128) / 128;
    sum += v * v;
  }
  return Math.sqrt(sum / m.buf.length);
}

// (Re)build the self meter from a permanently-enabled clone of the current mic
// track, so level reads survive the sent track being gated off by mute / VAD.
function makeSelfMeter(): void {
  if (analysisTrack) {
    analysisTrack.stop();
    analysisTrack = null;
  }
  const src = localStream?.getAudioTracks()[0];
  if (!src) {
    selfMeter = null;
    return;
  }
  analysisTrack = src.clone();
  analysisTrack.enabled = true; // never gated — local analysis only, never sent or played
  selfMeter = makeMeter(new MediaStream([analysisTrack]));
}

function startLevels(): void {
  if (levelTimer) return;
  levelTimer = setInterval(() => {
    let changed = false;
    if (selfMeter) {
      // Show the ring only when we're actually transmitting (mute closed, PTT
      // key held, or the VAD gate open) AND there's sound — so the ring tracks
      // what peers hear, not just raw mic level.
      const s = transmitting() && level(selfMeter) > SPEAKING_RMS;
      if (s !== selfSpeaking) {
        selfSpeaking = s;
        changed = true;
      }
    }
    for (const peer of peers.values()) {
      if (!peer.meter) continue;
      const s = !peer.muted && level(peer.meter) > SPEAKING_RMS;
      if (s !== peer.speaking) {
        peer.speaking = s;
        changed = true;
      }
    }
    if (changed) rebuild();
  }, LEVEL_INTERVAL_MS);
}

function stopLevels(): void {
  if (levelTimer) {
    clearInterval(levelTimer);
    levelTimer = null;
  }
  selfMeter = null;
  selfSpeaking = false;
  if (analysisTrack) {
    analysisTrack.stop();
    analysisTrack = null;
  }
  if (audioCtx) {
    audioCtx.close().catch(() => {
      /* already closed */
    });
    audioCtx = null;
  }
}

// -- voice-activity gate -------------------------------------------------

function vadTick(): void {
  if (!selfMeter) return;
  const rms = level(selfMeter);
  const openThresh = Math.max(VAD_ABS_FLOOR, noiseFloor * VAD_OPEN_MULT);
  const closeThresh = Math.max(VAD_ABS_FLOOR * 0.8, noiseFloor * VAD_CLOSE_MULT);
  const now = Date.now();
  let next = vadOpen;
  if (rms >= openThresh) {
    next = true;
    vadHangoverUntil = now + VAD_HANGOVER_MS;
  } else if (rms < closeThresh && now >= vadHangoverUntil) {
    next = false;
  }
  // Track ambient noise only while the gate is closed (and not in hangover), so
  // the floor follows the room without being dragged up by our own speech.
  if (!next) {
    noiseFloor = noiseFloor * (1 - VAD_ADAPT) + rms * VAD_ADAPT;
    noiseFloor = Math.min(VAD_FLOOR_MAX, Math.max(VAD_FLOOR_MIN, noiseFloor));
  }
  if (next !== vadOpen) {
    vadOpen = next;
    applyTrackState();
  }
}

function startVad(): void {
  if (vadTimer) return;
  noiseFloor = 0.01;
  vadOpen = false;
  vadHangoverUntil = 0;
  vadTimer = setInterval(vadTick, VAD_INTERVAL_MS);
}

function stopVad(): void {
  if (vadTimer) {
    clearInterval(vadTimer);
    vadTimer = null;
  }
  vadOpen = false;
}

// -- connection quality (getStats) ---------------------------------------

function deriveLevel(lossPct: number, rttMs: number | null): QualityLevel {
  if (lossPct >= POOR_LOSS || (rttMs !== null && rttMs >= POOR_RTT)) return "poor";
  if (lossPct >= FAIR_LOSS || (rttMs !== null && rttMs >= FAIR_RTT)) return "fair";
  return "good";
}

function setQuality(peerId: string, q: ConnectionQuality): void {
  const next = new Map(connQuality.value);
  next.set(peerId, q);
  connQuality.value = next;
}

async function sampleStats(peerId: string, peer: Peer): Promise<void> {
  let report: RTCStatsReport;
  try {
    report = await peer.pc.getStats();
  } catch {
    return;
  }
  let lost = 0;
  let recv = 0;
  let jitterMs: number | null = null;
  let rttMs: number | null = null;
  let haveInbound = false;
  // RTCStatsReport values are typed `any` (the stat union is open-ended); read
  // the fields defensively since browsers omit some.
  report.forEach((s) => {
    if (s.type === "inbound-rtp" && (s.kind === "audio" || s.mediaType === "audio")) {
      lost = typeof s.packetsLost === "number" ? s.packetsLost : 0;
      recv = typeof s.packetsReceived === "number" ? s.packetsReceived : 0;
      if (typeof s.jitter === "number") jitterMs = s.jitter * 1000;
      haveInbound = true;
    } else if (
      s.type === "candidate-pair" &&
      (s.nominated || s.state === "succeeded") &&
      typeof s.currentRoundTripTime === "number"
    ) {
      rttMs = s.currentRoundTripTime * 1000;
    }
  });
  if (!haveInbound) return; // no inbound audio yet — leave it "not measured"
  const prev = peer.lastStats;
  peer.lastStats = { lost, recv };
  let lossPct = 0;
  if (prev) {
    const dLost = Math.max(0, lost - prev.lost);
    const dRecv = Math.max(0, recv - prev.recv);
    const total = dLost + dRecv;
    lossPct = total > 0 ? (dLost / total) * 100 : 0;
  }
  setQuality(peerId, { level: deriveLevel(lossPct, rttMs), lossPct, rttMs, jitterMs });
}

function pollStats(): void {
  for (const [id, peer] of peers) void sampleStats(id, peer);
}

function startStats(): void {
  if (statsTimer) return;
  statsTimer = setInterval(pollStats, STATS_INTERVAL_MS);
}

function stopStats(): void {
  if (statsTimer) {
    clearInterval(statsTimer);
    statsTimer = null;
  }
  connQuality.value = new Map();
}

// -- reactive surface the components read --------------------------------

// Latest sampled connection quality for a peer (undefined until first measured).
export function connectionOf(peerId: string): ConnectionQuality | undefined {
  return connQuality.value.get(peerId);
}

export function callParticipants(roomId: string): CallParticipant[] {
  // Connected: the live mesh is the rich truth (speaking + real mute state).
  if (connectedRoomId.value === roomId) return participants.value;
  // Not connected: render the server roster so the bar shows who's in the call.
  const roster = livePresence.value.get(roomId);
  if (!roster) return [];
  return roster.map((p) => ({
    id: p.id,
    name: p.name,
    handle: p.handle || null,
    avatarPath: p.avatarPath,
    // Null, always: a picture only exists over a peer connection, and this
    // branch is the roster shown to somebody who has not joined.
    videoStream: null,
    shareStream: null,
    muted: false,
    speaking: false,
    isSelf: self ? p.id === self.id : false,
  }));
}
export function isCallActive(roomId: string): boolean {
  if (connectedRoomId.value === roomId) return participants.value.length > 0;
  return (livePresence.value.get(roomId)?.length ?? 0) > 0;
}
export function inCall(roomId: string): boolean {
  return connectedRoomId.value === roomId;
}
/** The room this device's call is in, or null — for surfaces outside that room
 *  (the shell's global call bar) that must show the call wherever the user is. */
export function activeCallRoomId(): string | null {
  return connectedRoomId.value;
}
export function isMuted(): boolean {
  return muted.value;
}

/** The server's word on somebody's @handle, or null before the roster arrives.
 *
 *  The mesh's own identity gossip (name/avatar over SDP) deliberately does not
 *  carry this — see VoicePresencePeer. Presence for the room we're connected to
 *  is pushed on every join and leave, so in practice this is populated before
 *  anybody can open a menu; a null just means "no profile link yet", never a
 *  wrong one. */
function handleOf(roomId: string, userId: string): string | null {
  return livePresence.value.get(roomId)?.find((p) => p.id === userId)?.handle || null;
}

function rebuild(): void {
  if (!self || !connectedRoomId.value) {
    participants.value = [];
    return;
  }
  const room = connectedRoomId.value;
  const out: CallParticipant[] = [
    {
      id: self.id, name: self.name, handle: handleOf(room, self.id),
      avatarPath: self.avatarPath, muted: muted.value,
      speaking: selfSpeaking, isSelf: true, videoStream: cameraStream,
      // Never our own share: we are sending it, not watching it, and a
      // self-view of your own screen is a hall of mirrors.
      shareStream: null,
    },
  ];
  for (const [id, p] of peers) {
    out.push({
      id, name: p.name, handle: handleOf(room, id),
      avatarPath: p.avatarPath, muted: p.muted, speaking: p.speaking,
      isSelf: false, videoStream: p.videoStream, shareStream: p.shareIncoming,
    });
  }
  participants.value = out;
}

// -- signaling helpers ---------------------------------------------------

function signal(target: string, data: VoiceSignalData): void {
  const room = connectedRoomId.value;
  if (!room) return;
  // Piggyback our identity + current mute on SDP so the peer can label us and
  // render the right mic glyph from the first frame, no separate round-trip.
  if (data.sdp && self) {
    data.name = self.name;
    data.avatarPath = self.avatarPath;
    data.muted = muted.value;
  }
  rt?.send({ type: "voice-signal", room_id: room, target, data });
}

function getPeer(id: string, polite = false): Peer {
  const existing = peers.get(id);
  if (existing) return existing;
  const pc = new RTCPeerConnection({ iceServers: iceServers() });
  const peer: Peer = {
    pc, audioEl: null, name: "…", avatarPath: null, muted: false, speaking: false,
    meter: null, lastStats: null, polite, makingOffer: false, videoStream: null,
    shareIncoming: null, shareSender: null,
  };
  peers.set(id, peer);
  if (localStream) for (const track of localStream.getTracks()) pc.addTrack(track, localStream);
  pc.onicecandidate = (e) => {
    if (e.candidate) signal(id, { candidate: e.candidate.toJSON() });
  };
  pc.ontrack = (e) => {
    const stream = e.streams[0] ?? new MediaStream([e.track]);
    // Video takes a different path entirely: it is drawn by a component rather
    // than played by a hidden element, and it can arrive and vanish repeatedly
    // over one connection as somebody toggles their camera.
    if (e.track.kind === "video") {
      // Camera or screen? A receiver cannot tell from the track — both are just
      // video — so the sharer says which of its streams is the screen and the
      // server relays that (voice-share.stream_id). Anything else is a camera.
      const isShare = shareStreamId.value !== null && stream.id === shareStreamId.value;
      const put = (value: MediaStream | null) => {
        if (isShare) peer.shareIncoming = value;
        else peer.videoStream = value;
        rebuild();
      };
      put(stream);
      e.track.onended = () => put(null);
      // A track the far side removes goes "muted" rather than "ended" in some
      // browsers; treat both as "their picture is gone".
      e.track.onmute = () => put(null);
      e.track.onunmute = () => put(stream);
      return;
    }
    let el = peer.audioEl;
    if (!el) {
      el = new Audio();
      el.autoplay = true;
      el.style.display = "none";
      document.body.appendChild(el);
      peer.audioEl = el;
      // Honor the user's saved output device + per-peer volume from the first
      // frame (volume defaults to 1, so this is a no-op until they tune it).
      applySink(el);
      el.volume = getPeerVolume(id);
    }
    el.srcObject = stream;
    el.play().catch(() => {
      /* autoplay policies; the join click is the gesture so this is rare */
    });
    // Tap the inbound stream for speaking detection (separate from playback).
    if (!peer.meter) peer.meter = makeMeter(stream);
  };
  pc.onconnectionstatechange = () => {
    if (pc.connectionState === "failed" || pc.connectionState === "closed") removePeer(id);
  };
  rebuild();
  return peer;
}

function removePeer(id: string): void {
  const peer = peers.get(id);
  if (!peer) return;
  peers.delete(id);
  try {
    peer.pc.close();
  } catch {
    /* already closed */
  }
  if (peer.audioEl) {
    peer.audioEl.srcObject = null;
    peer.audioEl.remove();
  }
  if (connQuality.value.has(id)) {
    const next = new Map(connQuality.value);
    next.delete(id);
    connQuality.value = next;
  }
  rebuild();
}

/** Dial a peer. We offered, so for this pair we are the impolite side. */
async function offerTo(id: string): Promise<void> {
  const peer = getPeer(id, false);
  await renegotiate(peer, id, { tearDownOnFailure: true });
}

/**
 * Re-offer to a peer after our tracks changed.
 *
 * Explicit rather than driven by `onnegotiationneeded`, because we know exactly
 * when tracks change — a camera toggle, a share starting — and the join
 * handshake is already server-orchestrated. Letting the browser decide when to
 * offer would fight that orchestration for the first negotiation.
 */
async function renegotiate(
  peer: Peer,
  id: string,
  opts: { tearDownOnFailure?: boolean } = {},
): Promise<void> {
  try {
    peer.makingOffer = true;
    const offer = await peer.pc.createOffer();
    // Between the await above and here, an incoming offer may have moved us out
    // of `stable`. Setting ours now is the collision the polite side handles.
    if (peer.pc.signalingState !== "stable") return;
    await peer.pc.setLocalDescription(offer);
    signal(id, { sdp: offer });
  } catch {
    if (opts.tearDownOnFailure) removePeer(id);
  } finally {
    peer.makingOffer = false;
  }
}

/** Re-offer to everyone. What a camera or share toggle actually does. */
function renegotiateAll(): void {
  for (const [id, peer] of peers) void renegotiate(peer, id);
}

async function onSignal(from: string, data: VoiceSignalData): Promise<void> {
  const peer = getPeer(from);
  if (data.name) {
    peer.name = data.name;
    peer.avatarPath = data.avatarPath ?? null;
    rebuild();
  }
  if (data.muted !== undefined) {
    peer.muted = data.muted;
    rebuild();
  }
  try {
    if (data.sdp) {
      // Perfect negotiation. Both sides can now offer at any time, so an offer
      // arriving while we have one outstanding is expected rather than
      // exceptional — and exactly one side has to give way or both wedge.
      const collision =
        data.sdp.type === "offer" && (peer.makingOffer || peer.pc.signalingState !== "stable");
      if (collision && !peer.polite) {
        // Ours wins; theirs will be re-offered after they answer ours.
        return;
      }
      if (collision) await peer.pc.setLocalDescription({ type: "rollback" });
      await peer.pc.setRemoteDescription(data.sdp);
      if (data.sdp.type === "offer") {
        const answer = await peer.pc.createAnswer();
        await peer.pc.setLocalDescription(answer);
        signal(from, { sdp: answer });
      }
    } else if (data.candidate) {
      // Ordered WS delivery means the remote description is already set by the
      // time candidates arrive; guard anyway so a stray one can't throw.
      await peer.pc.addIceCandidate(data.candidate);
    }
  } catch {
    /* malformed/late signaling for this peer — leave the connection to recover
       or be torn down by connectionstatechange */
  }
}

function applyPresence(roomId: string, roster: VoicePresencePeer[]): void {
  // Reassign the Map so Vue sees the change (Map mutation isn't reactive).
  const next = new Map(livePresence.value);
  if (roster.length === 0) next.delete(roomId);
  else next.set(roomId, roster);
  livePresence.value = next;
  // The connected room's participant list reads handles out of this map, so a
  // roster landing after the mesh did is a reason to rebuild — otherwise the
  // first person you could name is the last one you could open.
  if (roomId === connectedRoomId.value) rebuild();
}

function onEvent(ev: RealtimeEvent): void {
  switch (ev.type) {
    case "voice-peers":
      if (ev.room_id === connectedRoomId.value) ev.peers.forEach((p) => void offerTo(p));
      break;
    case "voice-peer-joined":
      // We're an existing peer; the newcomer offers to us — just wait for it.
      // Created eagerly so it is on record as the POLITE side of this pair
      // before any renegotiation can collide.
      if (ev.room_id === connectedRoomId.value) getPeer(ev.user_id, true);
      break;
    case "voice-peer-left":
      if (ev.room_id === connectedRoomId.value) removePeer(ev.user_id);
      break;
    case "voice-signal":
      if (ev.room_id === connectedRoomId.value) void onSignal(ev.from, ev.data);
      break;
    case "voice-share":
      // Who is sharing, including a share that predates our join — which is
      // exactly the state no peer can tell us about.
      if (ev.room_id === connectedRoomId.value) {
        const started = ev.user_id !== null && shareOwner.value === null;
        shareOwner.value = ev.user_id ?? null;
        shareStreamId.value = ev.stream_id ?? null;
        if (!ev.user_id) {
          watchingShare.value = false;
          shareError.value = null;
          shareWatchers.value = [];
        }
        // A share is easy to miss: it adds no message and, by design, no
        // picture until you ask for one. So it announces itself — and only on
        // the transition, or a late-joining peer's roster update would chime
        // for something that started ten minutes ago.
        if (started && ev.user_id !== self?.id) announceShare();
      }
      break;
    case "voice-watch": {
      // We are the sharer and the server admitted somebody. NOW the track goes
      // on their connection — this is the moment the uplink cost is actually
      // incurred, which is why admission has to gate it rather than merely
      // count it.
      const track = shareStream?.getVideoTracks()[0];
      const peer = track ? peers.get(ev.user_id) : undefined;
      if (track && peer && !peer.shareSender) {
        peer.shareSender = peer.pc.addTrack(track, shareStream!);
        void limitBitrate(peer.shareSender, shareBitrate);
        void renegotiate(peer, ev.user_id);
        shareWatchers.value = [...shareWatchers.value, ev.user_id];
      }
      break;
    }
    case "voice-unwatch": {
      const peer = peers.get(ev.user_id);
      if (peer?.shareSender) {
        peer.pc.removeTrack(peer.shareSender);
        peer.shareSender = null;
        void renegotiate(peer, ev.user_id);
      }
      shareWatchers.value = shareWatchers.value.filter((id) => id !== ev.user_id);
      break;
    }
    case "voice-dropped":
      // The presenter stopped sending to us. Said plainly rather than letting
      // the picture just stop — a stream that dies without explanation reads as
      // a fault, and this one was a choice somebody made.
      if (ev.room_id === connectedRoomId.value) {
        watchingShare.value = false;
        shareError.value = "The presenter stopped sharing with you.";
      }
      break;
    case "voice-presence":
      // Roster for any room we're a member of — drives cross-channel awareness.
      applyPresence(ev.room_id, ev.participants);
      break;
    case "voice-kicked":
      // A moderator dropped us. The server already removed us from the registry
      // and told our peers to tear down; just clean up locally (no voice-leave —
      // we're already gone server-side).
      if (ev.room_id === connectedRoomId.value) teardown();
      break;
    case "voice-force-muted":
      // A moderator asked us to mute. Honor it; the propagation to peers happens
      // inside applyMute. (Ignoring it just earns a kick.)
      if (ev.room_id === connectedRoomId.value) applyMute(true);
      break;
    case "voice-error":
      if (ev.room_id !== connectedRoomId.value) break;
      // Only a *join* failure tears down our optimistic join. A `forbidden` here
      // is a rejected moderation action by an actor who may well be happily in the
      // call — tearing that down would punish them for clicking a stale button.
      if (ev.error === "voice_disabled" || ev.error === "not_a_member") {
        teardown();
      } else if (ev.error === "share_full") {
        // The one refusal a member needs words for: the presenter's connection
        // is already carrying as many viewers as it can.
        watchingShare.value = false;
        shareError.value = shareFullMessage(ev.limit ?? 0);
      }
      break;
  }
}

function teardown(): void {
  // A camera or a share left running after the call ends is a live capture
  // light on somebody's laptop with nothing behind it.
  for (const track of cameraStream?.getTracks() ?? []) track.stop();
  for (const track of shareStream?.getTracks() ?? []) track.stop();
  cameraStream = null;
  shareStream = null;
  cameraOn.value = false;
  shareOwner.value = null;
  shareStreamId.value = null;
  shareWatchers.value = [];
  watchingShare.value = false;
  shareError.value = null;
  for (const id of [...peers.keys()]) removePeer(id);
  stopLevels();
  stopStats();
  stopVad();
  removePttListeners();
  turnIce = null;
  pttHeld = false;
  if (localStream) {
    localStream.getTracks().forEach((t) => t.stop());
    localStream = null;
  }
  connectedRoomId.value = null;
  participants.value = [];
  muted.value = false;
  self = null;
}

// -- realtime wiring (driven by AppShell's session-long subscription) -----

// The app-level realtime subscription (AppShell) forwards every event here, so
// presence flows whether or not we're in a call — no second socket subscription.
export function handleVoiceEvent(ev: RealtimeEvent): void {
  onEvent(ev);
}

// Ask the server for the current roster of every room we're a member of that has
// a live call. Sent on each (re)connect (AppShell wires it to useRealtime.onOpen)
// so a call already in progress when we connect still surfaces.
export function requestVoicePresenceSync(): void {
  useRealtime().send({ type: "voice-presence-sync" });
}

// On logout, drop presence so a stale roster can't linger across sessions.
export function clearVoicePresence(): void {
  livePresence.value = new Map();
}

// -- public actions ------------------------------------------------------

export async function joinCall(roomId: string, selfArg: CallSelf): Promise<void> {
  if (connectedRoomId.value === roomId) return;
  if (connectedRoomId.value) await leaveCall();
  // Acquire the mic first: if the user denies permission, never open the bar.
  try {
    localStream = await navigator.mediaDevices.getUserMedia({ audio: audioConstraints() });
  } catch {
    localStream = null;
    return; // permission denied / no device — silently abort the join
  }
  self = selfArg;
  connectedRoomId.value = roomId;
  muted.value = false;
  pttHeld = false;
  makeSelfMeter(); // analysis clone — must exist before the VAD gate reads it
  // open-mic transmits immediately; ptt waits for the key; voice-activity waits
  // for the gate to open. Start the gate first so applyTrackState sees its state.
  if (voicePrefs.inputMode === "voice-activity") startVad();
  applyTrackState();
  addPttListeners();
  startLevels();
  startStats();
  rebuild(); // show self immediately
  // Fetch the TURN relay credential before announcing the join, so it's in the
  // ICE config by the time the handshake starts creating peer connections.
  await loadTurnCreds();
  rt = useRealtime();
  rt.ensureConnected();
  rt.send({ type: "voice-join", room_id: roomId });
}

export async function leaveCall(): Promise<void> {
  if (connectedRoomId.value) rt?.send({ type: "voice-leave", room_id: connectedRoomId.value });
  teardown();
}

// -- transmit gating (mute + push-to-talk) -------------------------------

// Whether the PTT key is currently held. Only meaningful in "ptt" input mode.
let pttHeld = false;

// The mic transmits when not manually muted AND the active input mode says so:
// open-mic = always, push-to-talk = while the key is held, voice-activity =
// while the noise gate is open. This single predicate is the source of truth
// for the track's enabled flag — mute and the modes compose instead of fighting.
function transmitting(): boolean {
  if (muted.value) return false;
  switch (voicePrefs.inputMode) {
    case "ptt":
      return pttHeld;
    case "voice-activity":
      return vadOpen;
    default:
      return true; // open-mic
  }
}

function applyTrackState(): void {
  localStream?.getAudioTracks().forEach((t) => (t.enabled = transmitting()));
}

function applyMute(value: boolean): void {
  if (!localStream || muted.value === value) return;
  muted.value = value;
  applyTrackState();
  // Tell every peer so their mic glyph reflects our manual mute state.
  for (const id of peers.keys()) signal(id, { muted: muted.value });
  rebuild();
}

export async function toggleMute(): Promise<void> {
  applyMute(!muted.value);
}

// Switch input mode. Resets any held/gate state and starts or stops the VAD loop
// so flipping modes mid-call takes effect immediately (e.g. → PTT closes an open
// mic; → voice-activity begins gating).
export function setInputMode(mode: InputMode): void {
  voicePrefs.inputMode = mode;
  pttHeld = false;
  if (connectedRoomId.value && mode === "voice-activity") startVad();
  else stopVad();
  applyTrackState();
}

function isTypingTarget(): boolean {
  const el = document.activeElement as HTMLElement | null;
  if (!el) return false;
  return el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.isContentEditable;
}

function onPttKeyDown(e: KeyboardEvent): void {
  if (voicePrefs.inputMode !== "ptt" || e.code !== voicePrefs.pttKey) return;
  if (e.repeat || isTypingTarget()) return; // ignore auto-repeat and text entry
  e.preventDefault();
  if (!pttHeld) {
    pttHeld = true;
    applyTrackState();
  }
}

function onPttKeyUp(e: KeyboardEvent): void {
  if (e.code !== voicePrefs.pttKey || !pttHeld) return;
  e.preventDefault();
  pttHeld = false;
  applyTrackState();
}

// Release on focus loss / tab hide so a keyup we never see can't pin the mic open.
function releasePtt(): void {
  if (!pttHeld) return;
  pttHeld = false;
  applyTrackState();
}
function onVisibility(): void {
  if (document.hidden) releasePtt();
}

function addPttListeners(): void {
  window.addEventListener("keydown", onPttKeyDown);
  window.addEventListener("keyup", onPttKeyUp);
  window.addEventListener("blur", releasePtt);
  document.addEventListener("visibilitychange", onVisibility);
}
function removePttListeners(): void {
  window.removeEventListener("keydown", onPttKeyDown);
  window.removeEventListener("keyup", onPttKeyUp);
  window.removeEventListener("blur", releasePtt);
  document.removeEventListener("visibilitychange", onVisibility);
}

// Moderation actions — emit the signaling request; the server enforces the
// privilege (chat/ws.py). The UI only decides whether to *offer* these.
/**
 * Say that a share has started: a short tone, and the room's own notice.
 *
 * Deliberately NOT an auto-join. Watching costs the presenter an upload, so it
 * stays something a person chooses — the sound exists precisely because nothing
 * else changes on screen until they do.
 */
function announceShare(): void {
  try {
    // Two short notes rather than a sample: no asset to ship, no request to
    // make, and it cannot fail to load at the moment it is needed.
    const ctx = new AudioContext();
    const gain = ctx.createGain();
    gain.gain.setValueAtTime(SHARE_TONE_GAIN, ctx.currentTime);
    gain.connect(ctx.destination);
    for (const [index, hz] of [SHARE_TONE_LOW, SHARE_TONE_HIGH].entries()) {
      const osc = ctx.createOscillator();
      osc.frequency.value = hz;
      osc.connect(gain);
      osc.start(ctx.currentTime + index * SHARE_TONE_STEP);
      osc.stop(ctx.currentTime + index * SHARE_TONE_STEP + SHARE_TONE_STEP);
    }
    setTimeout(() => void ctx.close(), SHARE_TONE_CLEANUP_MS);
  } catch {
    // Autoplay policy, or no audio device. The banner still appears; a missing
    // chime is not worth a word to anybody.
  }
}

/** Whether this device's camera is on. */
export function isCameraOn(): boolean {
  return cameraOn.value;
}

/** Who is sharing their screen here, `null` when nobody is. */
export function shareOwnerId(): string | null {
  return shareOwner.value;
}

export function isWatchingShare(): boolean {
  return watchingShare.value;
}

/** The last refusal from the server — a full share — or null. */
export function shareRefusal(): string | null {
  return shareError.value;
}

/**
 * Turn the camera on or off mid-call.
 *
 * Adding or removing a track changes what the connection carries, so every peer
 * has to be re-offered. That is what perfect negotiation above is for: several
 * people can do this at the same moment and the offers will collide.
 */
export async function setCamera(on: boolean): Promise<void> {
  if (!connectedRoomId.value || on === cameraOn.value) return;
  if (!on) {
    for (const track of cameraStream?.getTracks() ?? []) track.stop();
    cameraStream = null;
    cameraOn.value = false;
    // Remove OUR sender rather than relying on the stopped track: a stopped
    // track still occupies its transceiver, and the far side would keep a dead
    // tile until the next renegotiation told it otherwise.
    for (const peer of peers.values()) {
      for (const sender of peer.pc.getSenders()) {
        if (sender.track?.kind === "video") peer.pc.removeTrack(sender);
      }
    }
    renegotiateAll();
    rebuild();
    return;
  }
  try {
    cameraStream = await navigator.mediaDevices.getUserMedia({ video: CAMERA_CONSTRAINTS });
  } catch {
    // Denied or no camera. Nothing to say beyond leaving the button off — the
    // browser has already shown its own permission refusal.
    cameraOn.value = false;
    return;
  }
  const track = cameraStream.getVideoTracks()[0];
  for (const peer of peers.values()) {
    const sender = peer.pc.addTrack(track, cameraStream);
    void limitBitrate(sender, MAX_BITRATE.camera);
  }
  cameraOn.value = true;
  renegotiateAll();
  rebuild();
}

/**
 * Start sharing this screen.
 *
 * [content] is the sharer's own answer to "is this mostly still or mostly
 * moving", because only they know whether it is a spreadsheet or a boss fight —
 * and the two want opposite trades (voiceMedia.ts).
 */
export async function startShare(content: ShareContent): Promise<boolean> {
  const room = connectedRoomId.value;
  if (!room || shareOwner.value) return false;
  try {
    shareStream = await navigator.mediaDevices.getDisplayMedia({
      video: shareConstraints(content),
      audio: false,
    });
  } catch {
    return false; // Cancelled the picker, or no permission.
  }
  const track = shareStream.getVideoTracks()[0];
  track.contentHint = shareHint(content);
  shareBitrate = content === "motion" ? MAX_BITRATE.motion : MAX_BITRATE.detail;
  // Stopping from the browser's own "stop sharing" bar has to end the share
  // properly, not just kill the track and leave the room believing it is live.
  track.onended = () => void stopShare();
  // **The track goes to NOBODY yet.** That is what makes the viewer cap bound
  // anything: in a mesh the uplink is paid per CONNECTION carrying the track,
  // not per person who pressed Watch. Each
  // viewer is added when the server admits them, and only then.
  // The stream id travels with the claim: it is how every receiver will tell
  // this apart from the same person's camera.
  rt?.send({ type: "voice-share", room_id: room, stream_id: shareStream.id });
  return true;
}

export async function stopShare(): Promise<void> {
  const room = connectedRoomId.value;
  for (const track of shareStream?.getTracks() ?? []) track.stop();
  shareStream = null;
  for (const [id, peer] of peers) {
    if (!peer.shareSender) continue;
    peer.pc.removeTrack(peer.shareSender);
    peer.shareSender = null;
    void renegotiate(peer, id);
  }
  shareWatchers.value = [];
  if (room) rt?.send({ type: "voice-unshare", room_id: room });
}

/** Stop sending our screen to one person. Theirs is a cost on OUR connection,
 *  so removing them is ours to do. */
export function dropViewer(userId: string): void {
  const room = connectedRoomId.value;
  if (!room) return;
  rt?.send({ type: "voice-drop-viewer", room_id: room, user_id: userId });
}

/** Who is currently watching our share. */
export function shareWatcherIds(): string[] {
  return shareWatchers.value;
}

/**
 * Ask to watch the share, or stop watching.
 *
 * Opt-in, and the ask can be REFUSED: in a mesh the presenter uploads a
 * separate copy to every viewer, so the audience size is a limit on somebody's
 * home connection rather than on this server. The refusal arrives as
 * `voice-error`/`share_full` and is shown as copy, not swallowed.
 */
export function watchShare(on: boolean): void {
  const room = connectedRoomId.value;
  if (!room || !shareOwner.value) return;
  shareError.value = null;
  rt?.send({ type: on ? "voice-watch" : "voice-unwatch", room_id: room });
  watchingShare.value = on;
}

export function kickParticipant(roomId: string, targetId: string): void {
  useRealtime().send({ type: "voice-kick", room_id: roomId, target: targetId });
}
export function forceMuteParticipant(roomId: string, targetId: string): void {
  useRealtime().send({ type: "voice-force-mute", room_id: roomId, target: targetId });
}

// Switch the capture device mid-call: re-acquire with the new mic, hot-swap the
// track into every peer connection (replaceTrack — no renegotiation), then stop
// the old track. Outside a call we just persist; it's applied on the next join.
export async function setMicDevice(deviceId: string): Promise<void> {
  voicePrefs.micDeviceId = deviceId;
  if (!connectedRoomId.value) return;
  let next: MediaStream;
  try {
    next = await navigator.mediaDevices.getUserMedia({ audio: audioConstraints() });
  } catch {
    return; // device unavailable — keep the current one
  }
  const newTrack = next.getAudioTracks()[0];
  if (!newTrack) return;
  // Carry the current transmit state onto the new track so a switch doesn't
  // un-mute us (or open a push-to-talk mic that should be closed).
  newTrack.enabled = transmitting();
  await Promise.all(
    [...peers.values()].map((peer) => {
      const sender = peer.pc.getSenders().find((s) => s.track?.kind === "audio");
      return sender ? sender.replaceTrack(newTrack).catch(() => {}) : Promise.resolve();
    }),
  );
  if (localStream) localStream.getTracks().forEach((t) => t.stop());
  localStream = next;
  makeSelfMeter(); // re-tap (clone) the new device for the ring + VAD gate
}

// Re-route every peer's audio element to the chosen output device.
export async function setSpeakerDevice(deviceId: string): Promise<void> {
  voicePrefs.speakerDeviceId = deviceId;
  for (const peer of peers.values()) {
    if (peer.audioEl) applySink(peer.audioEl);
  }
}

// Per-peer output gain. Persisted (re-applied when the peer's audio element is
// recreated) and applied live to the playing element. 1 = 100%.
export function setPeerOutputVolume(peerId: string, vol: number): void {
  setPeerVolume(peerId, vol);
  const peer = peers.get(peerId);
  if (peer?.audioEl) peer.audioEl.volume = vol;
}
