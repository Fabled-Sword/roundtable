import io
import os
import uuid
from datetime import datetime, timezone

from PIL import Image, ImageOps, ImageSequence

# Responsive widths the composer/feed pick from via srcset. Targets wider than
# the source are clamped to the source width (we never upscale).
RENDITION_WIDTHS = (320, 800, 1600)
OUTPUT_MIME = "image/webp"
# Single-rendition cap for link-card thumbnails — cards never need full res.
THUMBNAIL_MAX_WIDTH = 800
# Avatars render at 32-64px almost everywhere and at ~160px on a profile, so one
# 320-wide file covers every surface at 2x. Deliberately NOT the responsive
# pipeline: an avatar has no srcset to feed, and writing 800/1600 for one meant
# two files nothing referenced and no reap could find.
AVATAR_MAX_WIDTH = 320
# The animated ceiling, as the DEFAULTS behind `process_animated`'s parameters.
# The live numbers are `site_settings.animated_max_width` and
# `animated_budget_mp`, which the transcode worker reads per job — this is a
# judgement call ("what am I willing to hand a phone", the operator's framing,
# not "what will my server survive") and nobody knows the right answer for an
# instance until real animations have gone through it.
#
# These stay because a decode function should be callable without a database:
# tests, a future one-off script, anything that wants the shipped answer rather
# than this instance's. Change them and you change what a NEW instance starts
# with, not what any running one does.
#
# Capped below the 800 stills use. Motion masks detail, and width is the
# cheapest lever on both the bytes a phone downloads and the work it does
# decoding every frame.
ANIMATED_MAX_WIDTH = 480
# Total OUTPUT pixels (frames x width x height). Budgeted on pixels rather than
# a frame count because a frame count is a stand-in for a memory bound that only
# works if a dimension is silently assumed — 60 frames is nothing at 128px
# (process_emoji) and a lot at 480px. ~40M is 480x270 at 20fps for 15s.
ANIMATED_PIXEL_BUDGET = 40_000_000
# Below this, dropping further frames stops producing an animation and starts
# producing a slideshow. A source that cannot fit the budget above this rate is
# REFUSED — and since 0095 that refusal is a failed upload, reported to whoever
# posted it, not a still quietly standing in for the animation they sent.
MIN_ANIMATED_FPS = 5.0
# What a frame claims when it says nothing. GIF's own default.
DEFAULT_FRAME_MS = 100


class InvalidImageError(ValueError):
    """Raised when the uploaded bytes are not a decodable image."""


class OversizeAnimationError(ValueError):
    """Raised when an animation cannot fit the budget above MIN_ANIMATED_FPS.

    Distinct from InvalidImageError on purpose: this is a policy refusal, not a
    broken file. Nothing is wrong with the upload — it is larger than the
    operator's ceiling allows, and the same file goes through if the operator
    raises it, which is why the two produce different wording and the same
    retryable state (media/transcode.py).
    """


def _decode_normalized(data: bytes) -> Image.Image:
    """Decode bytes, bake in EXIF orientation, and drop all metadata.

    The convert() returns a fresh image whose EXIF/GPS/thumbnail blocks do not
    survive — re-encoding to WebP afterwards completes the metadata strip.
    """
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except Exception as exc:  # PIL raises a variety of types on bad input
        raise InvalidImageError("not a valid image") from exc
    img = ImageOps.exif_transpose(img)
    has_alpha = img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info)
    return img.convert("RGBA" if has_alpha else "RGB")


def _dated_subdir(media_root: str) -> str:
    subdir = datetime.now(timezone.utc).strftime("%Y/%m")
    os.makedirs(os.path.join(media_root, subdir), exist_ok=True)
    return subdir


