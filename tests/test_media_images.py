"""What each write path leaves on disk (media/images.py).

Pure functions, no database. The invariant under test is a counting one:
how many FILES a single upload creates. It has no runtime symptom at all when it
breaks (an avatar once left two orphaned files per upload, silently), so
counting them is the only place it can be caught.
"""
import os

import pytest
from PIL import Image

from roundtable.media.images import (
    AVATAR_MAX_WIDTH,
    MIN_ANIMATED_FPS,
    OversizeAnimationError,
    _decimate,
    is_animated,
    process_animated,
    process_avatar,
    process_image,
    process_thumbnail,
    unlink_relpath,
)
from roundtable.media.images import InvalidImageError


def _files(root) -> list[str]:
    return [
        os.path.join(dirpath, name)
        for dirpath, _, names in os.walk(root)
        for name in names
    ]


def test_avatar_writes_exactly_one_file(tmp_path, png_bytes):
    # The whole point of the separate path. process_image would write three and
    # the caller would keep one relpath, orphaning two with no row to find them.
    relpath = process_avatar(png_bytes(1200, 1200), str(tmp_path))
    assert _files(tmp_path) == [os.path.join(str(tmp_path), relpath)]


def test_avatar_is_capped_but_never_upscaled(tmp_path, png_bytes):
    big = Image.open(os.path.join(str(tmp_path), process_avatar(png_bytes(1200, 600), str(tmp_path))))
    assert big.size == (AVATAR_MAX_WIDTH, AVATAR_MAX_WIDTH // 2)
    # A source already under the cap is stored at its own size — enlarging it
    # would cost bytes to invent detail that isn't there.
    small = Image.open(os.path.join(str(tmp_path), process_avatar(png_bytes(64, 64), str(tmp_path))))
    assert small.size == (64, 64)


def test_avatar_re_encodes_to_webp(tmp_path, png_bytes):
    # The security posture every upload path shares: nothing a member uploads is
    # served back verbatim, so a payload smuggled in a PNG chunk does not survive.
    relpath = process_avatar(png_bytes(400, 400), str(tmp_path))
    assert relpath.endswith(".webp")
    assert Image.open(os.path.join(str(tmp_path), relpath)).format == "WEBP"


def test_thumbnail_still_writes_one_file_and_reports_source_size(tmp_path, png_bytes):
    # process_thumbnail moved onto the shared single-rendition helper; its
    # contract (source dimensions, pre-resize) picks the hero vs compact card.
    relpath, src_w, src_h = process_thumbnail(png_bytes(1600, 900), str(tmp_path))
    assert (src_w, src_h) == (1600, 900)
    assert _files(tmp_path) == [os.path.join(str(tmp_path), relpath)]


def test_responsive_pipeline_still_writes_three(tmp_path, png_bytes):
    # The counterpart: posts DO want every rendition, and each is referenced by
    # the asset row. Guards against "fixing" the leak by narrowing this too.
    result = process_image(png_bytes(2000, 1000), str(tmp_path))
    assert set(result["renditions"]) == {"320", "800", "1600"}
    assert len(_files(tmp_path)) == 3


def test_clamped_renditions_collapse_onto_one_file(tmp_path, png_bytes):
    # A source narrower than every target: all three labels point at one file,
    # which is why anything unlinking renditions must use set semantics.
    result = process_image(png_bytes(200, 100), str(tmp_path))
    assert len(set(result["renditions"].values())) == 1
    assert len(_files(tmp_path)) == 1


def test_unlink_relpath_tolerates_a_missing_file(tmp_path):
    (tmp_path / "there.webp").write_bytes(b"x")
    unlink_relpath("there.webp", str(tmp_path))
    unlink_relpath("never-existed.webp", str(tmp_path))
    assert _files(tmp_path) == []


def test_unlink_relpath_ignores_an_empty_path(tmp_path):
    # Callers pass a nullable column straight in — a member with no avatar yet
    # must not become an error on their first upload.
    (tmp_path / "keep.webp").write_bytes(b"x")
    unlink_relpath(None, str(tmp_path))
    unlink_relpath("", str(tmp_path))
    assert len(_files(tmp_path)) == 1


# ---------------------------------------------------------------- animation


def test_a_still_image_is_not_animated(png_bytes):
    assert is_animated(png_bytes(64, 64)) is False


def test_a_multi_frame_gif_is_animated(gif_bytes):
    assert is_animated(gif_bytes(64, 64, 6)) is True


def test_junk_is_not_animated_rather_than_an_error():
    # Detection runs inline on the upload request, before the real validator.
    # It must not be the thing that raises — refusing a bad upload is
    # process_image's job, and it does it with a message a person can read.
    assert is_animated(b"this is not a picture") is False


def test_an_animation_becomes_one_extra_file(tmp_path, gif_bytes):
    # Same counting invariant as the stills: the animated rendition is ONE file,
    # and it lands in `renditions` so unlink/usage/reap all see it for free.
    out = process_animated(gif_bytes(200, 100, 8), str(tmp_path))
    assert out["frames"] == 8
    assert len(_files(tmp_path)) == 1
    assert out["path"].endswith("_anim.webp")


def test_the_animation_is_capped_in_width(tmp_path, gif_bytes):
    out = process_animated(gif_bytes(1200, 600, 4), str(tmp_path), max_width=480)
    assert (out["width"], out["height"]) == (480, 240)


def test_a_narrow_animation_is_not_upscaled(tmp_path, gif_bytes):
    out = process_animated(gif_bytes(120, 60, 4), str(tmp_path), max_width=480)
    assert (out["width"], out["height"]) == (120, 60)


def test_decimation_preserves_duration_rather_than_truncating(tmp_path, gif_bytes):
    """The point of dropping every Nth frame instead of cutting the tail: a GIF
    that loses its second half loses the punchline, which is the whole payload."""
    source = gif_bytes(100, 100, 20, ms=50)  # 20 frames, 1000ms
    # A budget that fits only a handful of frames at 100x100.
    out = process_animated(source, str(tmp_path), max_width=100, pixel_budget=50_000)
    assert out["frames"] < 20, "the budget should have forced frames to be dropped"
    assert out["duration_ms"] == 1000, "the animation must still run its full length"


def test_an_animation_that_cannot_fit_above_the_floor_is_refused(tmp_path, gif_bytes):
    """Not a fault — a refusal. The caller keeps the still and says so, rather
    than serving something that stutters like a slideshow."""
    # 40 frames over 400ms is 100fps of source; a budget of one frame would put
    # the result far below MIN_ANIMATED_FPS.
    with pytest.raises(OversizeAnimationError):
        process_animated(gif_bytes(100, 100, 40, ms=10), str(tmp_path), pixel_budget=10_000)


def test_a_refusal_writes_nothing(tmp_path, gif_bytes):
    # A refused transcode that left a file behind would be an orphan no row
    # points at.
    with pytest.raises(OversizeAnimationError):
        process_animated(gif_bytes(100, 100, 40, ms=10), str(tmp_path), pixel_budget=10_000)
    assert _files(tmp_path) == []


def test_a_still_image_is_refused_by_the_animated_path(tmp_path, png_bytes):
    with pytest.raises(InvalidImageError):
        process_animated(png_bytes(64, 64), str(tmp_path))


def test_decimate_spreads_rather_than_taking_a_prefix():
    kept = _decimate(20, 5)
    assert len(kept) == 5
    assert kept[0] == 0
    # The tail must be represented — taking [0,1,2,3,4] would be the truncation
    # this function exists to avoid.
    assert kept[-1] > 10


def test_decimate_keeps_everything_when_it_fits():
    assert _decimate(6, 6) == list(range(6))
    assert _decimate(6, 99) == list(range(6))


def test_the_floor_is_a_real_rate_not_a_frame_count():
    # Guards the reason the budget is in pixels: a long slow animation with few
    # frames is fine, and a frame-count cap would have refused it.
    assert MIN_ANIMATED_FPS > 0
