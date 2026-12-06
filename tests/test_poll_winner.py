"""Which option a scheduling poll landed on. Pure functions only, no database."""
from datetime import datetime, timedelta, timezone

from roundtable.polls.service import pick_winner

BASE = datetime(2026, 8, 8, 18, 0, tzinfo=timezone.utc)


def at(days: float):
    return BASE + timedelta(days=days)


def test_most_votes_wins():
    assert pick_winner([("sat", 2, at(0)), ("sun", 5, at(1)), ("mon", 1, at(2))]) == "sun"


def test_a_tie_breaks_toward_the_earlier_date():
    # An evenly-split group can still plan around the sooner date.
    assert pick_winner([("sun", 3, at(1)), ("sat", 3, at(0))]) == "sat"


def test_ordering_of_the_candidate_list_does_not_matter():
    forward = pick_winner([("sat", 3, at(0)), ("sun", 3, at(1))])
    backward = pick_winner([("sun", 3, at(1)), ("sat", 3, at(0))])
    assert forward == backward == "sat"


def test_nobody_voted_means_no_winner():
    # Returning a date here would be inventing a result; the endpoint asks a
    # human to pick instead.
    assert pick_winner([("sat", 0, at(0)), ("sun", 0, at(1))]) is None


def test_options_with_no_votes_are_never_chosen():
    assert pick_winner([("sat", 0, at(0)), ("sun", 1, at(5))]) == "sun"


def test_empty_poll_has_no_winner():
    assert pick_winner([]) is None


def test_a_single_voted_option_wins():
    assert pick_winner([("only", 1, at(3))]) == "only"