def process_image(data: bytes, media_root: str) -> dict:
    """Decode, EXIF-strip, and write responsive WebP renditions to disk.

    Returns {"width", "height", "renditions"} where renditions maps each target
    width label to a path relative to media_root. CPU-bound — call via an
    executor so it doesn't block the event loop.
    """
    img = _decode_normalized(data)
    orig_w, orig_h = img.size
    subdir = _dated_subdir(media_root)
    asset_hex = uuid.uuid4().hex

    rendered: dict[int, str] = {}  # actual width -> relpath (dedupe when clamped)
    out: dict[str, str] = {}  # target label -> relpath
    for target in RENDITION_WIDTHS:
        w = min(target, orig_w)
        if w not in rendered:
            if w == orig_w:
                resized = img
            else:
                h = max(1, round(orig_h * (w / orig_w)))
                resized = img.resize((w, h), Image.Resampling.LANCZOS)
            relpath = f"{subdir}/{asset_hex}_{w}.webp"
            resized.save(os.path.join(media_root, relpath), format="WEBP", quality=82, method=4)
            rendered[w] = relpath
        out[str(target)] = rendered[w]

    return {"width": orig_w, "height": orig_h, "renditions": out}


def _write_capped(
    data: bytes, media_root: str, max_width: int, suffix: str, quality: int
) -> tuple[str, int, int]:
    """Decode, EXIF-strip, downscale to `max_width`, and write ONE WebP.

    The single-rendition counterpart to `process_image`. Every use that wants
    one file at one size goes through here, so there is one place that knows a
    single-rendition write leaves exactly one file behind.

    Returns (relpath, source_width, source_height) — the dimensions are the
    original image's, before any resize, because callers use them to describe
    what was uploaded rather than what was stored.
    """
    img = _decode_normalized(data)
    w, h = img.size
    src_w, src_h = w, h
    if w > max_width:
        h = max(1, round(h * (max_width / w)))
        w = max_width
        img = img.resize((w, h), Image.Resampling.LANCZOS)
    subdir = _dated_subdir(media_root)
    relpath = f"{subdir}/{uuid.uuid4().hex}{suffix}.webp"
    img.save(os.path.join(media_root, relpath), format="WEBP", quality=quality, method=4)
    return relpath, src_w, src_h


def process_thumbnail(data: bytes, media_root: str) -> tuple[str, int, int]:
    """Decode, EXIF-strip, and write a single capped WebP thumbnail.

    Used for link-card images downloaded during unwrap. The source dimensions
    it returns choose the hero vs compact card layout.
    """
    return _write_capped(data, media_root, THUMBNAIL_MAX_WIDTH, "_thumb", 80)


def process_avatar(data: bytes, media_root: str) -> str:
    """Decode, EXIF-strip, and write a single capped WebP avatar; return its relpath.

    Same security posture as every other upload path — the bytes are decoded and
    re-encoded, so nothing a member uploads is served back verbatim.
    """
    relpath, _, _ = _write_capped(data, media_root, AVATAR_MAX_WIDTH, "_avatar", 82)
    return relpath


def unlink_relpath(relpath: str | None, media_root: str) -> None:
    """Remove one file under `media_root`, tolerating one already gone.

    Every media path that lives outside `media_assets` — an avatar, an emoji, a
    link-card thumbnail — is dropped through here when its owning row stops
    pointing at it. A missing file is not an error: the row is the record that
    matters, and refusing to proceed over a stale path would make the thing
    holding it undeletable.
    """
    if not relpath:
        return
    try:
        os.remove(os.path.join(media_root, relpath))
    except OSError:
        pass


def is_animated(data: bytes) -> bool:
    """Whether these bytes hold more than one frame.

    A header read, not a decode — cheap enough to run inline on the upload
    request, which is the whole reason detection and transcoding are split. The
    flag has to be known synchronously; only the frames are worth deferring.
    """
    try:
        img = Image.open(io.BytesIO(data))
    except Exception:  # PIL raises a variety of types on bad input
        return False
    return bool(getattr(img, "is_animated", False)) and getattr(img, "n_frames", 1) > 1


