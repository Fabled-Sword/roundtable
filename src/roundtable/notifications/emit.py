"""The one place a notification is created.

A notification is a row AND a delivery: the Android client has no push
transport of its own, so it learns about a notification by being told over the
realtime socket, and a site that forgets to say so is a notification that
silently never arrives on a phone.

So the row and the announcement are written together, and `tests/test_notify.py`
fails the build if a `Notification(` is constructed anywhere but here. The test
is the part that makes this reliable — a helper nobody is obliged to use is a
convention, and conventions are what the next module quietly breaks.

**The announcement is a nudge and nothing else.** It says "something concerns
you"; it does not say what. The client answers that by reading
`GET /api/notifications`, which is the copy that survives a reboot and already
carries the actor and the resolved link.

That is deliberate, and it is what makes the client simple. A frame carrying its
own text would have to be de-duplicated against the catch-up read that happens
on every reconnect — the phone would have no id to compare, so a drop just after
a live frame would announce the same thing twice. A contentless nudge has one
code path for "a frame arrived" and "we just reconnected", because they mean the
same thing: go and look.

It also means nothing is lost when the phone was unreachable. This is
fire-and-forget — `pg_notify` reaches whoever is connected and nobody else — so
a missed frame is simply a frame nobody needed, since the row is still there and
still unread.
"""
from sqlalchemy import select

from roundtable.chat.realtime import publish
from roundtable.models.block import Block
from roundtable.models.notification import Notification

# The realtime event type. Mirrored by the Android client's RealtimeEvent.
EVENT = "notification"

# Kinds where the actor is a person acting AT the recipient — the ones a block
# is about. Listed rather than excluded, so a kind added later notifies by
# default: an unwanted notification is a smaller failure than a moderator who
# never hears about a report because they happened to block the reporter.
# `report`, `appeal` and the handle/group approvals are institutional — the
# actor there is somebody the recipient is answering ABOUT, not to.
#
# `reply` is in the set and has never been emitted by anything — see
# NOTIFICATION_KINDS, where the decision is recorded. It is listed for the same
# reason a kind added later notifies by default: if replying ever does notify,
# the block must already hold, rather than the emitter having to remember this
# file too.
PERSONAL_KINDS = frozenset(
    {"mention", "comment_on_post", "reply", "photo_tag", "group_invite", "promoted", "reaction", "gold_star"}
)


async def _unblocked(db, ids, actor_id, kind):
    """[ids] minus anyone who has blocked [actor_id].

    Here rather than at each call site because this is the only place every
    notification passes through, and a block that holds for mentions but not for
    replies is a block the member cannot trust. One indexed read, and only when
    there is an actor and the kind is personal.
    """
    if actor_id is None or kind not in PERSONAL_KINDS:
        return ids
    blockers = set(
        (
            await db.execute(select(Block.blocker_id).where(Block.blocked_id == actor_id))
        ).scalars().all()
    )
    return [uid for uid in ids if uid not in blockers] if blockers else ids


async def notify_many(db, user_ids, *, kind, source_type, source_id, actor_id=None, read_at=None) -> None:
    """Notify several people of the same thing, in one announcement.

    One `pg_notify` for the whole set rather than one per recipient — `publish`
    already takes a recipient list, and a report that wakes eight moderators
    should not be eight round trips through Postgres.

    Nothing is committed here. The row and the announcement ride the caller's
    transaction, so a rollback takes both: a phone can never be told about a
    notification that was never written.

    `read_at` writes the row ALREADY READ. For something the recipient watched
    happen — a reaction landing on a message they had on screen — the record is
    still worth keeping while the interruption is not, and marking it read at
    birth is what makes both true at once: the bell stays dark, the phone's
    shade skips it (it posts what is unread), and the notification is still
    there in the list. Doing it as a second UPDATE afterwards would leave a
    window in which the bell had already rung.
    """
    ids = [u for u in user_ids if u is not None]
    ids = await _unblocked(db, ids, actor_id, kind)
    if not ids:
        return
    for user_id in ids:
        db.add(Notification(
            user_id=user_id,
            actor_id=actor_id,
            kind=kind,
            source_type=source_type,
            source_id=source_id,
            read_at=read_at,
        ))
    await publish(db, [str(u) for u in ids], {"type": EVENT})


async def notify(db, user_id, *, kind, source_type, source_id, actor_id=None, read_at=None) -> None:
    """Notify one person. See [notify_many]."""
    await notify_many(
        db, [user_id], kind=kind, source_type=source_type,
        source_id=source_id, actor_id=actor_id, read_at=read_at,
    )
