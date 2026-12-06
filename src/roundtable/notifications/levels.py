"""How much a room is allowed to interrupt you.

One function for both the notification ROW and the PUSH, so a muted room
lights neither: a rule enforced in one place out of two is not a rule.

The levels:

* ``all`` — every message reaches you. New capability: before this column
  existed the app pushed for mentions and nothing else, however much a member
  wanted to hear about a quiet channel.
* ``mentions`` — only a message that names you. The default, and exactly what
  everyone got before.
* ``none`` — nothing. Also drops the room from catch-up, because a catch-up
  card is "here is what you missed", which is precisely what was declined.

**A direct message always reaches you** unless the level is ``none``. Nobody
mentions you in a DM — the whole room is addressed to you — so gating one on
mentions would have meant a DM that never notifies, which is how the app
behaved until this file existed. The exception is stated here rather than
written into the DM's stored level so that it stays true for rooms created
before it, and so there is one place to argue with.
"""

ALL = "all"
MENTIONS = "mentions"
NONE = "none"
LEVELS = (ALL, MENTIONS, NONE)
DEFAULT = MENTIONS


def should_notify(level: str, *, is_mention: bool, is_dm: bool) -> bool:
    """Whether this member hears about this message at all (row and push both).

    `level` comes from RoomMember.notify_level; an unrecognised value is read as
    the default rather than as silence, because the failure a member would never
    report is the one where their notifications quietly stopped.
    """
    if level == NONE:
        return False
    if level == ALL or is_dm:
        return True
    if level == MENTIONS:
        return is_mention
    return is_mention
