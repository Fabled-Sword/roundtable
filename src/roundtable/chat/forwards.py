"""Forwarding a message into another conversation.

A forward is a SNAPSHOT, not a live reference: the words
are copied at the moment somebody forwards them and never look back. Editing the
original does not rewrite the forward, and deleting the original does not remove
it. That is the decision, not a limitation of this code — a forward is a
quotation, and a quotation that silently changes under you is worse than one that
is honestly of its time.

**Why the server builds the snapshot and the client may not.** The document a
client sends carries only `messageId`. Everything a reader sees — who said it,
where, when, and the words themselves — is filled in here, from the row. If the
client supplied the excerpt, anybody could post a forward card reading "Ana said
<whatever I like>" with Ana's name on it. Attribution IS the feature, so
attribution is not something a request gets to assert. `_render_file` builds its
href server-side for the same reason and says so.

**Access.** The FORWARDER must be able to see the message they are forwarding —
checked once, here, against their own membership. The people who then read the
forward are not checked: forwarding IS
the authorisation, the way it is for a forwarded email. Somebody with access chose
deliberately to relay this; gating the readers would break the only thing the
feature does.

**A snapshot is kept because it was STORED, never because the request says so.**
The first cut decided a node was "already resolved" when it carried an
`excerpt` — which handed the forgery back on a plate, since a client could send
the excerpt it wanted and be skipped as already done. Its own test caught it.

So the previous body is the only authority on what a message already quoted:
a forward whose id appears in the stored document keeps that document's
snapshot verbatim, and every other forward has its attrs thrown away and rebuilt
from the row. On a send there is no previous body, so everything is rebuilt.
That is what makes an edit unable to refresh a quotation OR to invent one.
"""
import html as _html
import re
import uuid

from sqlalchemy import select

from roundtable.models.chat import Message, Room, RoomMember
from roundtable.models.user import User
from roundtable.posts.render import collect_forwards

# Long enough to carry a real remark, short enough that a forward stays a
# quotation rather than becoming the message. Matches the reply stub's cap.
EXCERPT_LEN = 1000

_TAG_RE = re.compile(r"<[^>]+>")
_SPOILER_RE = re.compile(r"<span class=\"spoiler\"[^>]*>.*?</span>", re.DOTALL)


def _message_id(attrs: dict) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(attrs.get("messageId")))
    except (ValueError, AttributeError, TypeError):
        return None


def _stored_snapshots(previous) -> dict[str, dict]:
    """`messageId -> attrs` for the forwards a message ALREADY had.

    The only trustworthy record of what this message quotes, because the server
    wrote it. Anything a request supplies that is not in here is treated as an
    assertion, not as evidence.
    """
    out: dict[str, dict] = {}
    for node in collect_forwards(previous) if previous else []:
        attrs = node.get("attrs") or {}
        mid = attrs.get("messageId")
        if mid:
            out[str(mid)] = attrs
    return out


def excerpt_of(message: Message) -> str:
    """The quoted words: tags stripped, entities decoded, spoilers hidden.

    Same treatment as a reply stub, and for the same reason — this text is
    interpolated as TEXT by every client, never as HTML, and a covered word must
    not be uncovered just because somebody quoted it.
    """
    body = _SPOILER_RE.sub("spoiler", message.body_html or "")
    text = _html.unescape(_TAG_RE.sub(" ", body))
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > EXCERPT_LEN:
        text = text[:EXCERPT_LEN].rstrip() + "…"
    return text


async def resolve_forwards(db, doc, forwarder_id, previous=None) -> None:
    """Fill in every forward in `doc` that is not already stored, in place.

    A node whose message is gone, or whose room the forwarder is not in, is left
    with an empty snapshot and no id — the renderers drop it. Dropping beats
    raising: one unusable id in a long message should cost that quotation, not
    the whole send.
    """
    if forwarder_id is None:
        return
    stored = _stored_snapshots(previous)
    pending: list[tuple[dict, uuid.UUID]] = []
    for node in collect_forwards(doc):
        attrs = node.get("attrs") or {}
        kept = stored.get(str(attrs.get("messageId") or ""))
        if kept is not None:
            # Already quoted by this message: restore the stored attrs wholesale,
            # so an edit can neither refresh the quotation nor rewrite it.
            node["attrs"] = dict(kept)
            continue
        # Everything else is unverified. Keep the id and discard the rest rather
        # than reading around it — an attr this code does not know about today
        # is still an attr a client wrote.
        mid = _message_id(attrs)
        node["attrs"] = {"messageId": str(mid) if mid else None}
        if mid is not None:
            pending.append((node, mid))
    if not pending:
        return

    rows = (
        await db.execute(
            select(Message, Room, User)
            .join(Room, Room.id == Message.room_id)
            .outerjoin(User, User.id == Message.author_id)
            # The membership join IS the access check: no row, no snapshot.
            .join(
                RoomMember,
                (RoomMember.room_id == Message.room_id) & (RoomMember.user_id == forwarder_id),
            )
            .where(Message.id.in_({mid for _, mid in pending}), Message.deleted_at.is_(None))
        )
    ).all()
    found = {msg.id: (msg, room, author) for msg, room, author in rows}

    for node, mid in pending:
        attrs = node.setdefault("attrs", {})
        hit = found.get(mid)
        if hit is None:
            # Clear the id as well, so a rejected forward cannot be retried by
            # editing the message afterwards.
            attrs["messageId"] = None
            attrs["excerpt"] = ""
            continue
        message, room, author = hit
        attrs["messageId"] = str(message.id)
        attrs["roomId"] = str(room.id)
        attrs["roomName"] = room.name
        # The author's NAME, not their id: resolving the person at read time
        # would be a live reference wearing a snapshot's clothes, and would
        # rename them inside old quotations every time they changed it.
        attrs["authorName"] = author.display_name if author else None
        attrs["createdAt"] = message.created_at.isoformat() if message.created_at else None
        attrs["excerpt"] = excerpt_of(message)
