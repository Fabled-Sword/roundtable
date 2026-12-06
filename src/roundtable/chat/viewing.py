"""Which room each member currently has open — the "you are looking at this" registry.

**Why this has to exist.** A notification is an interruption, and an
interruption is only worth making about something the person has not already
seen. The server had no way to know that: it knew who was CONNECTED (a socket)
and who had READ a room up to a point (`RoomMember.last_read_at`), and neither
answers "are they looking at this right now". A member watching a reaction land
on their own message would have been told about it anyway, by a bell that lit
for something they had just watched happen.

So the client says. `{"type": "viewing", "room_id": "<id>"}` when a room opens or
comes back to the front, `{"type": "viewing", "room_id": null}` when it leaves —
switching rooms, backgrounding, closing the tab. The socket dropping clears it
too, which is the important half: the failure this must never have is a stale
"they're looking" swallowing a notification nobody saw.

That is also why the state is deliberately WEAK. Every wrong answer here is
supposed to fall the same way:

* stale-open (they walked away without telling us) — bounded by the socket, and
  the notification is still written, still in the list, still there when they
  come back. Only the interruption is lost.
* stale-closed (we never heard) — they get a notification for something they
  saw. Mildly redundant, never silent.

**In memory, single worker**, the same assumption `voice/signaling.py` documents
and for the same reason: this is ephemeral presence, worthless a second after
the socket dies. Across several workers it would split-brain into "we think
nobody is looking", which degrades to notifying everyone — the safe direction.
"""

# user_id (str) -> the room_id (str) that user currently has open.
# One entry per user, not per socket: two tabs on two rooms is a person looking
# at one of them, and the last one they touched is the better guess than the
# first. Absent means "not looking at anything we know of".
_viewing: dict[str, str] = {}


def set_viewing(user_id: str, room_id: str | None) -> None:
    """Record which room `user_id` has open, or clear it when `room_id` is None."""
    if room_id is None:
        _viewing.pop(user_id, None)
    else:
        _viewing[user_id] = room_id


def clear(user_id: str) -> None:
    """Forget this user entirely — their socket went away."""
    _viewing.pop(user_id, None)


def is_viewing(user_id: str, room_id: str) -> bool:
    """Whether `user_id` has `room_id` open right now."""
    return _viewing.get(str(user_id)) == str(room_id)

