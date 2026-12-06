"""Poll interaction — vote, close, and turn a scheduling poll into an event.

Polls are created with their message (`chat.send_message`); these endpoints
mutate an existing one. Participation is room membership: a poll is asked in a
channel, so the people who can answer it are the people who can read it. That
is deliberately NARROWER than a promoted poll's audience — someone who sees a
promotion in the stream can react to it, but joining the channel is what earns
a vote.
"""
import uuid
from datetime import datetime, timedelta, timezone

from quart import Blueprint, jsonify, request
from sqlalchemy import delete, func, select

from roundtable.auth.guards import require_auth
from roundtable.auth.sessions import current_user_id
# The same ceiling the events endpoint enforces — a promoted event is an
# ordinary event, so borrowing the constant keeps the two from drifting.
from roundtable.events.routes import TITLE_MAX as EVENT_TITLE_MAX
from roundtable.models import async_session
from roundtable.models.event import Event
from roundtable.models.chat import Message, Room, RoomMember
from roundtable.models.poll import Poll, PollOption, PollVote
from roundtable.engagement.config import load_engagement_config
from roundtable.polls.service import (
    is_closed,
    pick_winner,
    pin_expiry_for,
    serialize_one_poll,
)

polls_bp = Blueprint("polls", __name__, url_prefix="/api/polls")

# Most things a group votes a date for run about this long; the organiser can
# change it in the dialog, and an all-day option ignores it entirely.
DEFAULT_DURATION_MINUTES = 60
MAX_DURATION_MINUTES = 60 * 24 * 7


async def _poll_and_message(db, poll_id):
    poll = await db.get(Poll, poll_id)
    if poll is None:
        return None, None
    message = await db.get(Message, poll.message_id)
    return poll, message


async def _can_participate(db, message, user_id) -> bool:
    """You may answer a poll exactly when you may read the channel it was asked
    in — the room's own ACL, not a second one that could drift from it."""
    if message is None or message.deleted_at is not None:
        return False
    member = await db.scalar(
        select(RoomMember.id).where(
            RoomMember.room_id == message.room_id, RoomMember.user_id == user_id
        )
    )
    return member is not None


@polls_bp.route("/<uuid:poll_id>/vote", methods=["POST"])
@require_auth
async def vote(poll_id):
    user_id = current_user_id()
    payload = await request.get_json(silent=True) or {}
    raw_ids = payload.get("option_ids") or []
    try:
        option_ids = [uuid.UUID(str(o)) for o in raw_ids]
    except (ValueError, TypeError):
        return jsonify({"error": "invalid_options"}), 400

    async with async_session() as db:
        poll, message = await _poll_and_message(db, poll_id)
        if poll is None or message is None:
            return jsonify({"error": "not_found"}), 404
        if not await _can_participate(db, message, user_id):
            return jsonify({"error": "forbidden"}), 403
        if is_closed(poll):
            return jsonify({"error": "poll_closed"}), 409

        valid = set(
            (
                await db.execute(select(PollOption.id).where(PollOption.poll_id == poll_id))
            ).scalars().all()
        )
        chosen = [oid for oid in option_ids if oid in valid]
        if not poll.multiple_choice and len(chosen) > 1:
            return jsonify({"error": "single_choice"}), 400

        # Replace the voter's selections for this poll with the chosen set.
        await db.execute(
            delete(PollVote).where(PollVote.poll_id == poll_id, PollVote.user_id == user_id)
        )
        for oid in chosen:
            db.add(PollVote(poll_id=poll_id, option_id=oid, user_id=user_id))
        await db.commit()
        out = await serialize_one_poll(db, poll, user_id)
    return jsonify(out), 200


