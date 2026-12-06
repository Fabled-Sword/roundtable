"""Pure session/anchor math — the only part of the promotion engine
with unit tests (pure functions; no database).

A *promotion* names a region of a room's conversation and gives it a durable
address. Two independent questions decide that region:

- **Where does it end?** A gap-based session window. Fixed "N messages either
  side of a hot one" was rejected: a real burst may be 8 messages or 80, so a
  fixed window either truncates the conversation or drags in unrelated chatter.
  Gaps adapt to the actual shape of what happened.
- **What is it about?** The *anchor* — the single message that best represents
  the session. It becomes the card's headline quote and seeds the auto-title.

Everything here takes already-loaded rows and returns plain values; the routes
layer does the I/O.

Every knob below is exposed as an optional argument defaulting to its module
constant — the same idiom as `engagement/scoring.py`. That keeps this layer
standalone and testable while letting callers pass the admin-tuned values from
`engagement/config.py`. The constants ARE the documented defaults, so
the rationale comments stay here rather than migrating into the config module.
"""
from __future__ import annotations

from datetime import datetime, timedelta

# --- Session windowing -----------------------------------------------------

# Silence shorter than this never splits a session, however sleepy the room.
# Without a floor, a room whose median gap is a few seconds would fracture on
# any normal pause for breath.
MIN_GAP_SECONDS = 5 * 60.0
# ...and silence longer than this always does, however frantic the room. Caps
# the tempo multiplier so a firehose channel can't end up with a session that
# runs for days.
MAX_GAP_SECONDS = 6 * 60 * 60.0
# A boundary is this many times the room's own typical spacing. Tempo-relative
# because 10 minutes of quiet means something completely different in a fast
# room than in a slow one — a single global constant mis-reads one of them.
GAP_TEMPO_MULTIPLE = 8.0


def median(values: list[float]) -> float:
    """Median of an unsorted list; 0.0 when empty."""
    if not values:
        return 0.0
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2 == 1:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / 2.0


def gap_threshold(
    timestamps: list[datetime],
    *,
    min_gap: float = MIN_GAP_SECONDS,
    max_gap: float = MAX_GAP_SECONDS,
    tempo_multiple: float = GAP_TEMPO_MULTIPLE,
) -> float:
    """Seconds of silence that end a session in THIS room, from its own tempo.

    `timestamps` is recent message times (any order). Falls back to the floor
    when there's too little history to have a tempo yet.
    """
    if len(timestamps) < 2:
        return min_gap
    ordered = sorted(timestamps)
    gaps = [
        (b - a).total_seconds()
        for a, b in zip(ordered, ordered[1:])
        if (b - a).total_seconds() > 0
    ]
    typical = median(gaps)
    return max(min_gap, min(max_gap, typical * tempo_multiple))


def session_end(
    messages: list[tuple[datetime, str, str | None]],
    start_at: datetime,
    threshold_seconds: float,
) -> datetime | None:
    """Walk forward from `start_at` and return the last message time before the
    first gap that exceeds the threshold — or None if the conversation runs
    right up to the end of the supplied messages (the session is still LIVE).

    `messages` is `(created_at, message_id, reply_to_id)` in any order.

    A reply chain extends the session across a gap it would otherwise close: a
    reply two hours later belongs to the conversation it answers, not to a new
    one. Returning None is what makes "grows while live, freezes on a gap" fall
    out for free — once a gap exists it never stops existing, so the end bound
    becomes permanent the moment it is first observed.
    """
    window = sorted((m for m in messages if m[0] >= start_at), key=lambda m: m[0])
    if not window:
        return None

    threshold = timedelta(seconds=threshold_seconds)
    seen_ids: set[str] = {window[0][1]}
    last_at = window[0][0]

    for created_at, message_id, reply_to_id in window[1:]:
        # A reply to something already inside the session pulls itself in, no
        # matter how long the pause before it.
        continues = created_at - last_at <= threshold or (
            reply_to_id is not None and reply_to_id in seen_ids
        )
        if not continues:
            return last_at
        seen_ids.add(message_id)
        last_at = created_at

    return None


# --- Anchor selection ------------------------------------------------------

# What makes one message the face of a session. Replies are the strongest
# per-message signal: they prove someone engaged with THIS line rather than
# talking past it. Reactions are cheaper to give, so they count for less.
WEIGHT_REPLY = 3.0
WEIGHT_REACTION = 1.0
# A distinct person replying counts for more than another reply from someone
# already in the exchange — breadth over depth, mirroring how the session score
# below values participants over raw volume.
WEIGHT_DISTINCT_REPLIER = 2.0


def anchor_score(
    reply_count: int,
    distinct_repliers: int,
    reaction_count: int,
    *,
    w_reply: float = WEIGHT_REPLY,
    w_distinct: float = WEIGHT_DISTINCT_REPLIER,
    w_reaction: float = WEIGHT_REACTION,
) -> float:
    return (
        reply_count * w_reply
        + distinct_repliers * w_distinct
        + reaction_count * w_reaction
    )


