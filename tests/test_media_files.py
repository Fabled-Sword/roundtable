"""What an instance is willing to carry, and what it refuses outright.

The safety of an attachment is in how it is SERVED, not in what it is believed
to be (see media/files.py). These tests cover the half that is a pure decision:
which names are accepted, which are refused whatever the operator says, and what
a stored file is called on disk.
"""
import pytest

from roundtable.media.files import (
    BLOCKED_EXTENSIONS,
    DEFAULT_EXTENSIONS,
    InvalidFileError,
    extension_of,
    parse_extensions,
    process_file,
    safe_filename,
)


def _allowed():
    return parse_extensions(None)


def test_a_blank_setting_means_the_default_not_nothing():
    """An empty setting is "unset". Reading it as "accept nothing" would turn a
    stray save into a feature that silently stopped working."""
    assert parse_extensions(None) == parse_extensions(DEFAULT_EXTENSIONS)
    assert parse_extensions("   ") == parse_extensions(DEFAULT_EXTENSIONS)


def test_an_operators_list_is_taken_however_they_wrote_it():
    assert parse_extensions(" PDF, .zip ,txt ") == {"pdf", "zip", "txt"}


def test_extension_is_the_last_dot_segment_lowercased():
    assert extension_of("Notes.FINAL.PDF") == "pdf"
    assert extension_of("no-extension") == ""


def test_a_filename_is_metadata_not_a_path():
    # It ends up in a Content-Disposition header and in both clients' UI.
    assert safe_filename("../../etc/passwd") == "passwd"
    assert safe_filename("evil\\..\\name.txt") == "name.txt"
    assert safe_filename('quote".txt') == "quote.txt"
    assert safe_filename("") == "file"


def test_a_long_name_is_trimmed_rather_than_refused():
    """Nobody should lose an upload over a verbose name."""
    kept = safe_filename("a" * 500 + ".txt")
    assert len(kept) <= 200


def test_an_allowed_file_is_stored_under_a_name_we_chose(tmp_path):
    stored = process_file(
        b"hello", "notes.txt", str(tmp_path), allowed=_allowed(), max_bytes=1024
    )
    # `.bin`, always: the stored name must never be able to tell a static
    # handler — ours or a proxy's — to serve this as anything.
    assert stored["relpath"].endswith(".bin")
    assert "notes" not in stored["relpath"]
    assert stored["filename"] == "notes.txt"
    assert stored["mime"] == "application/octet-stream"
    assert (tmp_path / stored["relpath"]).read_bytes() == b"hello"


def test_an_executable_is_refused_even_if_the_operator_allowed_it(tmp_path):
    """The one list that isn't the operator's. A community should not be a
    convenient way to hand somebody a runnable file."""
    with pytest.raises(InvalidFileError):
        process_file(
            b"MZ", "installer.exe", str(tmp_path),
            allowed=parse_extensions("exe,txt"), max_bytes=1024,
        )


def test_every_blocked_extension_is_refused(tmp_path):
    for ext in sorted(BLOCKED_EXTENSIONS):
        with pytest.raises(InvalidFileError):
            process_file(
                b"x", f"thing.{ext}", str(tmp_path),
                allowed=parse_extensions(ext), max_bytes=1024,
            )


def test_an_extension_this_instance_does_not_carry_is_refused(tmp_path):
    with pytest.raises(InvalidFileError):
        process_file(
            b"x", "clip.mkv", str(tmp_path), allowed=parse_extensions("pdf"), max_bytes=1024
        )


def test_a_file_with_no_extension_is_refused(tmp_path):
    with pytest.raises(InvalidFileError):
        process_file(b"x", "README", str(tmp_path), allowed=_allowed(), max_bytes=1024)


def test_the_cap_is_enforced_before_anything_is_written(tmp_path):
    with pytest.raises(InvalidFileError):
        process_file(b"x" * 100, "big.txt", str(tmp_path), allowed=_allowed(), max_bytes=10)
    assert list(tmp_path.rglob("*.bin")) == []


def test_a_renamed_executable_gets_through_the_allowlist(tmp_path):
    """Stated as a test because it is the honest limit of the feature: the
    allowlist is community policy, not a scanner. The bytes are never executed
    or rendered — they are served as an attachment with a type we choose — and
    that, not the name, is what makes this safe."""
    stored = process_file(
        b"MZ...", "totally-a-document.pdf", str(tmp_path), allowed=_allowed(), max_bytes=1024
    )
    assert stored["filename"] == "totally-a-document.pdf"
