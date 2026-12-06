"""Consent rules for "who's in this photo" (media/people.py).

Pure functions, no DB. What's pinned down here is consent: who may take a
person out of a photo, and the fact that doing so is permanent. "In photos" is
visible to visitors and removable by you, which puts the whole consent story on
the remove, so the remove is the part that gets tested hardest.

The audience rule — `gallery.can_see_photo`, "may this person lay eyes on it at
all" — is deliberately absent: it is a single SQL expression with no Python
twin, so there is nothing to unit-test that wouldn't be a second, driftable copy
of it. That one encoding, shared by every caller, IS the mitigation.
"""
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import CheckConstraint

from roundtable.media.gallery import TAGGED, UPLOADS, parse_bucket
from roundtable.media.people import is_tombstoned, may_remove
from roundtable.models.notification import NOTIFICATION_KINDS, Notification


@dataclass
class FakeEntry:
    removed_at: datetime | None = None


PERSON = "u-person"
OWNER = "u-owner"
ADDER = "u-adder"
STRANGER = "u-stranger"


def test_the_person_in_the_photo_can_always_remove_themselves():
    # Non-negotiable, and the reason the bucket is allowed to be public at all.
    assert may_remove(PERSON, OWNER, PERSON) is True


def test_the_photos_owner_can_remove_someone():
    # Their picture, their gallery — somebody has to be able to clear a wrong or
    # malicious entry off it.
    assert may_remove(PERSON, OWNER, OWNER) is True


def test_a_moderator_can_remove_someone():
    assert may_remove(PERSON, OWNER, STRANGER, is_moderator=True) is True


def test_whoever_added_the_entry_cannot_remove_it():
    # An add is a claim about someone ELSE, so the person it names outranks the
    # person who made it. Un-adding a mistake still works — through the photo's
    # owner or the person — just not by fiat of the tagger.
    assert may_remove(PERSON, OWNER, ADDER) is False


def test_a_stranger_cannot_remove_someone():
    assert may_remove(PERSON, OWNER, STRANGER) is False


def test_uuid_and_string_ids_compare_equal():
    # The session hands routes a uuid.UUID and the row carries one from the DB; a
    # stringly comparison that missed this would refuse people their own remove.
    uid = uuid.uuid4()
    assert may_remove(uid, OWNER, str(uid)) is True


def test_no_entry_is_not_a_tombstone():
    # "Never been in this photo" must not read as "removed themselves", or
    # nobody could ever be added to anything.
    assert is_tombstoned(None) is False


def test_a_live_entry_is_not_a_tombstone():
    assert is_tombstoned(FakeEntry()) is False


def test_a_removed_entry_stays_a_tombstone():
    # The whole consent model: whoever added them cannot put them back.
    assert is_tombstoned(FakeEntry(removed_at=datetime.now(timezone.utc))) is True


def test_both_reserved_bucket_words_are_accepted():
    assert parse_bucket(UPLOADS) == (UPLOADS, True)
    assert parse_bucket(TAGGED) == (TAGGED, True)


def test_a_room_id_is_a_bucket():
    room = str(uuid.uuid4())
    assert parse_bucket(room) == (room, True)


def test_no_bucket_means_the_whole_stream():
    assert parse_bucket(None) == (None, True)
    assert parse_bucket("") == (None, True)
    assert parse_bucket("   ") == (None, True)


def test_a_bucket_that_is_neither_is_rejected():
    # Not pedantry: an unparseable bucket used to reach SQL as
    # `room_id = 'nonsense'` and come back as a 500 from Postgres refusing the
    # cast. Latent while `uploads` was the only reserved word — now a client
    # guessing "photos" or "tags" is a plausible mistake that should 400.
    assert parse_bucket("nonsense") == (None, False)
    assert parse_bucket("tags") == (None, False)


def test_photo_tag_is_a_notification_kind():
    assert "photo_tag" in NOTIFICATION_KINDS


def test_every_notification_kind_is_in_the_check_constraint():
    # notification.py states the kinds twice — the tuple and the CHECK's SQL —
    # and only the CHECK is enforced by the database. A kind added to the tuple
    # alone would pass every code path and then fail on INSERT in production,
    # which is why the CHECK changes in the same migration.
    check = next(
        c
        for c in Notification.__table__.constraints
        if isinstance(c, CheckConstraint) and c.name == "ck_notifications_kind"
    )
    sqltext = str(check.sqltext)
    for kind in NOTIFICATION_KINDS:
        assert f"'{kind}'" in sqltext, f"{kind} is missing from ck_notifications_kind"
