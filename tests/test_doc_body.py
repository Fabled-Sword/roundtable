"""Pin the emptiness rule for rich-text bodies: nothing that renders blank gets
stored. Pure-function tests only (doc_has_content); the route-level rejection
just wraps this."""
from roundtable.content.bodies import doc_has_content


def test_empty_doc_has_no_content():
    assert doc_has_content({"type": "doc", "content": []}) is False


def test_single_empty_paragraph_is_empty():
    # What a composer submits when its client-side guard slips.
    assert doc_has_content({"type": "doc", "content": [{"type": "paragraph"}]}) is False


def test_whitespace_only_text_is_empty():
    doc = {
        "type": "doc",
        "content": [{"type": "paragraph", "content": [{"type": "text", "text": "   \n\t"}]}],
    }
    assert doc_has_content(doc) is False


def test_plain_text_counts():
    doc = {
        "type": "doc",
        "content": [{"type": "paragraph", "content": [{"type": "text", "text": "hi"}]}],
    }
    assert doc_has_content(doc) is True


def test_image_only_counts():
    # An inline image IS the message — no text required.
    doc = {
        "type": "doc",
        "content": [{"type": "paragraph", "content": [{"type": "image", "attrs": {"mediaId": "m1"}}]}],
    }
    assert doc_has_content(doc) is True


def test_mention_only_counts():
    # Mentions render their label from attrs, not a text child.
    doc = {
        "type": "doc",
        "content": [{"type": "paragraph", "content": [{"type": "mention", "attrs": {"id": "u1"}}]}],
    }
    assert doc_has_content(doc) is True


def test_link_card_only_counts():
    doc = {
        "type": "doc",
        "content": [{"type": "linkCard", "attrs": {"url": "https://example.com"}}],
    }
    assert doc_has_content(doc) is True


def test_file_attachment_only_counts():
    """A file with no caption is exactly what both composers send when someone
    picks a document and hits send. This was missed when attachments landed, and
    the symptom was a confusing "empty_body" on a message that plainly had
    something in it."""
    doc = {
        "type": "doc",
        "content": [
            {"type": "paragraph"},
            {"type": "fileAttachment", "attrs": {"mediaId": "a1"}},
        ],
    }
    assert doc_has_content(doc) is True


def test_role_mention_only_counts():
    """"@moderators" on its own is a whole message — usually the most urgent
    kind."""
    doc = {
        "type": "doc",
        "content": [
            {"type": "paragraph", "content": [{"type": "roleMention", "attrs": {"id": "r1"}}]},
        ],
    }
    assert doc_has_content(doc) is True


def test_horizontal_rule_only_counts():
    # It draws a divider — the test is "does it render something", not "does it
    # say something".
    assert doc_has_content({"type": "doc", "content": [{"type": "horizontalRule"}]}) is True


def test_image_survives_a_leading_empty_paragraph():
    # Exactly what the Android composer sends for a picture with no caption:
    # one empty paragraph from the blank text, then the image node.
    doc = {
        "type": "doc",
        "content": [
            {"type": "paragraph"},
            {"type": "image", "attrs": {"mediaId": "m1"}},
        ],
    }
    assert doc_has_content(doc) is True


def test_non_dict_is_empty():
    assert doc_has_content(None) is False
    assert doc_has_content("doc") is False
