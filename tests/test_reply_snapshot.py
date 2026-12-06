"""The quoted line above a reply is built by stripping tags from the stored
body_html — which is ESCAPED. Stripping tags alone left the entities behind, so
a reply to "I'm posting content" quoted it as "I&#x27;m posting content" on
screen. Pinned because the excerpt is plain text at every call site: the fix is
to decode, and decoding is only safe as long as that stays true.
"""
import uuid
from datetime import datetime, timezone

from roundtable.chat.serialize import reply_snapshot
from roundtable.models.chat import Message


def _message(body_html: str, deleted: bool = False) -> Message:
    return Message(
        id=uuid.uuid4(),
        room_id=uuid.uuid4(),
        author_id=uuid.uuid4(),
        body_json={"type": "doc", "content": []},
        body_html=body_html,
        created_at=datetime.now(timezone.utc),
        deleted_at=datetime.now(timezone.utc) if deleted else None,
    )


def test_entities_are_decoded_not_shown_raw():
    snap = reply_snapshot(_message("<p>I&#x27;m posting content</p>"), None)
    assert snap["excerpt"] == "I'm posting content"


def test_ampersands_and_quotes_survive_the_round_trip():
    snap = reply_snapshot(_message("<p>Tom &amp; Jerry said &quot;hi&quot;</p>"), None)
    assert snap["excerpt"] == 'Tom & Jerry said "hi"'


def test_markup_in_the_original_becomes_literal_text():
    # An escaped tag decodes to visible characters, not to markup — the excerpt
    # is interpolated as text, so this is what the reader should see.
    snap = reply_snapshot(_message("<p>&lt;script&gt;alert(1)&lt;/script&gt;</p>"), None)
    assert snap["excerpt"] == "<script>alert(1)</script>"


def test_tags_are_stripped_and_whitespace_collapsed():
    snap = reply_snapshot(_message("<p>one</p>\n<p>two   three</p>"), None)
    assert snap["excerpt"] == "one two three"


def test_a_deleted_parent_degrades_to_a_note():
    snap = reply_snapshot(_message("<p>gone</p>", deleted=True), None)
    assert snap["excerpt"] == "deleted message"
    assert snap["deleted"] is True


def test_no_parent_is_no_snapshot():
    assert reply_snapshot(None, None) is None


def test_a_spoiler_does_not_leak_into_the_quoted_line():
    """The excerpt above a reply is one of the places nobody chose to look, so
    covered text must not arrive there uncovered — stripping tags alone would
    have handed over exactly the words the author hid."""
    snap = reply_snapshot(
        _message('<p>the twist: <span class="spoiler" role="button" tabindex="0">she dies</span></p>'),
        None,
    )
    assert "she dies" not in snap["excerpt"]
    assert snap["excerpt"] == "the twist: spoiler"
