import { computed, nextTick, onScopeDispose, ref, type InjectionKey } from "vue";
import { api } from "../api/client";
import { adminApi } from "../api/admin";
import {
  chatApi,
  type ChatMessage as Msg,
  type ChatRoom,
  type PollDraft,
} from "../api/chat";
import type { PinWindow } from "../api/pins";
import { type Author, type TipTapDoc } from "../api/posts";
import { useRealtime, type ReactionEvent, type RealtimeEvent } from "./useRealtime";
import { useSessionStore } from "../stores/session";
import { stripHtml } from "../utils/html";
import { isSilenced, type NotifyLevel } from "../utils/notifyLevel";
import { applyReactionFrame } from "../utils/reactions";
import { pruneDrafts } from "../utils/drafts";
import { firstUnreadId } from "../utils/unread";
import { lastOwnMessage as lastOwn } from "../utils/ownMessage";
import { maskBlocked } from "../utils/blockedMessage";
import { byPin, byPlace } from "../utils/roomOrder";
import { useBlocksStore } from "../stores/blocks";

// Per-room conversation state. Timelines stay keyed by room so switching
// channels is instant (the previous room's history is still in hand) over the
// one shared socket. A thin single-room facade (activeRoomId + computed
// messages/…) is what RoomView consumes.
interface Thread {
  messages: Msg[];
  cursor: string | null;
  pinned: Msg[];
  loaded: boolean;
  // Where reading stopped when this room was last OPENED — the anchor for the
  // "New messages" line. Captured once per open and then left alone: a line
  // that chased new arrivals down the screen would be a line you can never
  // catch up to.
  unreadAt: string | null;
}

