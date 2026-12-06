"""What the media directory is holding.

The one thing a storage report must never do is overstate. Renditions clamp to
the source width, so "800" and "1600" are routinely the SAME file — counting per
label rather than per path would report more bytes than the disk holds, and an
operator acting on that number would be acting on fiction.
"""
from roundtable.media.usage import attribute


def test_a_file_two_labels_point_at_is_counted_once(fake_asset):
    sizes = {"a_320.webp": 100, "a_800.webp": 900}
    asset = fake_asset({"320": "a_320.webp", "800": "a_800.webp", "1600": "a_800.webp"}, "image")
    report = attribute(sizes, [asset])
    assert report["by_kind"] == [{"kind": "image", "assets": 1, "bytes": 1000}]
    assert report["untracked_bytes"] == 0


def test_bytes_no_asset_claims_are_reported_separately(fake_asset):
    """A different leak from rows nothing references, and one no amount of
    tidying inside the app reclaims — so it gets its own line rather than
    disappearing into a total."""
    sizes = {"a.webp": 100, "left/behind.webp": 777}
    report = attribute(sizes, [fake_asset({"320": "a.webp"}, "image")])
    assert report["untracked_bytes"] == 777
    assert report["untracked_files"] == 1


def test_kinds_are_totalled_separately(fake_asset):
    """They have different reap stories — audio is swept, images never are — so
    a single total would hide the half that actually grows."""
    sizes = {"img.webp": 10, "clip.webp": 5}
    report = attribute(
        sizes,
        [fake_asset({"320": "img.webp"}, "image"), fake_asset({"source": "clip.webp"}, "audio")],
    )
    assert report["by_kind"] == [
        {"kind": "audio", "assets": 1, "bytes": 5},
        {"kind": "image", "assets": 1, "bytes": 10},
    ]


def test_a_rendition_whose_file_is_gone_costs_nothing_rather_than_raising(fake_asset):
    """`unlink_renditions` tolerates missing files, so a row can outlive one of
    its paths. Reporting must survive the same state."""
    report = attribute({}, [fake_asset({"320": "vanished.webp"}, "image")])
    assert report["by_kind"] == [{"kind": "image", "assets": 1, "bytes": 0}]
    assert report["total_bytes"] == 0


def test_two_assets_sharing_a_path_do_not_double_count_it(fake_asset):
    """Defensive: nothing writes shared paths today, but a report that inflates
    when they appear is worse than one that never could."""
    sizes = {"shared.webp": 50}
    report = attribute(
        sizes,
        [fake_asset({"320": "shared.webp"}, "image"), fake_asset({"320": "shared.webp"}, "image")],
    )
    assert report["by_kind"] == [{"kind": "image", "assets": 2, "bytes": 50}]
    assert report["untracked_bytes"] == 0


def test_media_other_tables_own_is_not_reported_as_a_leak(fake_asset):
    """Emoji, avatars, space avatars and link-card thumbnails each live in their
    own table with a bare relpath column — none of them is a MediaAsset. The
    first instance this ran against reported over half its media root as
    unaccounted when nearly all of it was tracked perfectly well elsewhere.

    A report that cries leak at healthy files is as bad as one that understates:
    somebody acts on it either way."""
    sizes = {"img.webp": 100, "emoji_x.webp": 40, "ava.webp": 60, "cards/t.webp": 80}
    report = attribute(
        sizes,
        [fake_asset({"320": "img.webp"}, "image")],
        {
            "emoji": ["emoji_x.webp"],
            "avatar": ["ava.webp"],
            "link thumbnail": ["cards/t.webp"],
        },
    )
    assert report["untracked_bytes"] == 0
    assert report["untracked_files"] == 0
    assert [row["kind"] for row in report["by_kind"]] == [
        "avatar",
        "emoji",
        "image",
        "link thumbnail",
    ]


def test_what_remains_unaccounted_is_a_real_leak():
    """What the figure is for, using the leak that proved it.

    Avatar upload used to run the full image pipeline (320/800/1600) and keep
    only the 320 in `users.avatar_path`, orphaning two files per upload with no
    row that could ever find them (avatars now write one file). Orphans from before that fix are still on disk on any instance that
    ran the old code, and this is the only thing that can see them: nothing in
    the database records that they exist."""
    sizes = {"ava_320.webp": 60, "ava_800.webp": 150, "ava_1600.webp": 150}
    report = attribute(sizes, [], {"avatar": ["ava_320.webp"]})
    assert report["untracked_bytes"] == 300
    assert report["untracked_files"] == 2
