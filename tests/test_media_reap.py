"""What the unclaimed-file sweep must never take.

The reaper deletes on the strength of an ABSENCE — no row points at this file —
which makes it the one thing in retention.py that can destroy something nothing
can rebuild. A `body_html` is persisted: a rendition removed while some body
still names it renders a broken image forever.

So the tests that matter here are the negative ones. Every "survives" case below
is a category of file tracked somewhere OTHER than `media_assets`, and each is a
mistake the storage card already made once — it read assets alone and reported
over half a real media root as unaccounted (fixed in 1059003). That was a wrong
number on a page; the same mistake behind a delete is unrecoverable. The two now
share one claim set (`media_claims`), and this asserts what it covers rather
than trusting it.
"""
import os
import time

from roundtable.config import Config
from roundtable.media.usage import claimed_relpaths
from roundtable.retention import _remove_unclaimed

# Every removal test below takes `media_root` (tests/conftest.py) rather than
# writing to tmp_path: the sweep walks Config.MEDIA_ROOT, and one pointed at an
# empty tree passes every assertion here without doing a thing.


def _write(root, relpath: str, *, age_days: float = 0.0) -> str:
    """A file at [relpath] under [root], aged [age_days] into the past."""
    path = os.path.join(str(root), relpath)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(b"x" * 10)
    if age_days:
        old = time.time() - age_days * 86400
        os.utime(path, (old, old))
    return relpath


def _cutoff(days: float) -> float:
    return time.time() - days * 86400


# --------------------------------------------------------------- claim set


def test_every_rendition_of_an_asset_is_claimed(fake_asset):
    asset = fake_asset({"320": "a/x_320.webp", "800": "a/x_800.webp", "1600": "a/x_1600.webp"})
    assert claimed_relpaths([asset]) == {"a/x_320.webp", "a/x_800.webp", "a/x_1600.webp"}


def test_clamped_renditions_collapse_rather_than_duplicating(fake_asset):
    """"800" and "1600" are routinely the same file — the source was smaller.

    The set matters: anything treating these as a list would be asking a
    membership question of a bag.
    """
    asset = fake_asset({"320": "a/x_320.webp", "800": "a/x_320.webp", "1600": "a/x_320.webp"})
    assert claimed_relpaths([asset]) == {"a/x_320.webp"}


def test_the_animated_rendition_is_claimed_like_any_other(fake_asset):
    """It sits in `renditions` under a non-numeric label precisely so unlink,
    usage and this all see it with no special case."""
    asset = fake_asset({"320": "a/x_320.webp", "animated": "a/x_anim.webp"})
    assert "a/x_anim.webp" in claimed_relpaths([asset])


def test_media_that_is_not_an_asset_is_claimed_too():
    """The bug this suite exists for. Avatars, emoji, group avatars and link
    thumbnails live in their own tables with a bare relpath column, and a claim
    set reading `media_assets` alone would call every one of them garbage."""
    extras = {
        "avatar": ["a/ada_avatar.webp"],
        "emoji": ["e/tableflip.webp"],
        "space avatar": ["g/hollow_avatar.webp"],
        "link thumbnail": ["c/card_thumb.webp"],
    }
    assert claimed_relpaths([], extras) == {
        "a/ada_avatar.webp",
        "e/tableflip.webp",
        "g/hollow_avatar.webp",
        "c/card_thumb.webp",
    }


def test_a_null_path_in_a_table_is_not_a_claim_on_nothing():
    """Most users have no avatar. A None must not become a claim, and must not
    blow the sweep up on the way past."""
    assert claimed_relpaths([], {"avatar": [None, "a/real.webp", ""]}) == {"a/real.webp"}


# ------------------------------------------------------------------ removal


def test_an_old_unclaimed_file_is_removed(media_root):
    _write(media_root, "2026/06/orphan_800.webp", age_days=30)
    removed, freed = _remove_unclaimed(set(), _cutoff(7))
    assert (removed, freed) == (1, 10)
    assert not os.path.exists(media_root / "2026/06/orphan_800.webp")


def test_a_claimed_file_survives_however_old_it_is(media_root):
    kept = _write(media_root, "2026/01/kept_800.webp", age_days=3650)
    removed, _ = _remove_unclaimed({kept}, _cutoff(7))
    assert removed == 0
    assert os.path.exists(media_root / kept)


def test_a_recent_unclaimed_file_survives(media_root):
    """The write-then-commit window, which is the whole reason for the grace.

    Renditions land on disk before the row that claims them commits, so a file
    seconds old and unclaimed is overwhelmingly an upload in flight rather than
    an orphan. This is also what makes the walk-then-query race harmless in
    either order.
    """
    _write(media_root, "2026/08/fresh_800.webp")
    removed, _ = _remove_unclaimed(set(), _cutoff(7))
    assert removed == 0
    assert os.path.exists(media_root / "2026/08/fresh_800.webp")


def test_the_boundary_is_the_cutoff_not_a_guess(media_root):
    _write(media_root, "2026/06/just_inside.webp", age_days=6.9)
    _write(media_root, "2026/06/just_outside.webp", age_days=7.1)
    removed, _ = _remove_unclaimed(set(), _cutoff(7))
    assert removed == 1
    assert os.path.exists(media_root / "2026/06/just_inside.webp")
    assert not os.path.exists(media_root / "2026/06/just_outside.webp")


def test_one_orphan_among_claimed_neighbours_is_the_only_casualty(media_root):
    """Files share a dated directory. Reaping by directory, or getting the
    relpath prefix wrong, would take the neighbours with it."""
    claimed = {
        _write(media_root, "2026/06/a_320.webp", age_days=30),
        _write(media_root, "2026/06/a_800.webp", age_days=30),
    }
    _write(media_root, "2026/06/b_800.webp", age_days=30)
    removed, _ = _remove_unclaimed(claimed, _cutoff(7))
    assert removed == 1
    assert sorted(os.listdir(media_root / "2026/06")) == ["a_320.webp", "a_800.webp"]


def test_a_nested_path_is_matched_as_written_not_by_basename(media_root):
    """Renditions are keyed by `YYYY/MM/hex_w.webp`. A claim set compared on
    basenames would spare a same-named file in a different month — or, worse,
    a matching-by-suffix bug would spare nothing consistently."""
    claimed = {_write(media_root, "2026/06/dup.webp", age_days=30)}
    _write(media_root, "2026/07/dup.webp", age_days=30)
    removed, _ = _remove_unclaimed(claimed, _cutoff(7))
    assert removed == 1
    assert os.path.exists(media_root / "2026/06/dup.webp")
    assert not os.path.exists(media_root / "2026/07/dup.webp")


def test_directories_are_left_alone_even_when_they_empty_out(media_root):
    """An empty 2026/06/ costs an inode. Removing directories mid-walk races the
    next upload choosing that same dated subdirectory."""
    _write(media_root, "2026/06/orphan.webp", age_days=30)
    _remove_unclaimed(set(), _cutoff(7))
    assert os.path.isdir(media_root / "2026/06")


def test_a_missing_media_root_is_not_an_error(tmp_path, monkeypatch):
    """A fresh instance that has never taken an upload has no media root yet.
    The nightly sweep must not be the thing that raises on it."""
    monkeypatch.setattr(Config, "MEDIA_ROOT", str(tmp_path / "never-created"))
    assert _remove_unclaimed(set(), _cutoff(7)) == (0, 0)
