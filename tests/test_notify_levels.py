"""Who a message is allowed to interrupt.

A pure rule, tested purely — the query that feeds it is exercised in the
integration lane. Every case here was previously decided in two places that
disagreed (the bell row ignored mute; only the push honoured it), which is the
argument for the rule having one home.
"""
from roundtable.notifications.levels import ALL, MENTIONS, NONE, should_notify


def test_mentions_is_the_default_bargain():
    """Named: yes. Not named: no. What every member got before levels existed."""
    assert should_notify(MENTIONS, is_mention=True, is_dm=False) is True
    assert should_notify(MENTIONS, is_mention=False, is_dm=False) is False


def test_all_means_all():
    assert should_notify(ALL, is_mention=False, is_dm=False) is True
    assert should_notify(ALL, is_mention=True, is_dm=False) is True


def test_none_means_none_even_when_named():
    """The setting a member chose deliberately outranks somebody else's @."""
    assert should_notify(NONE, is_mention=True, is_dm=False) is False
    assert should_notify(NONE, is_mention=False, is_dm=False) is False


def test_a_dm_reaches_you_without_being_a_mention():
    """Nobody @s you in a DM — the room IS the address. Gating a DM on mentions
    is how the app ended up never notifying anyone about one."""
    assert should_notify(MENTIONS, is_mention=False, is_dm=True) is True


def test_a_silenced_dm_stays_silent():
    """`none` is still the member's call, even for a DM."""
    assert should_notify(NONE, is_mention=False, is_dm=True) is False


def test_an_unreadable_level_falls_back_to_being_notified_when_named():
    """A value nothing wrote — a bad migration, a hand-edited row — reads as the
    default rather than as silence. Notifications that quietly stopped are the
    failure nobody reports."""
    assert should_notify("", is_mention=True, is_dm=False) is True
    assert should_notify("gibberish", is_mention=False, is_dm=False) is False