def pick_anchor(
    candidates: list[tuple[str, int, int, int, datetime]],
    *,
    w_reply: float = WEIGHT_REPLY,
    w_distinct: float = WEIGHT_DISTINCT_REPLIER,
    w_reaction: float = WEIGHT_REACTION,
) -> str | None:
    """Choose the message that best represents a session.

    `candidates` is `(message_id, reply_count, distinct_repliers,
    reaction_count, created_at)`. Ties break toward the EARLIER message: the
    line that started people talking reads better as a headline than the one
    that ended it. Returns None for an empty session.
    """
    best_id: str | None = None
    best_key: tuple[float, float] | None = None
    for message_id, replies, distinct, reactions, created_at in candidates:
        # Negated timestamp keeps "higher is better" while favouring earlier.
        key = (
            anchor_score(
                replies,
                distinct,
                reactions,
                w_reply=w_reply,
                w_distinct=w_distinct,
                w_reaction=w_reaction,
            ),
            -created_at.timestamp(),
        )
        if best_key is None or key > best_key:
            best_key = key
            best_id = message_id
    return best_id


# --- Session quality -------------------------------------------------------

# How much a session is worth surfacing at all. Participants dominate on
# purpose: 15 messages among 6 people is the community talking, while 40
# between 2 is a side conversation. Volume is weighted lightest because it is
# both the weakest signal and the easiest one to farm.
WEIGHT_PARTICIPANT = 4.0
WEIGHT_REPLY_LINK = 2.0
WEIGHT_SESSION_REACTION = 1.0
WEIGHT_MESSAGE = 0.25


def session_score(
    participants: int,
    reply_links: int,
    reactions: int,
    message_count: int,
    *,
    w_participant: float = WEIGHT_PARTICIPANT,
    w_reply_link: float = WEIGHT_REPLY_LINK,
    w_reaction: float = WEIGHT_SESSION_REACTION,
    w_message: float = WEIGHT_MESSAGE,
) -> float:
    """Liveliness of a session — how much it is worth surfacing at all.

    Feeds burst detection (which stretches earn a `chat_bursts` row), ranking
    ("what you missed"), and in-room auto-nomination.
    """
    return (
        participants * w_participant
        + reply_links * w_reply_link
        + reactions * w_reaction
        + message_count * w_message
    )


def session_start(
    messages: list[tuple[datetime, str, str | None]],
    around: datetime,
    threshold_seconds: float,
) -> datetime | None:
    """Walk BACKWARD from `around` to the first message of its session — the
    start the promote dialog pre-selects so a human isn't dragging through
    forty messages to find where the conversation began.

    Mirror image of `session_end`; returns None when no message is at or before
    `around`.
    """
    window = sorted((m for m in messages if m[0] <= around), key=lambda m: m[0], reverse=True)
    if not window:
        return None

    threshold = timedelta(seconds=threshold_seconds)
    # Walking backward the reply test inverts: we pull a message in when
    # something ALREADY in the session replies TO it, so track the targets our
    # session replies to rather than the ids it contains.
    reply_targets: set[str] = {t for t in (window[0][2],) if t is not None}
    earliest = window[0][0]

    for created_at, message_id, reply_to_id in window[1:]:
        continues = earliest - created_at <= threshold or message_id in reply_targets
        if not continues:
            break
        if reply_to_id is not None:
            reply_targets.add(reply_to_id)
        earliest = created_at

    return earliest


def segment_sessions(
    messages: list[tuple[datetime, str, str | None]], threshold_seconds: float
) -> list[tuple[datetime, datetime | None]]:
    """Split a stretch of room history into every session it contains, as
    `(started_at, ends_at)` pairs — `ends_at` None for a session still running
    at the end of the supplied messages.

    Promotion answers "which session is THIS message in?"; burst detection asks
    the whole-history question instead, so it walks `session_end` forward from
    each boundary. Same windowing either way, which is the point: a burst the
    engine nominates and the promotion a person makes from it describe the same
    region, not two regions that happen to overlap.
    """
    ordered = sorted(messages, key=lambda m: m[0])
    sessions: list[tuple[datetime, datetime | None]] = []
    idx = 0
    while idx < len(ordered):
        start = ordered[idx][0]
        end = session_end(ordered[idx:], start, threshold_seconds)
        sessions.append((start, end))
        if end is None:
            break  # still live — nothing after it to segment
        # Skip everything at or before the boundary; messages sharing the
        # closing timestamp belong to the session that just ended.
        nxt = idx
        while nxt < len(ordered) and ordered[nxt][0] <= end:
            nxt += 1
        if nxt == idx:  # pragma: no cover - defensive; would spin forever
            break
        idx = nxt
    return sessions
