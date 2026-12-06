"""Session/anchor math for promotions and bursts. Pure functions only — no DB.
Lives in conversations/, not promotions/, because burst detection
shares it and a burst is deliberately not a promotion."""
from datetime import datetime, timedelta, timezone

from roundtable.conversations.session import (
    MIN_GAP_SECONDS,
    anchor_score,
    gap_threshold,
    median,
    pick_anchor,
    session_end,
    session_score,
    session_start,
)

BASE = datetime(2026, 7, 31, 12, 0, tzinfo=timezone.utc)


def at(minutes: float) -> datetime:
    return BASE + timedelta(minutes=minutes)


def msg(minutes: float, mid: str, reply_to: str | None = None):
    return (at(minutes), mid, reply_to)


def test_median_handles_empty_odd_and_even():
    assert median([]) == 0.0
    assert median([5.0, 1.0, 3.0]) == 3.0
    assert median([4.0, 1.0, 3.0, 2.0]) == 2.5


def test_gap_threshold_floors_on_thin_history():
    assert gap_threshold([]) == MIN_GAP_SECONDS
    assert gap_threshold([BASE]) == MIN_GAP_SECONDS


def test_gap_threshold_scales_with_room_tempo():
    # A slow room (10-minute spacing) tolerates far more silence than the floor.
    slow = [at(i * 10) for i in range(6)]
    # A fast room (10-second spacing) still gets the floor, not seconds.
    fast = [BASE + timedelta(seconds=i * 10) for i in range(6)]
    assert gap_threshold(slow) > gap_threshold(fast)
    assert gap_threshold(fast) == MIN_GAP_SECONDS


def test_session_end_returns_none_while_conversation_is_live():
    # No gap anywhere: the session hasn't closed, so it can still grow.
    msgs = [msg(0, "a"), msg(1, "b"), msg(2, "c")]
    assert session_end(msgs, at(0), 300) is None


def test_session_end_stops_at_the_first_real_gap():
    msgs = [msg(0, "a"), msg(1, "b"), msg(90, "c")]
    # 89 minutes of silence closes a session with a 5-minute threshold.
    assert session_end(msgs, at(0), 300) == at(1)


def test_session_end_reply_chain_bridges_a_gap():
    # "c" lands long after the pause but answers "a", so it belongs here.
    msgs = [msg(0, "a"), msg(1, "b"), msg(90, "c", reply_to="a"), msg(91, "d")]
    assert session_end(msgs, at(0), 300) is None


def test_session_end_ignores_messages_before_the_start():
    msgs = [msg(-500, "old"), msg(0, "a"), msg(1, "b"), msg(90, "c")]
    assert session_end(msgs, at(0), 300) == at(1)


def test_session_start_walks_back_to_the_opening_message():
    msgs = [msg(0, "a"), msg(1, "b"), msg(2, "c")]
    assert session_start(msgs, at(2), 300) == at(0)


def test_session_start_stops_at_a_preceding_gap():
    msgs = [msg(-90, "old"), msg(0, "a"), msg(1, "b")]
    assert session_start(msgs, at(1), 300) == at(0)


def test_session_start_reply_chain_pulls_in_the_answered_message():
    # "a" is far earlier, but "b" (inside the session) replies to it.
    msgs = [msg(-90, "a"), msg(0, "b", reply_to="a"), msg(1, "c")]
    assert session_start(msgs, at(1), 300) == at(-90)


def test_session_start_returns_none_when_nothing_precedes():
    assert session_start([msg(10, "a")], at(0), 300) is None


def test_anchor_score_ranks_replies_above_reactions():
    # One reply outweighs one reaction — engaging with a line beats tapping it.
    assert anchor_score(1, 0, 0) > anchor_score(0, 0, 1)
    # Breadth beats depth: two distinct repliers over two replies from one person.
    assert anchor_score(2, 2, 0) > anchor_score(2, 1, 0)


def test_pick_anchor_selects_the_most_engaged_message():
    candidates = [
        ("quiet", 0, 0, 1, at(0)),
        ("hot", 4, 3, 2, at(1)),
        ("warm", 1, 1, 5, at(2)),
    ]
    assert pick_anchor(candidates) == "hot"


def test_pick_anchor_breaks_ties_toward_the_earlier_message():
    # The line that STARTED people talking reads better as a headline.
    candidates = [("later", 2, 1, 0, at(5)), ("earlier", 2, 1, 0, at(1))]
    assert pick_anchor(candidates) == "earlier"


def test_pick_anchor_returns_none_for_an_empty_session():
    assert pick_anchor([]) is None


def test_session_score_favours_participants_over_volume():
    # 6 people / 15 messages beats 2 people / 40 messages — the whole point.
    community = session_score(participants=6, reply_links=5, reactions=3, message_count=15)
    side_chat = session_score(participants=2, reply_links=5, reactions=3, message_count=40)
    assert community > side_chat
