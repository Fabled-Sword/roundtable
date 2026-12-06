"""Burst segmentation + "what you missed" ranking. Pure functions only, no database."""
from datetime import datetime, timedelta, timezone

from roundtable.conversations.session import segment_sessions
from roundtable.engagement.missed import (
    MISSED_FLOOR,
    affinity,
    missed_fraction,
    rank_score,
    why,
)

BASE = datetime(2026, 7, 31, 12, 0, tzinfo=timezone.utc)


def at(minutes: float) -> datetime:
    return BASE + timedelta(minutes=minutes)


def msg(minutes: float, mid: str, reply_to: str | None = None):
    return (at(minutes), mid, reply_to)


# --- segmentation ----------------------------------------------------------


def test_segment_splits_on_gaps_and_leaves_the_last_one_live():
    threshold = 10 * 60  # 10 minutes
    rows = [
        msg(0, "a"), msg(2, "b"),          # session 1
        msg(40, "c"), msg(43, "d"),        # session 2
        msg(90, "e"),                      # session 3, still running
    ]
    assert segment_sessions(rows, threshold) == [
        (at(0), at(2)),
        (at(40), at(43)),
        (at(90), None),
    ]


def test_segment_of_one_unbroken_conversation_is_a_single_live_session():
    rows = [msg(0, "a"), msg(3, "b"), msg(5, "c")]
    assert segment_sessions(rows, 10 * 60) == [(at(0), None)]


def test_segment_handles_empty_history():
    assert segment_sessions([], 600) == []


def test_segment_does_not_lose_messages_sharing_a_boundary_timestamp():
    # Two messages land at the same instant that closes a session; both belong
    # to the session that ended, and neither may seed a phantom next one.
    rows = [msg(0, "a"), msg(2, "b"), msg(2, "c"), msg(60, "d")]
    assert segment_sessions(rows, 10 * 60) == [(at(0), at(2)), (at(60), None)]


def test_segment_bridges_a_gap_a_reply_chain_spans():
    # 'c' answers 'a' two hours later — one conversation, not two.
    rows = [msg(0, "a"), msg(1, "b"), msg(120, "c", reply_to="a")]
    assert segment_sessions(rows, 10 * 60) == [(at(0), None)]


# --- missed-ness -----------------------------------------------------------


def test_never_opened_the_room_means_all_of_it_was_missed():
    assert missed_fraction(at(0), at(60), None, at(120)) == 1.0


def test_read_after_it_ended_means_none_of_it_was_missed():
    assert missed_fraction(at(0), at(60), at(90), at(120)) == 0.0


def test_read_before_it_started_means_all_of_it_was_missed():
    assert missed_fraction(at(30), at(90), at(10), at(120)) == 1.0


def test_reading_partway_through_measures_the_remainder():
    # Read at the halfway mark of a 60-minute burst.
    assert missed_fraction(at(0), at(60), at(30), at(120)) == 0.5


def test_a_live_burst_is_measured_against_now():
    # Still running; read 30 minutes into what is so far a 60-minute stretch.
    assert missed_fraction(at(0), None, at(30), at(60)) == 0.5


# --- affinity --------------------------------------------------------------


def test_affinity_is_relative_to_the_viewers_own_busiest_room():
    counts = {"quiet": 2, "busy": 10}
    assert affinity(counts, "busy") == 1.0
    assert affinity(counts, "quiet") == 0.2
    # A room they've never spoken in scores zero rather than erroring.
    assert affinity(counts, "unseen") == 0.0


def test_affinity_of_a_lurker_is_zero_not_undefined():
    assert affinity({}, "anything") == 0.0
    assert affinity({"a": 0}, "a") == 0.0


# --- ranking ---------------------------------------------------------------


def test_being_present_discounts_a_burst_but_never_erases_it():
    present = rank_score(10.0, 20.0, 0.0, 0.0, 0.0)
    absent = rank_score(10.0, 20.0, 1.0, 0.0, 0.0)
    assert present > 0
    assert absent > present
    assert present == absent * MISSED_FLOOR


def test_a_missed_conversation_outranks_a_livelier_one_you_sat_through():
    # The whole premise: liveliness alone would order these the other way.
    sat_through = rank_score(20.0, 40.0, 0.0, 0.0, 0.0)
    missed_it = rank_score(8.0, 16.0, 1.0, 0.0, 0.0)
    assert missed_it > sat_through


def test_affinity_tilts_the_order_without_deciding_it():
    # Same burst, one in a room you live in and one in a room you never visit.
    favourite = rank_score(10.0, 20.0, 1.0, 1.0, 1.0)
    stranger = rank_score(10.0, 20.0, 1.0, 0.0, 0.0)
    assert favourite > stranger
    # ...but a much bigger conversation in the room you ignore still wins,
    # so the view can't collapse into an echo chamber.
    big_stranger = rank_score(40.0, 80.0, 1.0, 0.0, 0.0)
    assert big_stranger > favourite


def test_liveliness_carries_a_burst_nobody_reacted_to():
    # Most chat gets no reactions at all; hot alone would score it at zero.
    assert rank_score(0.0, 30.0, 1.0, 0.0, 0.0) > 0


# --- explanation -----------------------------------------------------------


def test_why_says_plainly_whether_you_were_there():
    assert why(1.0, 5, 30) == "5 people, 30 messages — you weren't there"
    assert why(0.5, 5, 30).endswith("you missed the end of it")
    # Present for all of it: state the shape, claim nothing about absence.
    assert why(0.0, 1, 1) == "1 person, 1 message"
