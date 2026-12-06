import type { ChatRoom } from "../api/chat";

/**
 * Whether this member can leave this room at all.
 *
 * You leave the thing you joined, never a room that came with it. A DM and a
 * room somebody was named into by hand are things they were admitted to, and
 * they can walk out of either. A space's channels and an everyone-room arrived
 * as a consequence of something else, and the way out of those is
 * `notify_level` — or, for a space's channels, leaving the space.
 *
 * The server refuses both cases (`mandatory_room`, `channel_of_space`). This is
 * so the UI never offers the button in the first place: a control that always
 * fails is worse than no control, and a DISABLED one is a question the member
 * is left holding with nothing to answer it.
 */
export function canLeave(room: Pick<ChatRoom, "auto_join" | "group_id">): boolean {
  return !room.auto_join && !room.group_id;
}
