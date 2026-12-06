"""The conversations a member's phone should be showing in its notification shade.

The phone has no push service; it holds a connection to this server and is
nudged over it. For messages, the nudge is a contentless `conversations` frame
sent to everyone a message is allowed to interrupt, and to a member whose read
marker just moved (so their other devices clear). On that frame, and on every
reconnect, the phone reads this list and makes its shade match it: one
notification per conversation, updated as messages arrive, removed once the
conversation is read anywhere.

A conversation is in the list when it has unread messages from others that the
member's notify level lets through (levels.should_notify): every unread message
in a direct message or a room set to `all`, only the ones naming them in a room
set to `mentions`, nothing in a room set to `none`.

Left out, each for a reason:
* a room the member has open right now (chat/viewing.py). Their phone would
  otherwise buzz about a message they are watching arrive, and then clear it a
  moment later when the room marks itself read.
* messages from someone they have blocked, as everywhere else a message could
  reach them unasked.
* anything older than RECENT. The read marker of a quiet member can be months
  old, and a first install should not fill the shade with last spring.
"""
from datetime import datetime, timedelta, timezone

from sqlalchemy import exists, or_, select

from roundtable.blocks.service import blocked_ids
from roundtable.chat import viewing
from roundtable.chat.realtime import publish
from roundtable.chat.serialize import serialize_message, serialize_room
from roundtable.models.chat import Message, Room, RoomMember, in_channel
from roundtable.models.mention import Mention
from roundtable.notifications.levels import ALL, NONE
from roundtable.users.loaders import load_users_by_ids

# The realtime event type. Mirrored by the Android client's ConversationsFrame.
EVENT = "conversations"

# How far back an unread message still belongs in the shade.
RECENT = timedelta(days=1)

# The newest messages shown per conversation. A notification shows a few lines;
# the conversation itself is one tap away.
SHOWN = 6

# Conversations listed at most, busiest-recent first. A shade with more than
# this is past reading one by one.
LISTED = 20


async def nudge(db, user_ids) -> None:
    """Tell these members' phones their conversation list may have changed.
    Queued with the caller's transaction, like every realtime frame."""
    recipients = [str(uid) for uid in user_ids]
    if recipients:
        await publish(db, recipients, {"type": EVENT})


async def conversation_alerts(db, user_id) -> list[dict]:
    """The member's unread conversations worth a notification, newest first,
    each as {"room": <room>, "unread": <count>, "messages": [<oldest first>]}."""
    since = datetime.now(timezone.utc) - RECENT
    hidden = await blocked_ids(db, user_id)
    names_me = exists().where(
        Mention.source_type == "message",
        Mention.source_id == Message.id,
        Mention.mentioned_user_id == user_id,
    )
    stmt = (
        select(Message)
        .join(RoomMember, (RoomMember.room_id == Message.room_id) & (RoomMember.user_id == user_id))
        .join(Room, Room.id == Message.room_id)
        .where(
            Message.deleted_at.is_(None),
            Message.author_id != user_id,
            Message.created_at > since,
            in_channel(),
            or_(RoomMember.last_read_at.is_(None), Message.created_at > RoomMember.last_read_at),
            RoomMember.notify_level != NONE,
            or_(Room.kind == "dm", RoomMember.notify_level == ALL, names_me),
        )
        .order_by(Message.created_at.desc())
    )
    if hidden:
        stmt = stmt.where(Message.author_id.notin_(hidden))
    messages = (await db.execute(stmt)).scalars().all()

    by_room: dict = {}
    for m in messages:
        if viewing.is_viewing(str(user_id), str(m.room_id)):
            continue
        if m.room_id not in by_room and len(by_room) >= LISTED:
            continue
        by_room.setdefault(m.room_id, []).append(m)
    if not by_room:
        return []

    rooms = {
        r.id: r
        for r in (await db.execute(select(Room).where(Room.id.in_(list(by_room))))).scalars().all()
    }
    member_rows = (
        await db.execute(select(RoomMember.room_id, RoomMember.user_id).where(RoomMember.room_id.in_(list(by_room))))
    ).all()
    users = await load_users_by_ids(db, {uid for _, uid in member_rows} | {m.author_id for m in messages})
    members: dict = {}
    for rid, uid in member_rows:
        if uid in users:
            members.setdefault(rid, []).append(users[uid])

    alerts = []
    for rid, newest_first in by_room.items():
        room = rooms.get(rid)
        if room is None:
            continue
        shown = list(reversed(newest_first[:SHOWN]))
        alerts.append({
            "room": serialize_room(room, members.get(rid, [])),
            "unread": len(newest_first),
            "messages": [serialize_message(m, users.get(m.author_id)) for m in shown],
        })
    return alerts
