"""Shared request-body validation for rich-text (TipTap) content.

Posts, comments, and chat messages all accept the same `body_json` shape — a
TipTap document under a soft byte cap — and rejected it the same way in
near-identical inline checks. This centralises that gate.
"""
import json

from quart import jsonify

# TipTap doc serialized to JSON must stay under this (soft limit, spec). Shared by
# every rich-text surface.
MAX_BODY_BYTES = 50 * 1024

# Node types that count as content on their own, without any text: an inline
# image IS the message, a link card carries its URL in attrs, a mention renders
# its label from attrs rather than a text child, an attached file is the whole
# point of the message that carries it, and a rule draws a divider.
# Everything else (paragraphs, hardBreaks, lists…) is structure and only counts
# through the text it contains. The test is "does it render something", not
# "does it say something" — an empty code block draws a blank box and is
# deliberately absent.
#
# **Adding a node type that renders on its own means adding it here.** Both
# `fileAttachment` and `roleMention` were missed when they landed, and the
# symptom is the same each time and easy to misread: sending a file with no
# caption, or a message that is only `@moderators`, came back "empty_body". The
# body was not empty — this list was.
_CONTENT_NODE_TYPES = {
    "image",
    "linkCard",
    "mention",
    "roleMention",
    "fileAttachment",
    "horizontalRule",
    # A forwarded message IS the message that carries it, more often than not —
    # you relay somebody's words and add nothing. Third time this list has been
    # the reason a send came back "empty_body"; see the note above.
    "forwardedMessage",
}


def doc_has_content(node) -> bool:
    """Whether a TipTap node (or the doc itself) renders to anything visible:
    a content-bearing node, or any non-whitespace text, anywhere in the tree."""
    if not isinstance(node, dict):
        return False
    if node.get("type") in _CONTENT_NODE_TYPES:
        return True
    text = node.get("text")
    if isinstance(text, str) and text.strip():
        return True
    children = node.get("content")
    return isinstance(children, list) and any(doc_has_content(c) for c in children)


def validate_doc_body(payload, max_bytes: int = MAX_BODY_BYTES):
    """Pull `body_json` from a request payload and validate it's a TipTap doc within
    the size cap. Returns `(body_json, None)` on success, or `(None, (response,
    status))` mirroring require_capability's tuple convention so callers do
    `body_json, err = validate_doc_body(payload); if err: return err`."""
    body_json = payload.get("body_json")
    if not isinstance(body_json, dict) or body_json.get("type") != "doc":
        return None, (jsonify({"error": "invalid_body"}), 400)
    if len(json.dumps(body_json)) > max_bytes:
        return None, (jsonify({"error": "body_too_large"}), 413)
    # A structurally valid doc can still be visibly nothing — one empty
    # paragraph is what a composer submits when its guard slips. Nothing that
    # renders blank gets stored.
    if not doc_has_content(body_json):
        return None, (jsonify({"error": "empty_body"}), 400)
    return body_json, None
