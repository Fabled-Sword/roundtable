"""Running a member's decoder at arm's length.

`process_animated` is the one place this server hands arbitrary uploaded bytes
to a full decoder, and until now nothing bounded that call. Two things were
reachable by anyone with an account: a decode that never finished (with
`BATCH = 1`, holding the transcode lane against everybody else), and a
decompression bomb whose frames exhausted the server rather than one process.

What is pinned here is the SUPERVISION, not the decoding — tests/test_media_
images.py already covers what a decode produces. These say the wrapper is
transparent when the work behaves and terminal when it does not, because a
timeout that quietly let the work continue would look identical from the
outside and is exactly the bug `asyncio.wait_for` would have shipped.
"""
import pytest

from roundtable.media.images import InvalidImageError, OversizeAnimationError
from roundtable.media.sandbox import TranscodeTimeout, run_bounded

# Generous: this is not a performance assertion, it is "does the normal path
# survive being moved into a child process at all". A number tight enough to
# fail on a loaded CI runner would be testing the runner.
GENEROUS = 120.0


def test_a_good_animation_comes_back_intact(tmp_path, gif_bytes):
    """The transparency claim. The decode now happens in another process, and
    everything downstream reads this dict — a shape that survived the trip in
    pieces would break the worker without any of the failure tests noticing."""
    out = run_bounded(
        gif_bytes(64, 64, 6),
        str(tmp_path),
        max_width=48,
        pixel_budget=40_000_000,
        timeout=GENEROUS,
    )
    assert out["path"].endswith("_anim.webp")
    assert (out["width"], out["height"]) == (48, 48)
    assert out["frames"] == 6
    assert out["duration_ms"] > 0
    assert (tmp_path / out["path"]).exists()


def test_a_decoder_refusal_arrives_as_itself(tmp_path, png_bytes):
    """Raised in the child, re-raised in the parent as the same class.

    This is what lets `_transcode_one` reason about one set of exceptions
    whether or not the work was sandboxed. Flattening them into a generic
    "child failed" would have cost the member their reason.
    """
    with pytest.raises(InvalidImageError):
        run_bounded(
            png_bytes(), str(tmp_path), max_width=48, pixel_budget=40_000_000, timeout=GENEROUS
        )


def test_a_policy_refusal_arrives_as_itself(tmp_path, gif_bytes):
    with pytest.raises(OversizeAnimationError):
        run_bounded(
            gif_bytes(100, 100, 40, ms=10),
            str(tmp_path),
            max_width=100,
            pixel_budget=10_000,
            timeout=GENEROUS,
        )


def test_the_budget_is_enforced_rather_than_announced(tmp_path, gif_bytes):
    """The one that matters.

    A deadline already past cannot be met by any child, however trivial its
    work: `spawn` alone costs hundreds of milliseconds before the decoder is
    even imported. So this reliably exercises the kill path — and the assertion
    that follows is the real one. A thread-based timeout would have raised here
    too, while the work carried on burning a core with nothing watching it; a
    killed process cannot, and the empty directory is the proof that the decode
    did not finish behind our back.
    """
    with pytest.raises(TranscodeTimeout):
        run_bounded(
            gif_bytes(64, 64, 6),
            str(tmp_path),
            max_width=48,
            pixel_budget=40_000_000,
            timeout=0.01,
        )
    assert list(tmp_path.rglob("*_anim.webp")) == []
