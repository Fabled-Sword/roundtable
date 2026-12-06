"""Emoji transcode: normalize any uploaded image (incl. animated GIF/APNG/WebP)
to a small WebP — animated stays animated. Separate from process_image, which
flattens to a single static frame and targets full-width renditions."""
import io
import os
import uuid

from PIL import Image, ImageSequence

from roundtable.media.images import InvalidImageError, _dated_subdir

# Reaction emoji render tiny; cap the longest edge and bound the frame count so a
# pathological GIF can't blow up the output.
EMOJI_MAX = 128
MAX_FRAMES = 60


def process_emoji(data: bytes, media_root: str) -> dict:
    """Decode + downscale to <=128px and write a WebP (animated if the source is).

    Returns {"image_path", "animated"}. CPU-bound — call via an executor.
    """
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except Exception as exc:  # PIL raises a variety of types on bad input
        raise InvalidImageError("not a valid image") from exc

    base_w, base_h = img.size
    scale = min(EMOJI_MAX / base_w, EMOJI_MAX / base_h, 1.0)
    target = (max(1, round(base_w * scale)), max(1, round(base_h * scale)))
    animated = bool(getattr(img, "is_animated", False)) and getattr(img, "n_frames", 1) > 1

    subdir = _dated_subdir(media_root)
    relpath = f"{subdir}/emoji_{uuid.uuid4().hex}.webp"
    abspath = os.path.join(media_root, relpath)

    if animated:
        frames: list[Image.Image] = []
        durations: list[int] = []
        # ImageSequence seeks frame-by-frame; convert() yields the composited
        # (disposal-applied) full frame for GIF/APNG.
        for i, frame in enumerate(ImageSequence.Iterator(img)):
            if i >= MAX_FRAMES:
                break
            frames.append(frame.convert("RGBA").resize(target, Image.Resampling.LANCZOS))
            durations.append(int(frame.info.get("duration", 100)))
        frames[0].save(
            abspath,
            format="WEBP",
            save_all=True,
            append_images=frames[1:],
            duration=durations,
            loop=int(img.info.get("loop", 0)),
            method=4,
            quality=80,
        )
        return {"image_path": relpath, "animated": True}

    frame = img.convert("RGBA").resize(target, Image.Resampling.LANCZOS)
    frame.save(abspath, format="WEBP", method=4, quality=80)
    return {"image_path": relpath, "animated": False}