// Shared chat orchestration: room list, per-room timelines, realtime socket,
// send/edit/delete/promote, typing, unread bookkeeping. AppShell creates ONE
// instance and provides it app-wide, so the channel sidebar and the open room
// read the same state rather than two copies drifting apart.
export function useChat() {
  const session = useSessionStore();
  const blocks = useBlocksStore();
  const selfId = computed(() => session.user?.id ?? null);
  // "isAdmin" here gates moderation affordances (Remove/pin) — now the
  // moderate_content capability (admins hold it implicitly).
  const isAdmin = computed(() => session.can("moderate_content"));

  const rooms = ref<ChatRoom[]>([]);
  const activeRoomId = ref<string | null>(null);
  const scroller = ref<HTMLElement | null>(null);

  const newDmOpen = ref(false);
  const userQuery = ref("");
  const userResults = ref<Author[]>([]);

  // A single message is edited at a time across the app. The text itself lives
  // in the composer now — a separate plain-text buffer was what made an edit
  // lossy.
  const editing = ref<Msg | null>(null);

  // Bumped when this client sends into the open room. The room's info panel
  // summarizes the room (its shared-links list) and lives in the shell rail, so
  // the conversation cannot just call a function on it — it announces
  // the send here and anything summarizing the room refreshes off that.
  const sendTick = ref(0);
  function noteSent(): void {
    sendTick.value += 1;
  }

  // Per-room timelines, typing actors, and OTHER-member read markers.
  const threads = ref<Record<string, Thread>>({});
  const typingByRoom = ref<Record<string, Map<string, number>>>({});
  // receipts: roomId → userId → ISO ts, seeded on open + advanced by `read` events.
  const receipts = ref<Record<string, Record<string, string>>>({});

  // Actions create-on-demand via thread(); reads use threadOf() (no side effects,
  // so it's safe inside computeds — undefined until a room is first opened).
  function thread(roomId: string): Thread {
    // Read it back OUT of `threads` rather than returning the object we just
    // put in. `threads` is a ref, so what it stores is a reactive proxy and the
    // local literal is not — and the first open of a room went
    //     const t = thread(id)   // the raw literal, first time only
    //     t.messages = […]       // mutates the raw object: nothing is notified
    // so the timeline stayed empty until some unrelated change (a typing frame,
    // a room-list refresh) happened to invalidate the computed, which then read
    // the same underlying array and found it full. Second visit worked because
    // by then the entry existed and this returned the proxy. That is exactly the
    // "empty until I click away and back, sometimes" bug.
    if (!threads.value[roomId]) {
      threads.value[roomId] = { messages: [], cursor: null, pinned: [], loaded: false, unreadAt: null };
    }
    return threads.value[roomId];
  }
  function threadOf(roomId: string | null): Thread | undefined {
    return roomId ? threads.value[roomId] : undefined;
  }
  function roomById(roomId: string): ChatRoom | undefined {
    return rooms.value.find((r) => r.id === roomId);
  }
  const activeRoom = computed(() => rooms.value.find((r) => r.id === activeRoomId.value) ?? null);

  // --- single-room facade (RoomView) ----------------------------------------
  const messages = computed(() => threadOf(activeRoomId.value)?.messages ?? []);
  const pinnedMessages = computed(() => threadOf(activeRoomId.value)?.pinned ?? []);
  const nextCursor = computed(() => threadOf(activeRoomId.value)?.cursor ?? null);
  // The open room's "New messages" anchor, and the first message under it.
  const unreadAt = computed(() => threadOf(activeRoomId.value)?.unreadAt ?? null);
  const firstUnread = computed(() => firstUnreadId(messages.value, unreadAt.value, selfId.value));
  const hasMore = computed(() => nextCursor.value !== null);

  function roomTitle(room: ChatRoom): string {
    if (room.kind === "standing") return room.name ?? "Room";
    const other = room.members.find((m) => m.id !== selfId.value);
    return other?.display_name ?? "Direct message";
  }
  function canModerateRoom(room: ChatRoom | null | undefined): boolean {
    return isAdmin.value || room?.role === "admin";
  }
  const canModerateActive = computed(() => canModerateRoom(activeRoom.value));

  function preview(m: Msg): string {
    if (m.removed) return "deleted message";
    return stripHtml(m.body_html);
  }

  // Typing label for a given room (active room by default for the facade).
  function typingLabelFor(roomId: string | null): string {
    if (!roomId) return "";
    const map = typingByRoom.value[roomId];
    if (!map || map.size === 0) return "";
    const room = roomById(roomId);
    const names = [...map.keys()]
      .map((uid) => room?.members.find((m) => m.id === uid)?.display_name)
      .filter((n): n is string => !!n);
    if (names.length === 0) return "";
    return names.length === 1 ? `${names[0]} is typing…` : "Several people are typing…";
  }
  const typingLabel = computed(() => typingLabelFor(activeRoomId.value));

  /** The viewer's most-recent non-deleted message in [roomId]. */
  function lastOwnIn(roomId: string | null): Msg | null {
    return lastOwn(threadOf(roomId)?.messages ?? [], selfId.value);
  }
  // The active room's, for the "Seen" anchor. The ↑ shortcut asks the same
  // question of a room it names itself, because ChatConversation is reused for
  // rooms that are not the active one.
  const lastOwnMessage = computed(() => lastOwnIn(activeRoomId.value));
  const lastOwnMessageId = computed(() => lastOwnMessage.value?.id ?? null);
  const seenLabel = computed(() => {
    const m = lastOwnMessage.value;
    const room = activeRoom.value;
    if (!m || !room) return null;
    const roomReceipts = receipts.value[room.id] ?? {};
    const msgTs = Date.parse(m.created_at);
    const seenBy = room.members.filter(
      (mem) =>
        mem.id !== selfId.value &&
        roomReceipts[mem.id] &&
        Date.parse(roomReceipts[mem.id]) >= msgTs,
    );
    if (seenBy.length === 0) return null;
    if (room.kind === "dm") return "Seen";
    return `Seen by ${seenBy.length}`;
  });

  async function scrollToBottom() {
    await nextTick();
    if (scroller.value) scroller.value.scrollTop = scroller.value.scrollHeight;
  }

  async function loadRooms() {
    const res = await chatApi.rooms();
    rooms.value = res.data.items;
    // Drafts for rooms they are no longer in. Without this a half-written
    // message survives leaving a room and would reappear if they were ever
    // added back — a sentence from months ago, in a room they had left.
    pruneDrafts(rooms.value.map((r) => r.id));
  }

  // Load (or reload) a room's timeline, pins, and receipts; mark it read.
  async function openRoom(roomId: string) {
    const t = thread(roomId);
    // Before anything else: the room list's last_read_at is the boundary, and
    // markRead below is about to move it to now. Read it first or the line has
    // nothing to anchor to.
    t.unreadAt = roomById(roomId)?.last_read_at ?? null;
    const res = await chatApi.messages(roomId);
    // Server returns newest-first; display oldest-first.
    t.messages = [...res.data.items].reverse();
    t.cursor = res.data.next_cursor;
    t.loaded = true;
    const room = roomById(roomId);
    // Both marks clear on the same action, because both mean "this room is
    // waiting on you" and opening it is the answer to both. Splitting them —
    // clearing the count when the notification is read instead — would empty a
    // room's badge because somebody glanced at the bell.
    if (room) {
      room.unread_count = 0;
      room.mention_count = 0;
    }
    await chatApi.markRead(roomId);
    try {
      const r = await chatApi.receipts(roomId);
      receipts.value = { ...receipts.value, [roomId]: r.data.receipts };
    } catch {
      // non-fatal — live `read` events will still populate it
    }
    try {
      const p = await chatApi.pinnedMessages(roomId);
      t.pinned = p.data.items;
    } catch {
      // non-fatal
    }
  }

  // Refetch a room's current state instead of patching it from a frame. This
  // answers a `room_refresh` nudge (a change too large for the socket) and a
  // reconnect (frames sent while the socket was down are simply gone — delivery
  // is fire-and-forget). Merges by upsert so older loaded pages and the scroll
  // position survive the refresh.
  async function refreshRoom(roomId: string) {
    const t = threadOf(roomId);
    if (t?.loaded) {
      try {
        const res = await chatApi.messages(roomId);
        for (const m of [...res.data.items].reverse()) upsertInThread(roomId, m);
        const p = await chatApi.pinnedMessages(roomId);
        t.pinned = p.data.items;
        if (roomId === activeRoomId.value) {
          await chatApi.markRead(roomId);
          const r = await chatApi.receipts(roomId);
          receipts.value = { ...receipts.value, [roomId]: r.data.receipts };
        }
      } catch {
        // transient — the next frame, reconnect, or navigation refetches
      }
    }
    // Sidebar state (ordering, unread, last_message) comes from the server —
    // recomputing it locally here would duplicate bumpRoom's rules.
    void loadRooms();
  }

  async function selectRoom(room: ChatRoom) {
    activeRoomId.value = room.id;
    editing.value = null;
    await openRoom(room.id);
    await scrollToBottom();
  }

  async function loadOlderIn(roomId: string) {
    const t = thread(roomId);
    if (!t.cursor) return;
    const res = await chatApi.messages(roomId, t.cursor);
    t.messages = [...[...res.data.items].reverse(), ...t.messages];
    t.cursor = res.data.next_cursor;
  }
  async function loadOlder() {
    if (activeRoomId.value) await loadOlderIn(activeRoomId.value);
  }

  /**
   * Get a specific message into the timeline, for anything that names one — a
   * mention's notification, a pinned row, the quote above a reply.
   *
   * One request, not a walk: `until` asks the server to read back far enough to
   * include it, so a parent two hundred messages up costs the same as one two
   * messages up. The server bounds how far that goes (UNTIL_MAX) and says
   * whether it got there, because a jump that scrolls nowhere is worse than one
   * that admits it can't.
   *
   * Returns whether it is loaded — the caller decides what to do about a no.
   */
  async function ensureLoaded(roomId: string, messageId: string): Promise<boolean> {
    const t = thread(roomId);
    if (t.messages.some((m) => m.id === messageId)) return true;
    if (!t.cursor) return false;
    const res = await chatApi.messages(roomId, t.cursor, messageId);
    t.messages = [...[...res.data.items].reverse(), ...t.messages];
    t.cursor = res.data.next_cursor;
    return t.messages.some((m) => m.id === messageId);
  }

  function upsertInThread(roomId: string, m: Msg) {
    const t = thread(roomId);
    const idx = t.messages.findIndex((x) => x.id === m.id);
    if (idx >= 0) {
      t.messages[idx] = m;
      return;
    }
    t.messages.push(m);
    // A NEW reply has to bump the count on what it answers. reply_count is
    // computed when a page is serialized, so without this the parent keeps
    // claiming the number it had when you opened the room — you reply and the
    // "2 replies" above it never becomes 3.
    const parentId = m.reply_to?.id;
    if (!parentId) return;
    const parent = t.messages.find((x) => x.id === parentId);
    if (parent) parent.reply_count += 1;
    const pinnedParent = t.pinned.find((x) => x.id === parentId);
    if (pinnedParent) pinnedParent.reply_count += 1;
  }

  async function sendIn(
    roomId: string,
    doc: TipTapDoc,
    replyToId?: string | null,
    poll?: PollDraft,
  ) {
    const res = await chatApi.send(roomId, doc, replyToId, poll);
    upsertInThread(roomId, res.data); // WS will also deliver; upsert dedupes
    return res.data;
  }
  async function onSend(doc: TipTapDoc, replyToId?: string | null) {
    if (!activeRoomId.value) return;
    await sendIn(activeRoomId.value, doc, replyToId);
    await scrollToBottom();
  }

  function startEdit(m: Msg) {
    editing.value = m;
  }
  /**
   * Rewrite the last thing you said in [roomId] — what ↑ reaches for.
   *
   * Returns the message so the caller can point at it, or null when there is
   * nothing of yours here to rewrite. Silence is the right answer to that: the
   * key was pressed in an empty box, and an error for a key you may not have
   * meant to press is worse than nothing happening.
   */
  function editLastOwn(roomId: string): Msg | null {
    const m = lastOwnIn(roomId);
    if (m) editing.value = m;
    return m;
  }
  /**
   * Save a rewrite.
   *
   * Takes the composer's own doc, so an edit keeps the message's mentions,
   * pictures, attachments, link cards and spoilers. A doc rebuilt from plain
   * text would drop them all silently, because paragraphs of text are a
   * perfectly valid message.
   */
  async function saveEdit(doc: TipTapDoc) {
    const target = editing.value;
    if (!target) return;
    await chatApi.edit(target.id, doc);
    editing.value = null;
  }
  async function onDelete(m: Msg) {
    if (!window.confirm("Delete this message?")) return;
    await chatApi.remove(m.id);
  }
  async function onAdminDelete(m: Msg) {
    // Admin hard-delete of someone else's message; the resulting realtime
    // message_deleted event updates the timeline for everyone (incl. this admin).
    if (!window.confirm("Remove this message for everyone? This cannot be undone.")) return;
    await adminApi.deleteMessage(m.id);
  }

  let searchTimer: ReturnType<typeof setTimeout> | undefined;
  function searchUsers() {
    if (searchTimer) clearTimeout(searchTimer);
    const q = userQuery.value.trim();
    if (!q) {
      userResults.value = [];
      return;
    }
    searchTimer = setTimeout(async () => {
      try {
        const res = await api.get<{ items: Author[] }>(`/api/users/search?q=${encodeURIComponent(q)}`);
        userResults.value = res.data.items.filter((u) => u.id !== selfId.value);
      } catch {
        userResults.value = [];
      }
    }, 200);
  }

  async function startDm(userId: string): Promise<ChatRoom> {
    const res = await chatApi.createDm(userId);
    newDmOpen.value = false;
    userQuery.value = "";
    userResults.value = [];
    if (!rooms.value.some((r) => r.id === res.data.id)) rooms.value.unshift(res.data);
    return res.data;
  }

  /** A named conversation with several people — the web counterpart of the
   *  app's "New group". The endpoint has always accepted it (`kind: "standing"`
   *  with member_ids); only the web surface for it was missing. Note this is a
   *  standing ROOM in the main space, not a space with channels — those are
   *  created from Groups, and conflating the two is the mistake this comment
   *  exists to prevent. */
  async function startGroup(name: string, memberIds: string[]): Promise<ChatRoom> {
    const res = await chatApi.createStanding(name, memberIds);
    newDmOpen.value = false;
    userQuery.value = "";
    userResults.value = [];
    if (!rooms.value.some((r) => r.id === res.data.id)) rooms.value.unshift(res.data);
    return res.data;
  }

  function bumpRoom(roomId: string, last: Msg) {
    const room = roomById(roomId);
    if (!room) {
      void loadRooms();
      return;
    }
    room.last_message = last;
    // Don't accrue unread for the room the viewer currently has open. Exactly
    // one room can be on screen at a time, so the active room IS the whole
    // answer — no docked panels to consider.
    const viewing = roomId === activeRoomId.value;
    if (!viewing && last.author?.id !== selfId.value) {
      room.unread_count += 1;
    } else if (viewing && last.author?.id !== selfId.value) {
      void chatApi.markRead(roomId);
    }
    rooms.value = [room, ...rooms.value.filter((r) => r.id !== roomId)];
  }

  // Update a message wherever it lives (pin/delete arrive without an active-room context).
  function patchMessage(messageId: string, patch: Partial<Msg>) {
    for (const t of Object.values(threads.value)) {
      const idx = t.messages.findIndex((x) => x.id === messageId);
      if (idx >= 0) t.messages[idx] = { ...t.messages[idx], ...patch };
    }
  }

  // Mark these messages of the room as promoted into a new post.
  function markPromoted(roomId: string, postId: string, messageIds: string[], replyCount = 0) {
    const t = threads.value[roomId];
    if (!t) return;
    const ids = new Set(messageIds);
    t.messages = t.messages.map((m) =>
      ids.has(m.id) && !m.promoted_in?.some((p) => p.post_id === postId)
        ? { ...m, promoted_in: [...(m.promoted_in ?? []), { post_id: postId, reply_count: replyCount }] }
        : m,
    );
  }

  // The post was taken down: its messages stop linking to it.
  function unmarkPromoted(roomId: string, postId: string) {
    const t = threads.value[roomId];
    if (!t) return;
    t.messages = t.messages.map((m) =>
      m.promoted_in?.some((p) => p.post_id === postId)
        ? { ...m, promoted_in: (m.promoted_in ?? []).filter((p) => p.post_id !== postId) }
        : m,
    );
  }

  // Set a post's reply count on every message of the room it holds.
  function setPostReplies(roomId: string, postId: string, count: number) {
    const t = threads.value[roomId];
    if (!t) return;
    t.messages = t.messages.map((m) =>
      m.promoted_in?.some((p) => p.post_id === postId)
        ? {
            ...m,
            promoted_in: m.promoted_in.map((p) => (p.post_id === postId ? { ...p, reply_count: count } : p)),
          }
        : m,
    );
  }

  // A reaction can land on a message we hold in two places at once — the
  // timeline and the pinned strip — and both are on screen together, so a patch
  // that reached only one would show the same message disagreeing with itself.
  function applyReaction(ev: ReactionEvent) {
    const self = selfId.value;
    for (const t of Object.values(threads.value)) {
      for (const list of [t.messages, t.pinned]) {
        const idx = list.findIndex((x) => x.id === ev.target_id);
        if (idx >= 0) {
          list[idx] = { ...list[idx], reactions: applyReactionFrame(list[idx].reactions, ev, self) };
        }
      }
    }
  }

  function handleEvent(ev: RealtimeEvent) {
    if (ev.type === "reaction") {
      // Posts belong to the feed's cards, which listen for themselves.
      if (ev.target_type === "message") applyReaction(ev);
    } else if (ev.type === "message" || ev.type === "message_edited") {
      // One payload reaches the whole room, so this is the only place a blocked
      // author can be filtered out of a LIVE message — everything the server
      // serves over HTTP is already filtered for the viewer who asked.
      const message = blocks.isBlocked(ev.message.author?.id)
        ? maskBlocked(ev.message)
        : ev.message;
      const t = threads.value[ev.room_id];
      if (t?.loaded) upsertInThread(ev.room_id, message);
      bumpRoom(ev.room_id, message);
    } else if (ev.type === "message_deleted") {
      patchMessage(ev.message_id, { removed: true, pinned: false });
      const t = threads.value[ev.room_id];
      if (t) t.pinned = t.pinned.filter((m) => m.id !== ev.message_id);
    } else if (ev.type === "message_pinned") {
      patchMessage(ev.message.id, {
        pinned: ev.message.pinned,
        pin_pending: ev.message.pin_pending,
        pin_starts_at: ev.message.pin_starts_at,
        pin_expires_at: ev.message.pin_expires_at,
      });
      const t = threads.value[ev.room_id];
      if (t && !t.pinned.some((m) => m.id === ev.message.id)) t.pinned = [ev.message, ...t.pinned];
    } else if (ev.type === "message_unpinned") {
      patchMessage(ev.message_id, { pinned: false });
      const t = threads.value[ev.room_id];
      if (t) t.pinned = t.pinned.filter((m) => m.id !== ev.message_id);
    } else if (ev.type === "messages_promoted") {
      markPromoted(ev.room_id, ev.post_id, ev.message_ids, ev.reply_count);
    } else if (ev.type === "messages_unpromoted") {
      unmarkPromoted(ev.room_id, ev.post_id);
    } else if ((ev.type === "post_reply" || ev.type === "post_reply_deleted") && ev.reply_count !== undefined) {
      // A reply lives on its post, never in the timeline. Only the chip on the
      // messages that post holds changes.
      setPostReplies(ev.room_id, ev.post_id, ev.reply_count);
    } else if (ev.type === "room_refresh") {
      void refreshRoom(ev.room_id);
    } else if (ev.type === "notification") {
      // The rail's mention count can only come from the server: a message frame
      // is broadcast to a whole room and cannot say which of its readers were
      // named in it. This nudge is per-recipient, so it is the one live signal
      // that "something here was for you", and the room list is where that
      // shows. The plain unread pip needs none of this — bumpRoom already has
      // everything it needs for that one.
      void loadRooms();
    } else if (ev.type === "read") {
      const room = receipts.value[ev.room_id] ?? {};
      receipts.value = {
        ...receipts.value,
        [ev.room_id]: { ...room, [ev.user_id]: ev.last_read_at },
      };
    } else if (ev.type === "typing") {
      markRoomTyping(ev.room_id);
      if (ev.user_id !== selfId.value) {
        const map = typingByRoom.value[ev.room_id] ?? new Map<string, number>();
        const existing = map.get(ev.user_id);
        if (existing) clearTimeout(existing);
        const handle = setTimeout(() => {
          const m = typingByRoom.value[ev.room_id];
          if (m) {
            m.delete(ev.user_id);
            typingByRoom.value = { ...typingByRoom.value, [ev.room_id]: new Map(m) };
          }
        }, 4000);
        map.set(ev.user_id, handle as unknown as number);
        typingByRoom.value = { ...typingByRoom.value, [ev.room_id]: new Map(map) };
      }
    }
  }

  // Rooms with someone currently typing (drives the rail's per-circle pulse).
  const typingRoomIds = ref<Set<string>>(new Set());
  const typingRoomTimers = new Map<string, ReturnType<typeof setTimeout>>();
  function markRoomTyping(roomId: string) {
    const existing = typingRoomTimers.get(roomId);
    if (existing) clearTimeout(existing);
    typingRoomTimers.set(
      roomId,
      setTimeout(() => {
        typingRoomTimers.delete(roomId);
        const s = new Set(typingRoomIds.value);
        s.delete(roomId);
        typingRoomIds.value = s;
      }, 4000),
    );
    if (!typingRoomIds.value.has(roomId)) {
      typingRoomIds.value = new Set(typingRoomIds.value).add(roomId);
    }
  }

  const realtime = useRealtime();
  const unsubscribe = realtime.subscribe(handleEvent);
  onScopeDispose(unsubscribe);

  // Catch-up after a reconnect. Frames sent while the socket was down are gone
  // for good (delivery is fire-and-forget), so "we just reconnected" gets the
  // same answer as a refresh nudge: go and look. The first open is skipped —
  // mount-time loads already fetched fresh state.
  let hadOpen = false;
  const offOpen = realtime.onOpen(() => {
    if (!hadOpen) {
      hadOpen = true;
      return;
    }
    if (activeRoomId.value) void refreshRoom(activeRoomId.value);
    else void loadRooms();
  });
  onScopeDispose(offOpen);

  // Throttled per room: the composer calls this on every keydown, but each
  // ping costs the server a DB transaction, and receivers keep a typist lit
  // for 4s per ping (handleEvent above) — so one ping per 2.5s of continuous
  // typing is indistinguishable from one per keystroke.
  const TYPING_PING_MS = 2500;
  const lastTypingPing = new Map<string, number>();
  function pingTyping(roomId?: string) {
    const id = roomId ?? activeRoomId.value;
    if (!id) return;
    const now = Date.now();
    if (now - (lastTypingPing.get(id) ?? 0) < TYPING_PING_MS) return;
    lastTypingPing.set(id, now);
    realtime.sendTyping(id);
  }

  // Total unread across rooms. A silenced room contributes nothing — it asked
  // not to be counted, and a badge is a count that interrupts.
  const totalUnread = computed(() =>
    rooms.value.reduce((n, r) => n + (isSilenced(r) ? 0 : r.unread_count || 0), 0),
  );

  function activityTs(r: ChatRoom): number {
    const t = r.last_message?.created_at ?? r.updated_at;
    return t ? Date.parse(t) : 0;
  }
  /**
   * The people you talk to, most recent first.
   *
   * Recency is right HERE and wrong for a channel. A conversation with a person
   * has no fixed home in a list — there is nothing to memorise the position of,
   * and the one who just spoke is the one you want. Unread lifts above that,
   * because a reply you haven't read is the strongest form of "recent".
   */
  const people = computed(() =>
    rooms.value
      .filter((r) => r.kind === "dm")
      .sort((a, b) => {
        const pinned = byPin(a, b);
        if (pinned !== null) return pinned;
        const aHot = !isSilenced(a) && a.unread_count > 0;
        const bHot = !isSilenced(b) && b.unread_count > 0;
        if (aHot !== bHot) return aHot ? -1 : 1;
        return activityTs(b) - activityTs(a);
      }),
  );

  /**
   * The channels, in an order that does not change.
   *
   * A place that moves is not a place. Sorted by recency, a channel would be
   * somewhere different every time you looked, so nobody could point at one
   * without reading first. Being able to do that without reading is most of
   * what makes a sidebar feel calm.
   *
   * The order is `rooms.position` — one somebody chose, and the same one every
   * member sees: an admin arranges the community's channels and this reads
   * that arrangement. The rule itself
   * lives in `utils/roomOrder`, where it can be tested.
   */
  const places = computed(() => rooms.value.filter((r) => r.kind !== "dm").sort(byPlace));

  /**
   * Clear every unread, and hand back how many conversations went quiet.
   *
   * Applied locally as well as on the server so the rail settles on the click
   * rather than on the round trip — and `last_read_at` moves with the counts,
   * because that field is what `openRoom` anchors the new-messages divider to.
   * Without it the next room you opened would draw a divider above messages you
   * had just declared read.
   */
  async function markAllRead(): Promise<number> {
    const res = await chatApi.markAllRead();
    const now = new Date().toISOString();
    for (const r of rooms.value) {
      r.unread_count = 0;
      r.mention_count = 0;
      r.last_read_at = now;
    }
    return res.data.rooms;
  }

  function patchRoom(roomId: string, patch: Partial<ChatRoom>) {
    const r = roomById(roomId);
    if (r) Object.assign(r, patch);
  }
  async function setPinned(roomId: string, pinned: boolean) {
    const maxOrder = Math.max(0, ...rooms.value.filter((r) => r.pinned).map((r) => r.pin_order ?? 0));
    patchRoom(roomId, { pinned, pin_order: pinned ? maxOrder + 1 : null });
    await chatApi.pin(roomId, pinned);
  }
  async function setNotifyLevel(roomId: string, level: NotifyLevel) {
    patchRoom(roomId, { notify_level: level });
    await chatApi.notifyLevel(roomId, level);
  }
  async function leaveRoom(roomId: string) {
    await chatApi.leave(roomId);
    rooms.value = rooms.value.filter((r) => r.id !== roomId);
    delete threads.value[roomId];
    if (activeRoomId.value === roomId) activeRoomId.value = null;
  }
  async function reorderPins(orderedIds: string[]) {
    orderedIds.forEach((id, i) => patchRoom(id, { pin_order: i }));
    await chatApi.reorderPins(orderedIds);
  }

  // Pin / unpin a message (room-admin or site-admin). Apply the returned state
  // locally too, in case our own pin broadcast is missed.
  async function pinMessage(m: Msg, pinned: boolean, window?: PinWindow) {
    const res = await chatApi.pinMessage(m.id, pinned, window);
    patchMessage(m.id, {
      pinned: res.data.pinned,
      pin_pending: res.data.pin_pending,
      pin_starts_at: res.data.pin_starts_at,
      pin_expires_at: res.data.pin_expires_at,
    });
    const t = threads.value[m.room_id];
    if (t) {
      t.pinned = t.pinned.filter((x) => x.id !== m.id);
      if (res.data.pinned) t.pinned = [res.data, ...t.pinned];
    }
  }

  return {
    selfId,
    isAdmin,
    rooms,
    activeRoomId,
    activeRoom,
    messages,
    hasMore,
    firstUnread,
    scroller,
    newDmOpen,
    userQuery,
    userResults,
    editing,
    typingLabel,
    lastOwnMessageId,
    seenLabel,
    pinnedMessages,
    sendTick,
    noteSent,
    canModerateActive,
    pinMessage,
    typingRoomIds,
    totalUnread,
    markAllRead,
    people,
    places,
    roomTitle,
    preview,
    setPinned,
    setNotifyLevel,
    leaveRoom,
    reorderPins,
    loadRooms,
    selectRoom,
    loadOlder,
    ensureLoaded,
    onSend,
    startEdit,
    editLastOwn,
    saveEdit,
    onDelete,
    onAdminDelete,
    searchUsers,
    startDm,
    startGroup,
    pingTyping,
    // multi-room (rail panels)
    threadOf,
    roomById,
    canModerateRoom,
    openRoom,
    loadOlderIn,
    sendIn,
    typingLabelFor,
  };
}

export type ChatApi = ReturnType<typeof useChat>;

// The rail provides its single useChat instance to the conversation panels.
export const CHAT_KEY: InjectionKey<ChatApi> = Symbol("chat");