@polls_bp.route("/<uuid:poll_id>/promote", methods=["POST"])
@require_auth
async def promote(poll_id):
    """Turn a scheduling poll's winning option into a real calendar event.

    The last step of "coordination with an outcome": once the group has picked a
    date, nobody should have to go and re-enter it. The event inherits the
    poll's audience from the channel it was asked in, so a poll in a space's
    channel makes an event in that space.

    `option_id` is optional and defaults to the winner. Letting the organiser
    override it is deliberate — they know things the vote doesn't ("most said
    Saturday, but that's the weekend Sam is away"), and it's also the graceful
    answer to a poll nobody voted in.
    """
    user_id = current_user_id()
    payload = await request.get_json(silent=True) or {}

    title = (payload.get("title") or "").strip()
    if not title or len(title) > EVENT_TITLE_MAX:
        return jsonify({"error": "invalid_title"}), 400
    try:
        duration = int(payload.get("duration_minutes") or DEFAULT_DURATION_MINUTES)
    except (ValueError, TypeError):
        return jsonify({"error": "invalid_duration"}), 400
    duration = max(0, min(duration, MAX_DURATION_MINUTES))

    async with async_session() as db:
        poll, message = await _poll_and_message(db, poll_id)
        if poll is None or message is None or message.deleted_at is not None:
            return jsonify({"error": "not_found"}), 404
        # Same gate as closing: the poll belongs to whoever asked it.
        if str(message.author_id) != str(user_id):
            return jsonify({"error": "forbidden"}), 403
        if poll.event_id is not None:
            # Idempotent rather than duplicating: two taps shouldn't make two
            # events, and the card already links to the first one.
            return jsonify({"error": "already_promoted"}), 409
        if not is_closed(poll):
            # Promoting a live poll would freeze a result people are still
            # changing. Close it first — that's an explicit act.
            return jsonify({"error": "poll_open"}), 409

        options = (
            await db.execute(
                select(PollOption)
                .where(PollOption.poll_id == poll_id)
                .order_by(PollOption.ordinal, PollOption.id)
            )
        ).scalars().all()
        dated = [o for o in options if o.starts_at is not None]
        if not dated:
            return jsonify({"error": "not_a_scheduling_poll"}), 409

        chosen = None
        if payload.get("option_id"):
            try:
                wanted = uuid.UUID(str(payload["option_id"]))
            except (ValueError, TypeError):
                return jsonify({"error": "invalid_option"}), 400
            chosen = next((o for o in dated if o.id == wanted), None)
            if chosen is None:
                return jsonify({"error": "invalid_option"}), 400
        else:
            counts = {
                oid: n
                for oid, n in (
                    await db.execute(
                        select(PollVote.option_id, func.count(PollVote.id))
                        .where(PollVote.poll_id == poll_id)
                        .group_by(PollVote.option_id)
                    )
                ).all()
            }
            winner = pick_winner(
                [(str(o.id), counts.get(o.id, 0), o.starts_at) for o in dated]
            )
            if winner is None:
                # Nobody voted. Picking for them would invent a result.
                return jsonify({"error": "no_winner"}), 409
            chosen = next(o for o in dated if str(o.id) == winner)

        # An all-day option denotes a calendar date, so it gets no end time; a
        # timed one runs for the requested duration.
        ends_at = (
            None
            if chosen.all_day or duration <= 0
            else chosen.starts_at + timedelta(minutes=duration)
        )
        event = Event(
            title=title,
            description=(payload.get("description") or "").strip() or None,
            location=(payload.get("location") or "").strip() or None,
            starts_at=chosen.starts_at,
            ends_at=ends_at,
            all_day=chosen.all_day,
            # The event lands in the same audience the poll was asked of —
            # the channel's space, or the community when it has none.
            group_id=(await db.get(Room, message.room_id)).group_id,
            created_by=user_id,
        )
        db.add(event)
        await db.flush()
        poll.event_id = event.id
        await db.commit()
        await db.refresh(event)

        out = await serialize_one_poll(db, poll, user_id)
        event_out = event.to_dict()
    return jsonify({"poll": out, "event": event_out}), 201


@polls_bp.route("/<uuid:poll_id>/close", methods=["POST"])
@require_auth
async def close_poll(poll_id):
    user_id = current_user_id()
    async with async_session() as db:
        poll, message = await _poll_and_message(db, poll_id)
        if poll is None or message is None:
            return jsonify({"error": "not_found"}), 404
        if str(message.author_id) != str(user_id):
            return jsonify({"error": "forbidden"}), 403
        if poll.closed_at is None:
            now = datetime.now(timezone.utc)
            poll.closed_at = now
            # The pin's clock was set from the scheduled close. Closing early
            # has to move it too, or a poll shut down on day one stays stuck to
            # the channel for its full original term.
            cfg = await load_engagement_config(db)
            message.pin_expires_at = pin_expiry_for(now, cfg.poll_results_window_hours)
            await db.commit()
        out = await serialize_one_poll(db, poll, user_id)
    return jsonify(out), 200
