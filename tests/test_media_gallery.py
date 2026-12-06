"""Who may see a photo on someone's profile (media/gallery.py).

Pure functions, no database. What's pinned down here is a privacy boundary,
which is the kind of thing that fails silently: a wrong answer doesn't raise, it
just quietly shows a picture to people who were never in the room.
"""
import os
from dataclasses import dataclass, field

from roundtable.media.gallery import (
    MEMBERS,
    PRIVATE,
    collect_shared,
    rendition_paths,
    room_reaches_community,
    unlink_renditions,
)


@dataclass
class FakeRoom:
    kind: str
    group_id: str | None
    id: str = "r1"


@dataclass
class FakeAsset:
    owner_id: str
    visibility: str = PRIVATE
    source: str = "shared"
    room_id: str | None = None
    renditions: dict = field(default_factory=dict)


MAIN = FakeRoom(kind="standing", group_id=None, id="main")
DM = FakeRoom(kind="dm", group_id=None, id="dm1")
GROUP_CHANNEL = FakeRoom(kind="standing", group_id="g1", id="chan1")


def test_only_the_main_space_reaches_the_community():
    assert room_reaches_community(MAIN) is True
    assert room_reaches_community(DM) is False
    # A group channel is a standing room too — the group_id is the whole
    # difference, and missing it is how a private group's photos would escape.
    assert room_reaches_community(GROUP_CHANNEL) is False


def test_no_room_reaches_nobody():
    assert room_reaches_community(None) is False


def test_sharing_into_the_main_space_makes_a_photo_gallery_visible():
    asset = FakeAsset(owner_id="u1")
    collect_shared([asset], MAIN, "u1")
    assert asset.visibility == MEMBERS


def test_a_dm_photo_stays_private():
    # The failure this whole module exists to prevent: a picture sent to one
    # person turning up on a profile the whole community can read.
    asset = FakeAsset(owner_id="u1")
    collect_shared([asset], DM, "u1")
    assert asset.visibility == PRIVATE


def test_a_group_channel_photo_stays_private():
    asset = FakeAsset(owner_id="u1")
    collect_shared([asset], GROUP_CHANNEL, "u1")
    assert asset.visibility == PRIVATE


def test_someone_elses_asset_is_never_touched():
    # A document can reference ANY asset id. Without the owner check, posting
    # <img mediaId="..."> pointing at another user's private photo would publish
    # it to their profile — escalation dressed up as a message.
    victim = FakeAsset(owner_id="u2")
    collect_shared([victim], MAIN, "u1")
    assert victim.visibility == PRIVATE


def test_collection_widens_a_mixed_batch_selectively():
    mine = FakeAsset(owner_id="u1")
    theirs = FakeAsset(owner_id="u2")
    collect_shared([mine, theirs], MAIN, "u1")
    assert (mine.visibility, theirs.visibility) == (MEMBERS, PRIVATE)


def test_uuid_and_string_owner_ids_compare_equal():
    # Route code passes a uuid.UUID from the session and the asset carries one
    # from the DB; a stringly comparison that missed this would silently collect
    # nothing at all.
    import uuid

    uid = uuid.uuid4()
    asset = FakeAsset(owner_id=uid)
    collect_shared([asset], MAIN, str(uid))
    assert asset.visibility == MEMBERS


def test_collection_never_narrows():
    # Hiding a photo is the owner's decision; nothing automatic undoes it.
    asset = FakeAsset(owner_id="u1", visibility=MEMBERS)
    collect_shared([asset], DM, "u1")
    assert asset.visibility == MEMBERS


def test_resharing_a_hidden_photo_publicly_brings_it_back():
    # Not a leak: everyone in the main space is looking at the image already.
    asset = FakeAsset(owner_id="u1", visibility=PRIVATE)
    collect_shared([asset], MAIN, "u1")
    assert asset.visibility == MEMBERS


def test_origin_is_recorded_even_where_visibility_is_not_granted():
    # The two decisions must not share a guard. A DM photo still belongs to the
    # "shared in that DM" bucket of its OWNER's gallery — it just isn't shown to
    # anyone else. Gating origin on reach too would leave every private photo
    # uncategorised.
    asset = FakeAsset(owner_id="u1")
    collect_shared([asset], DM, "u1")
    assert (asset.room_id, asset.visibility) == ("dm1", PRIVATE)


