import re

from roundtable.auth.handles import generate_handle

VALID_RE = re.compile(r"^[a-z0-9_\-]+$")


def test_simple_ascii_name_is_bare_slug_when_free():
    result = generate_handle("Brandon")
    assert result == "brandon"  # no suffix when the handle is available


def test_unicode_name_transliterates():
    result = generate_handle("Zoé Söder")
    assert result == "zoe-soder"
    assert VALID_RE.match(result)


def test_all_symbols_falls_back_to_random():
    result = generate_handle("!!!")
    assert len(result) == 12
    assert VALID_RE.match(result)


def test_long_name_truncated_to_20():
    result = generate_handle("A" * 100)
    assert result == "a" * 20  # slug capped at 20, no suffix when free


def test_suffix_added_only_on_collision():
    # Bare slug taken → fall back to <slug>-<random>, skipping taken suffixes.
    seen = {"alice", "alice-aaaa", "alice-bbbb"}
    result = generate_handle("Alice", is_taken=lambda v: v in seen)
    assert result not in seen
    assert result.startswith("alice-")
    assert len(result) == len("alice-") + 4
    assert VALID_RE.match(result)
