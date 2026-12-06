"""Accepting an audio clip.

Unlike an image, nothing is re-encoded. A soundboard clip is played back as it
was uploaded, so the pipeline is validate-and-store: transcoding would need
ffmpeg in the request path, and there is nothing to gain from it — no responsive
renditions, no metadata to strip that matters, no format the browser and the
Android player don't both handle.

**The declared content type is never trusted.** The file is parsed, and the
parse is what decides whether it is audio at all — a `.mp3` that is really a
zip, or an image renamed, fails here rather than at play time.
"""
import io
import os
import uuid
from datetime import datetime, timezone

import mutagen

# Formats both a browser and Android's player handle without help. Keyed by the
# extension we store under; the value is what we serve it as.
AUDIO_MIME = {
    "mp3": "audio/mpeg",
    "ogg": "audio/ogg",
    "opus": "audio/ogg",
    "m4a": "audio/mp4",
    "aac": "audio/aac",
    "flac": "audio/flac",
    "wav": "audio/wav",
}

# A soundboard clip, not a podcast. Long enough for a laugh, a sting, or a
# catchphrase; short enough that nobody can hold a channel hostage with it.
MAX_SECONDS = 30
# Well under the global upload cap, because 30 seconds of anything sane is far
# less than this. It exists to stop a pathological encode getting through on
# duration alone.
MAX_BYTES = 8 * 1024 * 1024

# mutagen names the format on the parsed object's class; map those to our
# extensions. Anything absent is a format we are not willing to serve.
_FORMATS = {
    "MP3": "mp3",
    "EasyMP3": "mp3",
    "OggVorbis": "ogg",
    "OggOpus": "opus",
    "MP4": "m4a",
    "EasyMP4": "m4a",
    "AAC": "aac",
    "ADTS": "aac",
    "FLAC": "flac",
    "WAVE": "wav",
}


class InvalidAudioError(ValueError):
    """The bytes are not audio we are willing to accept, or are too long."""


def process_audio(data: bytes, media_root: str) -> dict:
    """Validate [data] as an audio clip and store it verbatim.

    Returns the relative path, duration and mime for the `MediaAsset` row. The
    file keeps its original bytes: the only thing this decides is whether we
    are willing to hold it.
    """
    if len(data) > MAX_BYTES:
        raise InvalidAudioError("audio file too large")

    parsed = _parse(data)
    extension = _extension(parsed)
    duration = getattr(parsed.info, "length", None)
    if duration is None:
        raise InvalidAudioError("could not read the clip's length")
    if duration > MAX_SECONDS:
        raise InvalidAudioError("audio clip too long")

    subdir = datetime.now(timezone.utc).strftime("%Y/%m")
    os.makedirs(os.path.join(media_root, subdir), exist_ok=True)
    relpath = f"{subdir}/{uuid.uuid4().hex}.{extension}"
    with open(os.path.join(media_root, relpath), "wb") as handle:
        handle.write(data)

    return {
        "relpath": relpath,
        "duration_ms": int(duration * 1000),
        "mime": AUDIO_MIME[extension],
        "byte_size": len(data),
    }


def _parse(data: bytes):
    """mutagen, or a refusal. It sniffs the header rather than believing a
    filename, which is exactly the check worth having here."""
    try:
        parsed = mutagen.File(io.BytesIO(data))
    except Exception as exc:  # mutagen raises a variety of types on bad input
        raise InvalidAudioError("not a readable audio file") from exc
    if parsed is None or parsed.info is None:
        raise InvalidAudioError("not a readable audio file")
    return parsed


def _extension(parsed) -> str:
    name = type(parsed).__name__
    extension = _FORMATS.get(name)
    if extension is None:
        raise InvalidAudioError(f"unsupported audio format: {name}")
    return extension
