"""Presence and visits come from a person looking, not from a socket being open.

The Android app holds the chat socket open all day for notifications, and a
hidden browser tab keeps pinging. Neither is the member being here, so neither
may make them "online" or count the day towards their streak. Only a heartbeat
the client marks `active` does.
"""
import json

import pytest

from roundtable.chat.ws import _handle_client
from roundtable.models import async_session
from roundtable.models.member_stats import MemberStats
from roundtable.models.user import User

pytestmark = pytest.mark.integration


async def _ping(user, **fields) -> None:
    await _handle_client(user.id, json.dumps({"type": "ping", **fields}), set())


async def _state(user) -> tuple:
    async with async_session() as db:
        seen = (await db.get(User, user.id)).last_seen_at
        stats = await db.get(MemberStats, user.id)
    return seen, stats


async def test_a_background_heartbeat_is_not_a_visit(new_user):
    member = await new_user()

    await _ping(member)
    await _ping(member, active=False)

    seen, stats = await _state(member)
    assert seen is None, "a bare or inactive ping made the member look online"
    assert stats is None or stats.current_streak == 0, "a background ping counted as a visit"


async def test_a_heartbeat_from_someone_looking_is_presence_and_one_visit(new_user):
    member = await new_user()

    await _ping(member, active=True)
    await _ping(member, active=True)

    seen, stats = await _state(member)
    assert seen is not None
    # Twice in one day is still one day here.
    assert stats.current_streak == 1
    assert stats.active_days == 1