def test_origin_is_recorded_for_a_group_channel():
    asset = FakeAsset(owner_id="u1")
    collect_shared([asset], GROUP_CHANNEL, "u1")
    assert (asset.room_id, asset.visibility) == ("chan1", PRIVATE)


def test_origin_is_first_wins():
    # Re-sharing an old picture must not move it out of the bucket people
    # already found it in.
    asset = FakeAsset(owner_id="u1", room_id="chan1")
    collect_shared([asset], MAIN, "u1")
    assert asset.room_id == "chan1"
    # ...though the main-space share still earns it visibility.
    assert asset.visibility == MEMBERS


def test_someone_elses_asset_gets_no_origin_either():
    victim = FakeAsset(owner_id="u2")
    collect_shared([victim], MAIN, "u1")
    assert victim.room_id is None


def test_no_room_records_nothing():
    asset = FakeAsset(owner_id="u1")
    collect_shared([asset], None, "u1")
    assert (asset.room_id, asset.visibility) == (None, PRIVATE)


def test_source_is_left_alone():
    # `source` records how an asset ENTERED the gallery, so a direct upload that
    # later gets shared is still an upload.
    asset = FakeAsset(owner_id="u1", source="direct")
    collect_shared([asset], MAIN, "u1")
    assert asset.source == "direct"


def test_empty_batch_is_a_no_op():
    collect_shared([], MAIN, "u1")


def _asset(**over):
    from roundtable.models.media_asset import MediaAsset

    fields = dict(
        owner_id="u1", kind="image", mime="image/webp", byte_size=1,
        width=1, height=1, renditions={}, source="shared", visibility="private",
    )
    return MediaAsset(**{**fields, **over})


# `origin: null` alone is ambiguous — it means both "never shared anywhere" and
# "shared somewhere you can't be told about". A client can't decrement the right
# filter chip from that, so `bucket` separates the two.
def test_bucket_is_uploads_when_there_is_no_room():
    assert _asset(room_id=None).gallery_dict(None)["bucket"] == "uploads"


def test_bucket_is_the_room_when_the_viewer_may_be_told():
    origin = {"room_id": "r1", "kind": "standing", "label": "hiking", "group_name": None}
    assert _asset(room_id="r1").gallery_dict(origin)["bucket"] == "r1"


def test_bucket_is_withheld_when_the_origin_is():
    # The photo is still in the stream — its owner made it visible — but naming
    # the room it came from would out a private group or a DM partner.
    photo = _asset(room_id="r1").gallery_dict(None)
    assert photo["bucket"] is None
    assert photo["origin"] is None


def test_rendition_paths_collapses_duplicates():
    # Renditions larger than the source point at the same file, so "800" and
    # "1600" are routinely one path. Unlinking a list would try it twice.
    asset = FakeAsset(
        owner_id="u1",
        renditions={"320": "a/small.webp", "800": "a/big.webp", "1600": "a/big.webp"},
    )
    assert rendition_paths(asset) == {"a/small.webp", "a/big.webp"}


def test_unlink_removes_every_file(tmp_path):
    for name in ("small.webp", "big.webp"):
        (tmp_path / name).write_bytes(b"x")
    asset = FakeAsset(
        owner_id="u1",
        renditions={"320": "small.webp", "800": "big.webp", "1600": "big.webp"},
    )
    unlink_renditions(asset, str(tmp_path))
    assert os.listdir(tmp_path) == []


def test_unlink_tolerates_a_missing_file(tmp_path):
    # A stale path must not abort the delete, or the photo becomes undeletable
    # forever — the row is the record that matters.
    (tmp_path / "present.webp").write_bytes(b"x")
    asset = FakeAsset(
        owner_id="u1",
        renditions={"320": "gone.webp", "800": "present.webp"},
    )
    unlink_renditions(asset, str(tmp_path))
    assert os.listdir(tmp_path) == []
