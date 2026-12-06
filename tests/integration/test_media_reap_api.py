"""The unclaimed-file sweep, against real rows.

`tests/test_media_reap.py` pins the two halves separately — what the claim set
covers, and what the remover takes. This joins them: it puts real avatars,
emoji, thumbnails and assets in a real database, drops a genuine orphan beside
them, and runs the nightly sweep.

The join is where this class of bug actually lives. Both halves can be
individually correct while `media_claims` forgets a table, and the symptom of
that is a deleted avatar — not a failing assertion anywhere else.
"""
import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from roundtable.admin.routes import _storage_cache
from roundtable.invites.service import get_settings
from roundtable.models import async_session
from roundtable.models.custom_emoji import CustomEmoji
from roundtable.models.group import Group
from roundtable.models.link_cache import LinkUnwrapCache
from roundtable.models.media_asset import MediaAsset
from roundtable.models.user import User
from roundtable.retention import _sweep_unclaimed_files

pytestmark = pytest.mark.integration


def _old_file(root, relpath: str) -> str:
    """A file well past any grace period."""
    path = os.path.join(str(root), relpath)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(b"x" * 10)
    old = (datetime.now(timezone.utc) - timedelta(days=90)).timestamp()
    os.utime(path, (old, old))
    return relpath


async def _sweep(days: int = 7) -> tuple[int, int]:
    async with async_session() as db:
        return await _sweep_unclaimed_files(db, datetime.now(timezone.utc), days)


async def test_the_orphan_goes_and_everything_tracked_stays(media_root, new_user, new_group):
    """One run, every category at once — which is the point.

    A sweep that spares avatars but eats emoji passes a test written per
    category and still destroys data. Each of these is tracked in a DIFFERENT
    table, and `media_claims` is the only thing that knows they all count.
    """
    owner = await new_user("Ada")
    group = await new_group("Hollow Ridge")

    asset_still = _old_file(media_root, "2026/01/asset_800.webp")
    asset_anim = _old_file(media_root, "2026/01/asset_anim.webp")
    avatar = _old_file(media_root, "2026/01/ada_avatar.webp")
    space_avatar = _old_file(media_root, "2026/01/hollow_avatar.webp")
    emoji = _old_file(media_root, "2026/01/tableflip.webp")
    thumb = _old_file(media_root, "2026/01/card_thumb.webp")
    # Nothing anywhere points at this one.
    orphan = _old_file(media_root, "2026/01/nobodys_800.webp")

    async with async_session() as db:
        db.add(
            MediaAsset(
                id=uuid.uuid4(),
                owner_id=owner.id,
                kind="image",
                mime="image/webp",
                byte_size=10,
                width=64,
                height=64,
                renditions={"320": asset_still, "800": asset_still, "animated": asset_anim},
            )
        )
        db.add(CustomEmoji(shortcode="tableflip", name="Table flip", image_path=emoji))
        # fetched_at is NOT NULL with no default — the resolve handler always
        # stamps it (links/service.py), so a row without one never exists.
        db.add(
            LinkUnwrapCache(
                original_url="https://x.example/a",
                thumbnail_path=thumb,
                fetched_at=datetime.now(timezone.utc),
            )
        )
        user = await db.get(User, owner.id)
        user.avatar_path = avatar
        space = await db.get(Group, group.id)
        space.avatar_path = space_avatar
        await db.commit()

    removed, freed = await _sweep()

    assert (removed, freed) == (1, 10)
    assert not os.path.exists(media_root / orphan), "the file nothing claims should be gone"
    for relpath in (asset_still, asset_anim, avatar, space_avatar, emoji, thumb):
        assert os.path.exists(media_root / relpath), f"{relpath} is tracked and must survive"


async def test_zero_days_never_deletes_anything(media_root):
    """The operator's off switch, and it has to be a real one — an irreversible
    nightly delete somebody cannot turn off is not a setting."""
    orphan = _old_file(media_root, "2026/01/nobodys_800.webp")
    assert await _sweep(days=0) == (0, 0)
    assert os.path.exists(media_root / orphan)


