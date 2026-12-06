import type { TipTapDoc } from "../api/posts";
import { docHasContent } from "./docContent";
import { keysWithPrefix, readJson, removeKey, writeJson } from "./localStore";

/**
 * An unsent message, kept per room on this device.
 *
 * Local on purpose: a draft is not content. Syncing one across devices is a
 * different and much larger feature — it would need a server round trip per
 * keystroke, or a conflict rule for the same room open in two places — and
 * nobody has asked for it. What people ask for is that clicking another channel
 * does not throw away the sentence they were halfway through.
 *
 * Storage failures are swallowed by localStore: a draft that cannot be saved is
 * worth exactly one lost sentence, never an error in the middle of typing.
 */
const PREFIX = "rt.draft.";
const KEY = (roomId: string) => `${PREFIX}${roomId}`;

export function saveDraft(roomId: string, doc: TipTapDoc): void {
  // An empty doc CLEARS rather than storing an empty paragraph, or every room
  // ever opened would keep a draft forever and the composer would spend its
  // life restoring nothing.
  if (!docHasContent(doc)) {
    removeKey(KEY(roomId));
    return;
  }
  writeJson(KEY(roomId), doc);
}

export function loadDraft(roomId: string): TipTapDoc | null {
  const doc = readJson<TipTapDoc | null>(KEY(roomId), null);
  return doc && docHasContent(doc) ? doc : null;
}

export function clearDraft(roomId: string): void {
  removeKey(KEY(roomId));
}

/**
 * Drop drafts for rooms this member is no longer in.
 *
 * Without it a draft for a room someone left sits in storage forever, and would
 * reappear if they were ever added back — a sentence from months ago, in a room
 * they had left, with no way to have expected it.
 */
export function pruneDrafts(currentRoomIds: readonly string[]): void {
  const keep = new Set(currentRoomIds.map((id) => KEY(id)));
  keysWithPrefix(PREFIX)
    .filter((key) => !keep.has(key))
    .forEach(removeKey);
}
