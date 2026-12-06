"""Poll parsing, loading + serialization.

A poll is asked in a channel and hangs off its message. Votes are counted;
who-voted-for-what is never exposed — only the viewer's own selections come
back, plus `you_voted`, which is what lets a pinned poll fold itself away for
someone who has already answered without storing a per-user dismissal.
"""
from datetime import datetime, timedelta, timezone

from quart import jsonify
from sqlalchemy import func, select

from roundtable.models.poll import Poll, PollOption, PollVote

POLL_MAX_OPTIONS = 10
POLL_OPTION_MAX = 100


def parse_poll_spec(raw):
    """Validate a poll block off a chat message payload.

    Returns `(spec | None, error_response)`. An option is either a plain string
    (a "which one" poll) or an object with a `starts_at` (a SCHEDULING poll,
    whose winner can become a calendar event). The two can't be mixed: a poll is
    a scheduling poll precisely when all its options carry dates, and a
    half-dated poll would have no sensible answer to "turn this into an event".

    `closes_at` is REQUIRED here, unlike on the authored posts this moved from.
    A channel poll pins itself so people see the ask, and a pin with no clock is
    a pin that squats forever. A poll expires, then shows its answer for a while
    before unpinning.
    """
    if not raw:
        return None, None
    invalid = (jsonify({"error": "invalid_poll"}), 400)

    options = []
    for item in raw.get("options") or []:
        if isinstance(item, dict):
            text = str(item.get("text") or "").strip()
            starts_raw = item.get("starts_at")
            if not starts_raw:
                return None, invalid
            try:
                starts_at = datetime.fromisoformat(str(starts_raw).replace("Z", "+00:00"))
            except (ValueError, TypeError):
                return None, invalid
            all_day = bool(item.get("all_day"))
            if all_day:
                # Pin to the UTC date so the day can't drift across timezones —
                # same rule events apply to an all-day start.
                starts_at = starts_at.replace(
                    hour=0, minute=0, second=0, microsecond=0, tzinfo=timezone.utc
                )
            options.append({"text": text, "starts_at": starts_at, "all_day": all_day})
        else:
            text = str(item).strip()
            if text:
                options.append({"text": text, "starts_at": None, "all_day": False})

    if not (2 <= len(options) <= POLL_MAX_OPTIONS):
        return None, invalid
    if any(len(o["text"]) > POLL_OPTION_MAX for o in options):
        return None, invalid
    # All-or-nothing: every option dated, or none of them.
    dated = sum(1 for o in options if o["starts_at"] is not None)
    if dated not in (0, len(options)):
        return None, invalid
    # A dated option's text is optional — the date IS the label — but a plain
    # option with no text is just an empty choice.
    if dated == 0 and any(not o["text"] for o in options):
        return None, invalid

    if not raw.get("closes_at"):
        return None, (jsonify({"error": "poll_closes_at_required"}), 400)
    try:
        closes_at = datetime.fromisoformat(str(raw["closes_at"]).replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None, invalid
    if closes_at <= datetime.now(timezone.utc):
        return None, (jsonify({"error": "poll_closes_in_the_past"}), 400)

    return {
        "multiple_choice": bool(raw.get("multiple_choice")),
        "options": options,
        "closes_at": closes_at,
    }, None


def pin_expiry_for(closes_at: datetime, results_window_hours: float) -> datetime:
    """When a poll's pin lapses: its close, plus the window the answer stays up.

    Two clocks on purpose. Closing ends the voting; the pin outlives it so the
    result is seen by people who never opened the poll, then lets go on its own
    rather than waiting to be tidied up.
    """
    return closes_at + timedelta(hours=results_window_hours)


def is_closed(poll: Poll, now: datetime | None = None) -> bool:
    now = now or datetime.now(timezone.utc)
    if poll.closed_at is not None:
        return True
    return poll.closes_at is not None and poll.closes_at <= now


def pick_winner(candidates: list[tuple]) -> str | None:
    """The option a scheduling poll landed on.

    `candidates` is `(option_id, votes, starts_at)`. Most votes wins; a tie
    breaks toward the EARLIER date, because when a group is evenly split on two
    dates the sooner one is the one people can still plan around. Returns None
    for a poll nobody voted in — deciding that on their behalf would be
    inventing a result, so the caller asks a human instead.

    Pure so the rule is testable and stated in one place; the promote endpoint
    lets the organiser override it with an explicit option anyway.
    """
    best = None
    for option_id, votes, starts_at in candidates:
        if votes <= 0:
            continue
        key = (votes, -starts_at.timestamp())
        if best is None or key > best[0]:
            best = (key, option_id)
    return best[1] if best else None


async def load_polls(db, message_ids, viewer_id) -> dict:
    """{message_id → poll dict} for any of the given messages that carry a poll."""
    if not message_ids:
        return {}
    polls = (
        await db.execute(select(Poll).where(Poll.message_id.in_(message_ids)))
    ).scalars().all()
    if not polls:
        return {}
    poll_ids = [p.id for p in polls]

    opts_by_poll: dict = {}
    for o in (
        await db.execute(
            select(PollOption)
            .where(PollOption.poll_id.in_(poll_ids))
            .order_by(PollOption.ordinal, PollOption.id)
        )
    ).scalars().all():
        opts_by_poll.setdefault(o.poll_id, []).append(o)

    counts = {
        oid: n
        for oid, n in (
            await db.execute(
                select(PollVote.option_id, func.count(PollVote.id))
                .where(PollVote.poll_id.in_(poll_ids))
                .group_by(PollVote.option_id)
            )
        ).all()
    }
    voters = {
        pid: n
        for pid, n in (
            await db.execute(
                select(PollVote.poll_id, func.count(func.distinct(PollVote.user_id)))
                .where(PollVote.poll_id.in_(poll_ids))
                .group_by(PollVote.poll_id)
            )
        ).all()
    }
    mine = set(
        (
            await db.execute(
                select(PollVote.option_id).where(
                    PollVote.poll_id.in_(poll_ids), PollVote.user_id == viewer_id
                )
            )
        ).scalars().all()
    ) if viewer_id else set()

    now = datetime.now(timezone.utc)
    out: dict = {}
    for p in polls:
        options = opts_by_poll.get(p.id, [])
        out[p.message_id] = {
            "id": str(p.id),
            "multiple_choice": p.multiple_choice,
            "closes_at": p.closes_at.isoformat() if p.closes_at else None,
            "closed_at": p.closed_at.isoformat() if p.closed_at else None,
            "is_closed": is_closed(p, now),
            "total_voters": voters.get(p.id, 0),
            # Whether THIS viewer has answered. Derived, never stored: it is
            # what collapses a pinned poll for them, and a stored dismissal flag
            # would keep it folded after they retracted their vote.
            "you_voted": any(o.id in mine for o in options),
            # A scheduling poll is one whose options are candidate dates — read
            # off the data rather than a stored flag, so it can't be wrong.
            "is_scheduling": any(o.starts_at is not None for o in options),
            # The event this poll produced, if someone has promoted it.
            "event_id": str(p.event_id) if p.event_id else None,
            "options": [
                {
                    "id": str(o.id),
                    "text": o.text,
                    "votes": counts.get(o.id, 0),
                    "voted": o.id in mine,
                    "starts_at": o.starts_at.isoformat() if o.starts_at else None,
                    "all_day": o.all_day,
                }
                for o in options
            ],
        }
    return out


async def serialize_one_poll(db, poll: Poll, viewer_id) -> dict | None:
    return (await load_polls(db, [poll.message_id], viewer_id)).get(poll.message_id)