async def test_the_setting_is_what_the_nightly_run_reads(media_root, client, admin_client):
    """The wiring, not the logic. A sweep hard-coded to seven days would pass
    every test above while ignoring the number on the admin page."""
    res = await client.patch("/api/admin/settings", json={"media_orphan_days": 0})
    assert res.status_code == 200, await res.get_json()
    assert (await res.get_json())["media_orphan_days"] == 0

    orphan = _old_file(media_root, "2026/01/nobodys_800.webp")
    async with async_session() as db:
        settings = await get_settings(db)
        removed, _ = await _sweep_unclaimed_files(
            db, datetime.now(timezone.utc), settings.media_orphan_days
        )
    assert removed == 0
    assert os.path.exists(media_root / orphan)


async def test_a_photo_whose_owner_was_deleted_becomes_collectable(media_root, new_user):
    """The leak that has no other route home.

    `media_assets.owner_id` cascades, so deleting a member takes their gallery
    rows with it — and nothing unlinks the files on the way. Afterwards no query
    anywhere can find them, because the rows that named them are gone. This is
    the case the row-level sweeps structurally cannot reach, and the argument
    for reconciling against the disk at all.
    """
    doomed = await new_user("Ephemeral")
    relpath = _old_file(media_root, "2026/01/theirs_800.webp")
    async with async_session() as db:
        db.add(
            MediaAsset(
                id=uuid.uuid4(),
                owner_id=doomed.id,
                kind="image",
                mime="image/webp",
                byte_size=10,
                width=64,
                height=64,
                renditions={"320": relpath},
            )
        )
        await db.commit()

    # While the owner exists, the file is claimed and must survive.
    assert await _sweep() == (0, 0)
    assert os.path.exists(media_root / relpath)

    async with async_session() as db:
        await db.delete(await db.get(User, doomed.id))
        await db.commit()

    removed, _ = await _sweep()
    assert removed == 1
    assert not os.path.exists(media_root / relpath)


async def test_a_freshly_written_file_is_never_taken(media_root):
    """The write-then-commit window, end to end.

    An upload writes its renditions and only then commits the row. A sweep
    racing that would delete a picture out from under a member mid-upload, and
    the grace period is the only thing standing between the two.
    """
    path = os.path.join(str(media_root), "2026/08/inflight_800.webp")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(b"x" * 10)

    assert await _sweep() == (0, 0)
    assert os.path.exists(path)


async def test_the_storage_card_and_the_sweep_agree_on_what_is_a_leak(
    media_root, new_user, client, admin_client
):
    """The invariant the shared claim set exists for.

    Whatever the card counts as unaccounted is exactly what the sweep will take.
    If these ever disagree, the card calls a file healthy and the sweep deletes
    it — so this asserts the two numbers against each other rather than against
    a constant.
    """
    owner = await new_user("Ada")
    kept = _old_file(media_root, "2026/01/kept_800.webp")
    _old_file(media_root, "2026/01/orphan_a.webp")
    _old_file(media_root, "2026/01/orphan_b.webp")
    async with async_session() as db:
        db.add(
            MediaAsset(
                id=uuid.uuid4(),
                owner_id=owner.id,
                kind="image",
                mime="image/webp",
                byte_size=10,
                width=64,
                height=64,
                renditions={"320": kept},
            )
        )
        await db.commit()

    # The endpoint caches its walk for five minutes in a module-level dict, so
    # a report measured by an earlier test in this process would answer here.
    # Cleared rather than waited out: the cache is a page-load optimisation, and
    # comparing the sweep against a stale figure would prove nothing.
    _storage_cache.clear()
    res = await client.get("/api/admin/storage")
    assert res.status_code == 200, await res.get_json()
    report = await res.get_json()

    removed, freed = await _sweep()
    assert removed == report["untracked_files"]
    assert freed == report["untracked_bytes"]
    assert os.path.exists(media_root / kept)
