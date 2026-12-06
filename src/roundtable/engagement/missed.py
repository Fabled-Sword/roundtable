"""Pure ranking math for "what you missed" — the FYP layer. Pure
functions, so they have unit tests.

The problem this solves: people complain that a Discord moves too fast and they
have neither the time nor the desire to catch up; they want to see *at a
glance* the parts they'd actually care about. Every term below is one half of
that sentence.

- **Resonance + liveliness** answer "was this worth anything?" — the shared
  pulse-weighted currency from `scoring.py`, plus the participation-weighted
  session score from `conversations/session.py`.
- **Missed-ness** answers "…to *you*?" This is the signal Discord doesn't have.
  Its unread badge tells you HOW MUCH you missed; `room_members.last_read_at`
  lets us say WHICH PART of it was worth reading. It multiplies rather than
  adds, because a lively conversation you already sat through is not news.
- **Affinity** answers "…given what you actually engage with?" Rooms you talk
  in, and purpose-labels you react to, tilt the ranking without gating it.

Nothing here is a ranking of people, and no value is ever shown as a number —
same posture as `content_scores` (see its model docstring).
"""
from __future__ import annotations

from datetime import datetime

# A burst you were present for still ranks, at a quarter weight. Being in the
# room is not the same as having read it — people skim, and a floor of zero
# would make an active member's catch-up view permanently empty, which is the
# opposite of the point.
MISSED_FLOOR = 0.25

# Resonance vs liveliness. Resonance (reactions/replies, pulse-weighted) is the
# stronger signal but needs people to have *reacted*; liveliness catches the
# busy exchange nobody bothered to react to, which is most chat.
RANK_WEIGHT_HOT = 1.0
RANK_WEIGHT_LIVELINESS = 0.5

# Affinity is a tilt, not a filter: at full strength these lift a burst by ~60%
# and ~40%, so a genuinely big conversation in a room you rarely visit still
# beats a quiet one in your favourite. A recommender that only ever shows you
# more of the same is how a 25-person community fragments.
RANK_WEIGHT_ROOM_AFFINITY = 0.6
RANK_WEIGHT_TAG_AFFINITY = 0.4


def missed_fraction(
    started_at: datetime,
    ends_at: datetime | None,
    last_read_at: datetime | None,
    now: datetime,
) -> float:
    """How much of a burst happened after the viewer last read the room (0..1).

    A live burst (`ends_at` None) is measured against `now`. Never having opened
    the room counts as missing all of it — that is true, and it is also what
    makes a newcomer's catch-up view useful on day one.
    """
    end = ends_at or now
    if last_read_at is None or last_read_at <= started_at:
        return 1.0
    if last_read_at >= end:
        return 0.0
    span = (end - started_at).total_seconds()
    if span <= 0:  # pragma: no cover - single-instant burst, already handled above
        return 0.0
    return max(0.0, min(1.0, (end - last_read_at).total_seconds() / span))


def affinity(counts: dict, key) -> float:
    """One key's share of a viewer's attention, 0..1 against their busiest.

    Relative rather than absolute on purpose: "the rooms YOU talk in most" holds
    its meaning for a lurker and a firehose alike, where a raw count would rank
    every lurker's whole catch-up view at zero.
    """
    if not counts:
        return 0.0
    peak = max(counts.values())
    if peak <= 0:
        return 0.0
    return max(0.0, min(1.0, counts.get(key, 0) / peak))


def rank_score(
    hot: float,
    liveliness: float,
    missed: float,
    room_affinity: float,
    tag_affinity: float,
    *,
    w_hot: float = RANK_WEIGHT_HOT,
    w_liveliness: float = RANK_WEIGHT_LIVELINESS,
    w_room: float = RANK_WEIGHT_ROOM_AFFINITY,
    w_tag: float = RANK_WEIGHT_TAG_AFFINITY,
    floor: float = MISSED_FLOOR,
) -> float:
    """Blend the four signals into one viewer-specific ordering.

    Worth being multiplicative rather than a weighted sum: missed-ness and
    affinity are *modifiers* on how much a burst mattered, not independent
    reasons to surface it. Added instead, a burst nobody joined in a room you
    love would outrank a real conversation you slept through.
    """
    base = hot * w_hot + liveliness * w_liveliness
    presence = floor + max(0.0, min(1.0, missed)) * (1.0 - floor)
    tilt = 1.0 + room_affinity * w_room + tag_affinity * w_tag
    return base * presence * tilt


def why(missed: float, participants: int, message_count: int) -> str:
    """One honest line explaining why a burst is on screen.

    Shown on every card. A ranked feed that can't say why it chose something is
    the thing people distrust about algorithmic timelines, and the explanation
    is cheap here because the inputs are legible rather than learned.
    """
    people = f"{participants} {'person' if participants == 1 else 'people'}"
    msgs = f"{message_count} {'message' if message_count == 1 else 'messages'}"
    if missed >= 0.999:
        return f"{people}, {msgs} — you weren't there"
    if missed > 0.05:
        return f"{people}, {msgs} — you missed the end of it"
    return f"{people}, {msgs}"
