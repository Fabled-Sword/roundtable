"""The soundboard's rules, as far as they can be checked without a database.

The interesting ones are all about reach: who may fire what, and into where. A
clip is audio anyone in a room will hear the instant somebody taps it, so the
failure worth preventing is a button that reaches further than its owner thinks.
"""
import re
from pathlib import Path

from roundtable.models.soundboard import PERSONAL, SHARED, SoundboardClip
from roundtable.soundboard import routes

SOURCE = Path(routes.__file__).read_text()


def test_a_board_is_one_of_two_things():
    check = next(
        c for c in SoundboardClip.__table__.constraints
        if getattr(c, "name", None) == "ck_soundboard_board"
    )
    sqltext = str(check.sqltext)
    assert f"'{PERSONAL}'" in sqltext
    assert f"'{SHARED}'" in sqltext


def test_the_clip_row_carries_no_audio_of_its_own():
    # The asset owns the file, its 30-second cap and its validation. A clip that
    # duplicated any of that would be a second place for them to drift.
    columns = set(SoundboardClip.__table__.columns.keys())
    assert "media_asset_id" in columns
    for owned_by_the_asset in ("mime", "byte_size", "duration_ms", "renditions"):
        assert owned_by_the_asset not in columns


def test_firing_is_rate_limited():
    # A laugh button is an annoyance button. The limit is per member per room, so
    # one person cannot spoil a channel by firing into several at once.
    assert "check_and_record" in SOURCE
    assert 'f"soundboard:{user_id}:{room_id}"' in SOURCE
    assert routes.PLAY_LIMIT <= 20
    assert routes.PLAY_WINDOW_SECONDS >= 10


def test_a_personal_clip_cannot_be_fired_by_anyone_else():
    # Personal means personal: the check is ownership, and the answer is 404 —
    # a stranger's clip should not be distinguishable from one that isn't there.
    assert 'clip.board == PERSONAL and str(clip.owner_id) != str(user_id)' in SOURCE


def test_firing_requires_being_in_the_call_not_just_the_channel():
    # The distinction that matters: publishing to every room member would play a
    # clip for someone reading the channel quietly on their phone. A soundboard
    # belongs to the huddle.
    assert "voice_signaling.participants" in SOURCE
    assert "RoomMember" not in SOURCE
    refusal = SOURCE.split("if str(user_id) not in listeners:")[1][:400]
    # Same 404 as a missing room, so it cannot be used to discover which private
    # channels have a call in them.
    assert '"not_found"' in refusal
    assert '"forbidden"' not in refusal


def test_only_your_own_audio_can_be_put_on_a_board():
    # Without this a member could put someone else's private clip on the shared
    # board by id — the same escalation the photo collector guards against.
    assert 'str(asset.owner_id) != str(user_id)' in SOURCE
    assert 'asset.kind != "audio"' in SOURCE


def test_the_shared_board_is_curated_not_open():
    assert routes.CURATE
    # Gated on both the way in and the way out, or a member could delete from a
    # board they cannot add to.
    assert SOURCE.count(f"has_capability(db, user_id, CURATE)") >= 2


def test_the_trigger_reaches_the_room_and_only_the_room():
    # Published to the call's participants, not "*". A clip fired in a private
    # channel must not be audible to the whole community.
    frame = SOURCE.split("await publish(")[1][:200]
    assert "listeners" in frame
    assert '"*"' not in frame


def test_the_frame_carries_the_audio_url():
    # So a client plays on the frame rather than making a second round trip —
    # the delay before a punchline is the whole point of a soundboard.
    assert re.search(r'"url":\s*_asset_url\(asset\)', SOURCE)