def _decimate(count: int, keep: int) -> list[int]:
    """Indices of `keep` frames spread evenly across `count` of them.

    Spread rather than truncated: a 15s GIF that loses its second half loses the
    punchline, which for this content type is the entire payload. Dropping every
    Nth frame instead costs smoothness and keeps the whole thing.
    """
    if keep >= count:
        return list(range(count))
    step = count / keep
    return sorted({min(count - 1, int(i * step)) for i in range(keep)})


def process_animated(
    data: bytes,
    media_root: str,
    *,
    max_width: int = ANIMATED_MAX_WIDTH,
    pixel_budget: int = ANIMATED_PIXEL_BUDGET,
) -> dict:
    """Re-encode an animation to a bounded WebP. Returns path/width/height/frames/duration_ms.

    **Everything is re-encoded, including sources that are already animated
    WebP.** `process_image` re-encodes every static upload, so nothing a member
    uploads is served back byte-for-byte, and passing a matching format through
    would put a hole in a property the system currently has. Re-encoding is
    genuine sanitisation — crafted chunk structures, polyglots, decoder-specific
    malformations and metadata do not survive a decode/re-encode round trip —
    though it relocates the risk rather than removing it: the server still
    decodes hostile input with Pillow. That trade is one patched, bounded,
    observable server against every phone in the room.

    Raises OversizeAnimationError when fitting the budget would drop the frame
    rate below MIN_ANIMATED_FPS, and InvalidImageError when the bytes will not
    decode. CPU-bound — call via an executor.
    """
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except Exception as exc:  # PIL raises a variety of types on bad input
        raise InvalidImageError("not a valid image") from exc
    if not (getattr(img, "is_animated", False) and getattr(img, "n_frames", 1) > 1):
        raise InvalidImageError("not an animation")

    base_w, base_h = img.size
    scale = min(max_width / base_w, 1.0)  # never upscale
    target = (max(1, round(base_w * scale)), max(1, round(base_h * scale)))

    # Walk once: ImageSequence seeks frame by frame, and convert() yields the
    # composited (disposal-applied) frame for GIF and APNG rather than the raw
    # diff, which is what makes a decimated subset still render correctly.
    frames: list[Image.Image] = []
    durations: list[int] = []
    for frame in ImageSequence.Iterator(img):
        frames.append(frame.convert("RGBA"))
        durations.append(max(1, int(frame.info.get("duration", DEFAULT_FRAME_MS))))

    total_ms = sum(durations)
    per_frame_px = target[0] * target[1]
    allowed = max(1, pixel_budget // per_frame_px)

    if len(frames) > allowed:
        seconds = total_ms / 1000 or 1.0
        if allowed / seconds < MIN_ANIMATED_FPS:
            raise OversizeAnimationError(
                f"{len(frames)} frames over {total_ms}ms will not fit "
                f"{pixel_budget} pixels above {MIN_ANIMATED_FPS}fps"
            )
        keep = _decimate(len(frames), allowed)
        # Each surviving frame absorbs the time of the ones dropped after it, so
        # the animation still runs its original length — it loses smoothness,
        # not content. Any remainder lands on the last frame, so the total is
        # exact rather than drifting a few milliseconds short.
        merged: list[int] = []
        for i, start in enumerate(keep):
            end = keep[i + 1] if i + 1 < len(keep) else len(frames)
            merged.append(sum(durations[start:end]))
        frames = [frames[i] for i in keep]
        durations = merged

    frames = [f.resize(target, Image.Resampling.LANCZOS) for f in frames]
    subdir = _dated_subdir(media_root)
    relpath = f"{subdir}/{uuid.uuid4().hex}_anim.webp"
    frames[0].save(
        os.path.join(media_root, relpath),
        format="WEBP",
        save_all=True,
        append_images=frames[1:],
        duration=durations,
        loop=int(img.info.get("loop", 0)),
        method=4,
        quality=80,
    )
    return {
        "path": relpath,
        "width": target[0],
        "height": target[1],
        "frames": len(frames),
        "duration_ms": sum(durations),
    }
