"""How a log search narrows, as pure logic.

The one rule here that is a decision rather than a mechanism: **a level filter
is a floor, not an equality.** An operator asking for warnings and being shown
warnings but not errors has been hidden from the worse version of the thing they
were looking for, which is the opposite of what a filter is for.
"""
from roundtable.logs.query import levels_at_or_above


def test_a_level_admits_everything_worse_than_it():
    assert levels_at_or_above("warning") == ["warning", "error", "critical"]


def test_the_worst_level_admits_only_itself():
    assert levels_at_or_above("critical") == ["critical"]


def test_the_lowest_level_admits_everything():
    """`debug` is not a filter so much as a way of saying "show me all of it",
    and it should behave like one rather than like an empty result."""
    assert levels_at_or_above("debug") == ["debug", "info", "warning", "error", "critical"]


def test_no_level_means_no_filter_rather_than_no_rows():
    """None and "" are what an unset dropdown sends. Reading either as "match
    nothing" would show an operator an empty log and no reason for it."""
    assert levels_at_or_above(None) is None
    assert levels_at_or_above("") is None


def test_a_level_that_is_not_one_is_ignored_rather_than_obeyed():
    """A hand-edited query string should not be able to produce a silently empty
    page — the column is CHECK-gated, so `level=banana` can only ever match
    nothing, and returning everything is the more honest answer."""
    assert levels_at_or_above("banana") is None
    assert levels_at_or_above("WARNING") is None  # names are stored lower-cased
