import html
import re

from roundtable.notifications.levels import DEFAULT as NOTIFY_DEFAULT
from roundtable.content.pins import pin_active_now, pin_pending
from roundtable.models.chat import Message, Room, RoomMember
from roundtable.models.user import User

_TAG_RE = re.compile(r"<[^>]+>")
# A covered run, contents and all. Stripping tags alone would hand the hidden
# text straight to the quoted line above a reply — the one place a reader never
# chose to look at it.
_SPOILER_RE = re.compile(r'<span class="spoiler"[^>]*>.*?</span>', re.DOTALL)
# Generous on purpose. This is not what the reader SEES — the quote above a
# reply is one line, truncated by the client's own layout — it is what the
# client HAS when someone taps that line to expand it. At 120 the expansion had
# nothing to reveal: the rest of the message had never been sent. A cap past any
# real chat message means expanding is instant and needs no request, and the
# cost is paid only by messages that are actually replies.
_EXCERPT_LEN = 1000


def reply_snapshot(
    parent: Message | None, author: User | None, *, blocked: bool = False
) -> dict | None:
    """Compact quoted-message stub shown above a reply. Rendered from the live
    parent row, so a since-deleted original degrades to a 'deleted message' note.

    `blocked` degrades it the same way. Without this, blocking someone would
    still hand you their words every time anyone replied to them — the excerpt
    is the one place a hidden message is quoted back into the transcript."""
    if parent is None:
        return None
    if blocked:
        return {
            "id": str(parent.id), "author": None, "excerpt": "blocked message", "deleted": False,
        }
    if parent.deleted_at is not None:
        return {"id": str(parent.id), "author": None, "excerpt": "deleted message", "deleted": True}
    # Unescape AFTER stripping tags: body_html is escaped, so "I'm" is stored as
    # "I&#x27;m" and dropping the tags alone leaves the entity to be rendered
    # literally. The client interpolates this as text, never as HTML, so
    # decoding it here cannot inject markup.
    body = _SPOILER_RE.sub("spoiler", parent.body_html or "")
    text = html.unescape(_TAG_RE.sub(" ", body))
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > _EXCERPT_LEN:
        text = text[:_EXCERPT_LEN].rstrip() + "…"
    return {
        "id": str(parent.id),
        "author": author.to_public_dict() if author else None,
        "excerpt": text,
        "deleted": False,
    }


def serialize_message(
    message: Message,
    author: User | None,
    reactions: list | None = None,
    reply_to: dict | None = None,
    removed_by: User | None = None,
    poll: dict | None = None,
    reply_count: int = 0,
    redact_removed: bool = False,
    blocked: bool = False,
    promoted_in: list | None = None,
) -> dict:
    """A removed (soft-deleted) message reaches everyone as a tombstone, but its
    BODY only reaches the author and moderators (who can review/restore it).
    Pass redact_removed=True for any other viewer: the redaction happens here,
    server-side, so a removed body never rides the wire to someone who couldn't
    see it — hiding it in the client would only be a view-source away.

    `blocked` is the same treatment for a different reason: this viewer has
    blocked the author. A tombstone rather than a gap, so a conversation that
    replies to them still reads as a conversation instead of a sequence of
    non-sequiturs — and stripped HERE rather than in the client for exactly the
    reason above. The author is dropped too: a row reading "Blocked message" over
    their name and picture would deliver the person the viewer asked not to
    hear from, several times a screen."""
    removed = message.deleted_at is not None
    redacted = removed and redact_removed
    if blocked:
        return {
            "id": str(message.id),
            "client_id": message.client_id,
            "room_id": str(message.room_id),
            "thread_post_id": str(message.thread_post_id) if message.thread_post_id else None,
            "created_at": message.created_at.isoformat(),
            "author": None,
            "body_html": "",
            "body_json": None,
            "reactions": [],
            "reply_to": None,
            "pinned": False,
            "pin_pending": False,
            "pin_starts_at": None,
            "pin_expires_at": None,
            "edited": False,
            "removed": False,
            "removed_at": None,
            "removed_by": None,
            "poll": None,
            "reply_count": reply_count,
            "promoted_in": [],
            # The client renders the tombstone off this and nothing else.
            "blocked": True,
        }
    return {
        "id": str(message.id),
        # The sender's own id, echoed so a client can match this against the
        # copy it is holding. Rides the realtime frame for free, since the frame
        # is this dict.
        "client_id": message.client_id,
        "room_id": str(message.room_id),
        # Set on a reply to a promoted post: it belongs to that post, not to the
        # channel's timeline.
        "thread_post_id": str(message.thread_post_id) if message.thread_post_id else None,
        "created_at": message.created_at.isoformat(),
        "reply_to": reply_to,
        "pinned": pin_active_now(message.pinned_at, message.pin_starts_at, message.pin_expires_at),
        "pin_pending": pin_pending(message.pinned_at, message.pin_starts_at),
        "pin_starts_at": message.pin_starts_at.isoformat() if message.pin_starts_at else None,
        "pin_expires_at": message.pin_expires_at.isoformat() if message.pin_expires_at else None,
        "author": author.to_public_dict() if author else None,
        "body_html": "" if redacted else message.body_html,
        # The stored document, not just the rendered HTML.
        #
        # An editor needs what the message IS, not what it looks like: the HTML
        # keeps a file's id but only an image's src, and a mention's handle
        # rather than its user id — so rebuilding a body from it means guessing,
        # and guessing wrong deletes somebody's picture. Redacted with the body
        # for the same reasons, since it carries the same words.
        #
        # This rides the realtime frame too, which is only safe because an
        # oversized frame degrades to a `room_refresh` nudge rather than failing
        # (chat/realtime.py::frame_or_refresh).
        "body_json": None if redacted else message.body_json,
        "reactions": [] if removed else (reactions or []),
        "edited": message.edited_at is not None,
        "removed": removed,
        "removed_at": message.deleted_at.isoformat() if removed else None,
        "removed_by": removed_by.to_public_dict() if (removed and removed_by) else None,
        # A poll asked in this channel, or null. Its `you_voted` is what folds a
        # pinned poll away for someone who has already answered.
        "poll": poll,
        # How many live replies quote this message. The replies themselves stay
        # in the timeline where they were said — this only says there is a
        # thread worth gathering, so the client can offer to.
        "reply_count": reply_count,
        # The posts this message was promoted into, [{post_id, reply_count}]:
        # the channel marks it as promoted and links to where its replies are.
        "promoted_in": [] if removed else (promoted_in or []),
        # Always present so a client never has to distinguish "false" from
        # "this build didn't say".
        "blocked": False,
    }


