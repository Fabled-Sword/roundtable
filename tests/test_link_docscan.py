"""Which links in a body still need a card. Pure functions only, no database."""
from roundtable.links.service import MAX_CARDS, append_cards, pending_urls, trim_url


def para(*nodes):
    return {"type": "doc", "content": [{"type": "paragraph", "content": list(nodes)}]}


def text(s, href=None):
    node = {"type": "text", "text": s}
    if href:
        node["marks"] = [{"type": "link", "attrs": {"href": href}}]
    return node


class Row:
    """Stand-in for a LinkUnwrapCache row."""

    def __init__(self, url="https://q.example/a", failed=False, title="T", thumb="x/y.jpg"):
        self.original_url = url
        self.failed = failed
        self.og_title = title
        self.og_site_name = None
        self.og_description = "D"
        self.thumbnail_path = thumb
        self.cleaned_url = url


# --- what needs a card -----------------------------------------------------


def test_finds_bare_and_linked_urls():
    doc = para(text("look at https://a.example/x and "), text("this", href="https://b.example/y"))
    assert pending_urls(doc) == ["https://a.example/x", "https://b.example/y"]


def test_skips_a_url_that_already_has_a_card():
    # The author's own card — including their decision to keep it — is never
    # second-guessed, which is what makes deleting an unwanted preview stick.
    doc = para(text("see https://a.example/x"))
    doc["content"].append({"type": "linkCard", "attrs": {"url": "https://a.example/x"}})
    assert pending_urls(doc) == []


def test_deduplicates_and_ignores_non_http_schemes():
    doc = para(text("https://q.example a https://q.example b ftp://n.example c mailto:x@y.z"))
    assert pending_urls(doc) == ["https://q.example"]


def test_trailing_sentence_punctuation_is_not_part_of_the_url():
    assert trim_url("https://x.example/y.") == "https://x.example/y"
    assert trim_url(" https://x.example/z) ") == "https://x.example/z"
    assert pending_urls(para(text("read https://x.example/y, then go"))) == ["https://x.example/y"]


def test_caps_how_many_links_one_body_unfurls():
    doc = para(text(" ".join(f"https://s{i}.example" for i in range(MAX_CARDS + 5))))
    assert len(pending_urls(doc)) == MAX_CARDS


def test_walks_nested_content():
    doc = {
        "type": "doc",
        "content": [
            {
                "type": "blockquote",
                "content": [{"type": "paragraph", "content": [text("https://deep.example/x")]}],
            }
        ],
    }
    assert pending_urls(doc) == ["https://deep.example/x"]


# --- turning resolved links into cards -------------------------------------


def test_appends_a_card_per_resolved_link():
    doc = {"type": "doc", "content": []}
    out = append_cards(doc, [Row()])
    assert len(out["content"]) == 1
    attrs = out["content"][0]["attrs"]
    assert attrs["url"] == "https://q.example/a"
    assert attrs["thumbnailUrl"] == "/media/x/y.jpg"


def test_a_failed_resolve_leaves_the_link_as_text():
    assert append_cards({"type": "doc", "content": []}, [Row(failed=True)])["content"] == []


def test_returns_the_doc_unchanged_when_nothing_resolved():
    doc = {"type": "doc", "content": []}
    # Identity, not equality: the backfill uses `is` to skip a pointless
    # re-render and commit when every link failed to resolve.
    assert append_cards(doc, []) is doc
    assert append_cards(doc, [Row(failed=True)]) is doc


def test_existing_content_is_preserved_and_cards_go_last():
    doc = para(text("words"))
    out = append_cards(doc, [Row()])
    assert out["content"][0]["type"] == "paragraph"
    assert out["content"][-1]["type"] == "linkCard"


def test_missing_thumbnail_yields_null_rather_than_a_broken_path():
    out = append_cards({"type": "doc", "content": []}, [Row(thumb=None)])
    assert out["content"][0]["attrs"]["thumbnailUrl"] is None
