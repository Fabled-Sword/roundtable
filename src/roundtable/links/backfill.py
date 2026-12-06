"""Server-side unfurl, after the write — durably.

Sending must never wait on a link preview. Someone who types a URL and hits
Enter immediately should get their message out at the same speed as someone who
typed "hello" — so the composer's preview is best-effort, and this is what makes
the result correct anyway: once a message exists, anything the client didn't
card gets resolved here and appended. (Messages are the only unfurlable body:
a post is a title-only promotion doc.)

This is the unfurl HANDLER. Everything about being a durable job — claiming,
backing off, dead-lettering, the worker loop — lives in `jobs/queue.py` and is
shared with every other kind of deferred work. What stays here is the part that
is actually about links.

Cards the author already has are never touched (`pending_urls` skips carded
URLs), so deleting a preview you didn't want stays a real decision rather than
something the server undoes a second later. That is also what makes a retry
safe: a job that failed after writing its cards finds nothing left to do.
"""
from __future__ import annotations

import logging

from roundtable.jobs.queue import register
from roundtable.links.service import append_cards, pending_urls, resolve_and_cache
from roundtable.models.chat import Message

logger = logging.getLogger("roundtable.links.backfill")

# Every body a member can write — which is messages alone since the pivot.
# Keyed rather than hardcoded so a future body kind is one entry here plus its
# enqueue call (and a wider ck_jobs_target_type, in the same change).
MODELS = {"message": Message}

# Claimed per pass. Small — each job makes outbound fetches, and there is no
# value in one worker hoarding the queue.
BATCH = 5


async def _unfurl_one(db, target_type: str, target_id) -> None:
    """Resolve one body's outstanding links. `target_type` is what the job
    points AT ("message"); the job's own kind is "unfurl" and the queue keeps
    that. Two names, because one table holds more than one kind of work."""
    # Imported here rather than at module scope: content.compose pulls in the
    # render stack, and the route modules that enqueue jobs import us.
    from roundtable.content.compose import build_body

    row = await db.get(MODELS[target_type], target_id)
    if row is None or row.deleted_at is not None:
        return  # deleted between write and unfurl — nothing to do, job is done

    urls = pending_urls(row.body_json)
    if not urls:
        return

    resolved = [await resolve_and_cache(db, u) for u in urls]
    body_json = append_cards(row.body_json, [r for r in resolved if r is not None])
    if body_json is row.body_json:
        return  # every link failed to resolve — leave them as text

    # Re-render through the shared builder so the new cards pick up the same
    # treatment (thumbnails, embeddability, tracker stripping) as ones the
    # composer inserted.
    built = await build_body(db, body_json)
    row.body_json = body_json
    row.body_html = built.body_html
    await db.commit()
    await _announce(db, row)


async def _announce(db, row) -> None:
    """Tell open clients the message body changed, so a card appears without a
    refresh.

    It goes out as an edit (`chat.realtime.changed_message_frame`), which every
    client already handles: the body genuinely did change, and inventing a
    second event for it would mean two code paths doing the same repaint.
    """
    from roundtable.chat.realtime import changed_message_frame, publish_room
    from roundtable.chat.serialize import serialize_message
    from roundtable.models.user import User

    author = await db.get(User, row.author_id)
    await publish_room(
        db, row.room_id, changed_message_frame(row.room_id, serialize_message(row, author))
    )
    await db.commit()


register("unfurl", _unfurl_one, batch=BATCH)