def serialize_room(
    room: Room,
    members: list[User],
    *,
    last_message: dict | None = None,
    unread_count: int = 0,
    mention_count: int = 0,
    membership: RoomMember | None = None,
    group_name: str | None = None,
    group_avatar_path: str | None = None,
) -> dict:
    """Room shape for the room list. DM titles are derived client-side from
    members (excluding self); standing rooms use name. `membership` carries the
    requesting user's per-room prefs (pin/mute/role)."""
    return {
        "id": str(room.id),
        "kind": room.kind,
        "name": room.name,
        "auto_join": room.auto_join,
        # The space this channel belongs to, so the rail can group a member's
        # channels under it. NULL = the main space (community rooms and DMs).
        # `group_name` rides along because several spaces will each have a
        # `general`, and a flat list of identical names is unusable.
        "group_id": str(room.group_id) if room.group_id else None,
        "group_name": group_name,
        # The space's picture, so the rail can head its section with the space's
        # own identity rather than a line of small text. Rides the ROOM because
        # that is what the rail lists — asking for the group separately would be
        # a second request to draw a heading.
        "group_avatar_path": group_avatar_path,
        # Where this channel sits in its space's list, for everybody. A client
        # sorts by it rather than trusting the order it was handed, because a
        # room list is patched in place by live events and re-sorted after — the
        # arrangement has to survive arriving one room at a time. Meaningless on
        # a DM, which has no fixed home in a list.
        "position": room.position,
        "members": [m.to_public_dict() for m in members],
        "last_message": last_message,
        "unread_count": unread_count,
        # How many of those unread messages ADDRESSED this member by name.
        # Separate from unread_count because the rail asks two questions of a
        # room — is anything happening here, and is any of it for me — and one
        # number could only ever answer the first.
        "mention_count": mention_count,
        # Where this member stopped reading, so a client can draw the line they
        # left off at. It rides the ROOM LIST rather than the room's own open,
        # because opening a room marks it read — asking afterwards would only
        # ever return "just now", which is the one answer that can't draw a
        # line. Null for someone who has never opened it.
        "last_read_at": (
            membership.last_read_at.isoformat()
            if membership and membership.last_read_at
            else None
        ),
        "updated_at": room.updated_at.isoformat(),
        "pinned": membership.pin_order is not None if membership else False,
        "pin_order": membership.pin_order if membership else None,
        # How much this room may interrupt them: all | mentions | none.
        # Replaced a `muted` boolean — see notifications/levels.py.
        "notify_level": membership.notify_level if membership else NOTIFY_DEFAULT,
        "role": membership.role if membership else "member",
    }
