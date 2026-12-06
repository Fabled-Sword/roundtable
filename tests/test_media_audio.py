"""What the server is willing to accept as an audio clip.

The interesting cases are all refusals. A clip is stored verbatim and served
back, so anything that gets past validation is something the browser and the
Android player are then obliged to cope with — and a file that lies about what
it is would be discovered at play time, on someone else's device.
"""
import pytest

from roundtable.media import audio


def test_a_clip_is_not_a_podcast():
    # The cap exists so nobody can hold a channel hostage with a soundboard.
    assert audio.MAX_SECONDS == 30


def test_every_accepted_format_has_a_mime_to_serve_it_as():
    # The map is what a stored clip is served with. A format we can parse but
    # can't name would be stored and then handed back as the wrong type.
    for extension in set(audio._FORMATS.values()):
        assert extension in audio.AUDIO_MIME, f"{extension} parses but has no mime"


def test_opus_and_ogg_share_a_mime_but_not_an_extension():
    # Both are Ogg containers; keeping the extensions apart is what lets a
    # player pick the right decoder without sniffing.
    assert audio.AUDIO_MIME["opus"] == audio.AUDIO_MIME["ogg"]


def test_oversized_bytes_are_refused_before_parsing(tmp_path):
    # Refused on length alone, so a pathological file never reaches the parser.
    with pytest.raises(audio.InvalidAudioError):
        audio.process_audio(b"\x00" * (audio.MAX_BYTES + 1), str(tmp_path))


def test_a_file_that_is_not_audio_is_refused(tmp_path):
    # The declared content type is never consulted — this is the check that
    # makes a renamed zip or an image fail here rather than at play time.
    with pytest.raises(audio.InvalidAudioError):
        audio.process_audio(b"not audio, whatever the filename said", str(tmp_path))


def test_an_empty_upload_is_refused(tmp_path):
    with pytest.raises(audio.InvalidAudioError):
        audio.process_audio(b"", str(tmp_path))


def test_nothing_is_written_when_the_bytes_are_refused(tmp_path):
    # A rejected upload must not leave a file behind: orphan collection works
    # from rows, so a file with no row is invisible litter.
    with pytest.raises(audio.InvalidAudioError):
        audio.process_audio(b"still not audio", str(tmp_path))
    assert list(tmp_path.rglob("*")) == []


def test_a_wav_round_trips(tmp_path):
    # The one format that can be built by hand without an encoder, so it is the
    # one case that exercises the whole path: parse, measure, store.
    clip = audio.process_audio(_silent_wav(seconds=1), str(tmp_path))
    assert clip["mime"] == "audio/wav"
    assert 900 <= clip["duration_ms"] <= 1100
    assert (tmp_path / clip["relpath"]).exists()
    assert clip["relpath"].endswith(".wav")


def test_a_long_clip_is_refused(tmp_path):
    with pytest.raises(audio.InvalidAudioError):
        audio.process_audio(_silent_wav(seconds=audio.MAX_SECONDS + 5), str(tmp_path))


def _silent_wav(seconds: int, rate: int = 8000) -> bytes:
    """A minimal RIFF/WAVE file — 8-bit mono silence, built by hand so the test
    needs no encoder and no fixture on disk."""
    import struct

    frames = rate * seconds
    data = b"\x80" * frames
    header = (
        b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVE"
        + b"fmt " + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate, 1, 8)
        + b"data" + struct.pack("<I", len(data))
    )
    return header + data
