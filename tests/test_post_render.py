"""Light pure-function tests for the TipTap → HTML renderer."""
from roundtable.posts.render import collect_media_and_cards, collect_mentions, render_html

EMPTY = {"mentions": {}, "media": {}, "cards": {}}


def _doc(*content):
    return {"type": "doc", "content": list(content)}


def test_renders_paragraph_with_marks_and_escapes():
    doc = _doc({
        "type": "paragraph",
        "content": [
            {"type": "text", "text": "hi <script>", "marks": [{"type": "bold"}]},
        ],
    })
    html = render_html(doc, **EMPTY)
    assert html == "<p><strong>hi &lt;script&gt;</strong></p>"


def test_link_mark_drops_unsafe_scheme():
    doc = _doc({
        "type": "paragraph",
        "content": [
            {"type": "text", "text": "x", "marks": [{"type": "link", "attrs": {"href": "javascript:alert(1)"}}]},
        ],
    })
    html = render_html(doc, **EMPTY)
    # javascript: scheme is dropped — the text survives without an anchor.
    assert "<a" not in html
    assert "javascript" not in html


def test_mention_links_when_valid_else_plaintext():
    doc = _doc({
        "type": "paragraph",
        "content": [
            {"type": "mention", "attrs": {"id": "u1", "label": "alice"}},
            {"type": "text", "text": " and "},
            {"type": "mention", "attrs": {"id": "ghost", "label": "nobody"}},
        ],
    })
    html = render_html(doc, mentions={"u1": {"handle": "alice-a1b2"}}, media={}, cards={})
    assert 'href="/u/alice-a1b2"' in html
    assert "@alice" in html
    assert "@nobody" in html  # unknown user → plain text
    assert html.count("<a") == 1  # only the valid mention is a link


def test_hashtags_become_tag_links():
    doc = _doc({
        "type": "paragraph",
        "content": [{"type": "text", "text": "love #Music and #cool-find here"}],
    })
    html = render_html(doc, **EMPTY)
    # Linked, lower-cased slug in the href; original case preserved in the label.
    assert '<a class="hashtag" href="/?tag=music">#Music</a>' in html
    assert '<a class="hashtag" href="/?tag=cool-find">#cool-find</a>' in html


def test_hashtags_not_linkified_in_code_or_mid_word():
    doc = _doc(
        {"type": "paragraph", "content": [
            {"type": "text", "text": "#nope", "marks": [{"type": "code"}]},
        ]},
        {"type": "paragraph", "content": [{"type": "text", "text": "color #abc123 c#sharp"}]},
    )
    html = render_html(doc, **EMPTY)
    assert 'class="hashtag"' in html  # the #abc123 in plain text links
    assert "href=\"/?tag=nope\"" not in html  # inside inline code: untouched
    assert "c#sharp" in html and 'tag=sharp' not in html  # mid-word # is not a tag


def test_apostrophe_entity_not_mistaken_for_hashtag():
    # html.escape turns ' into &#x27; — the linkifier must not match that '#'.
    doc = _doc({"type": "paragraph", "content": [{"type": "text", "text": "it's fine"}]})
    html = render_html(doc, **EMPTY)
    assert "&#x27;" in html and 'class="hashtag"' not in html


def test_image_requires_media_path():
    doc = _doc({"type": "image", "attrs": {"src": "https://evil/x.png", "alt": "a"}})
    assert render_html(doc, **EMPTY) == ""  # non-/media src is rejected


def test_collect_references_walks_tree():
    doc = _doc(
        {"type": "paragraph", "content": [{"type": "mention", "attrs": {"id": "u1"}}]},
        {"type": "image", "attrs": {"mediaId": "m1"}},
        {"type": "linkCard", "attrs": {"url": "https://example.com"}},
    )
    assert collect_mentions(doc) == {"u1"}
    refs = collect_media_and_cards(doc)
    assert [r["kind"] for r in refs] == ["image", "card"]


def test_spoiler_mark_wraps_the_run_in_a_revealable_span():
    doc = _doc({
        "type": "paragraph",
        "content": [
            {"type": "text", "text": "she dies", "marks": [{"type": "spoiler"}]},
        ],
    })
    html = render_html(doc, **EMPTY)
    assert html == '<p><span class="spoiler" role="button" tabindex="0">she dies</span></p>'


def test_spoiler_sits_outside_the_marks_it_covers():
    # A cover has to be OUTERMOST or the blur lands inside the bold and leaves
    # the words legible around it. Order in the marks list must not matter.
    doc = _doc({
        "type": "paragraph",
        "content": [
            {"type": "text", "text": "she dies", "marks": [{"type": "spoiler"}, {"type": "bold"}]},
        ],
    })
    html = render_html(doc, **EMPTY)
    assert html == '<p><span class="spoiler" role="button" tabindex="0"><strong>she dies</strong></span></p>'


def test_a_covered_image_carries_the_same_class_as_covered_text():
    doc = _doc({
        "type": "image",
        "attrs": {"src": "/media/x.webp", "alt": "", "spoiler": True},
    })
    html = render_html(doc, **EMPTY)
    assert 'class="spoiler"' in html
    assert 'role="button"' in html


def test_an_ordinary_image_is_not_covered():
    doc = _doc({"type": "image", "attrs": {"src": "/media/x.webp", "alt": ""}})
    assert "spoiler" not in render_html(doc, **EMPTY)


def test_an_image_carries_the_size_to_draw_and_the_size_to_open():
    """The transcript caps how tall a picture renders, so it should fetch the
    rendition it will actually draw. `data-full` is what the viewer opens, and
    is the only place full resolution is paid for."""
    doc = _doc({"type": "image", "attrs": {"mediaId": "m1", "alt": "a photo"}})
    media = {"m1": {"src": "/media/2026/08/ab_800.webp", "full": "/media/2026/08/ab_1600.webp"}}
    html = render_html(doc, mentions={}, media=media, cards={})
    assert 'src="/media/2026/08/ab_800.webp"' in html
    assert 'data-full="/media/2026/08/ab_1600.webp"' in html


def test_one_rendition_writes_no_second_size():
    """A source too small to have two renditions, or an asset from before this
    existed. `src` IS the full picture then, and an attribute repeating it would
    say nothing — both clients fall through to src."""
    doc = _doc({"type": "image", "attrs": {"mediaId": "m1"}})
    media = {"m1": {"src": "/media/cd_640.webp", "full": "/media/cd_640.webp"}}
    assert "data-full" not in render_html(doc, mentions={}, media=media, cards={})


def test_a_full_size_pointing_off_server_is_dropped():
    """Same guard as `src`, and for the same reason: the viewer turns this into
    an image source, so a body must not be able to aim it at another host. It is
    server-built today; the check is what keeps that true."""
    doc = _doc({"type": "image", "attrs": {"mediaId": "m1"}})
    media = {"m1": {"src": "/media/ok_800.webp", "full": "https://elsewhere.example/big.gif"}}
    html = render_html(doc, mentions={}, media=media, cards={})
    assert 'src="/media/ok_800.webp"' in html
    assert "elsewhere.example" not in html


def _linked(href: str) -> str:
    return render_html(
        _doc({
            "type": "paragraph",
            "content": [
                {"type": "text", "text": "look", "marks": [{"type": "link", "attrs": {"href": href}}]},
            ],
        }),
        **EMPTY,
    )


def test_a_bare_link_is_stripped_of_trackers_like_a_card_is():
    """The gap that made a visible claim false.

    A link CARD has always pointed at the cleaned URL and says so on its face —
    "✓ Tracking parameters removed". The bare link in the sentence beside it did
    not, and pasting a URL produces BOTH, so the pill was describing one of the
    two links on screen while the other carried the tracker straight through to
    whoever clicked it.
    """
    html = _linked("https://www.youtube.com/watch?v=abc&si=TRACKER&utm_source=news")

    assert "si=TRACKER" not in html
    assert "utm_source" not in html
    # The link still works: stripping is surgery on the tracking params, not on
    # the URL. Losing `v=abc` would break the thing somebody was sharing.
    assert "v=abc" in html


def test_stripping_happens_at_render_so_a_stored_body_is_cleaned_too():
    """Deliberately not done at compose time.

    Bodies are persisted. Cleaning on the way in would leave every link posted
    before this shipped carrying its tracker forever, and would miss any route
    into a body that does not go through the composer.
    """
    assert "fbclid" not in _linked("https://example.com/a?fbclid=123")


def test_a_link_with_nothing_to_strip_is_left_exactly_alone():
    html = _linked("https://example.com/a?q=hello&page=2")

    assert 'href="https://example.com/a?q=hello&amp;page=2"' in html


def test_a_mailto_is_not_put_through_url_surgery():
    """The scheme allowlist admits mailto, and query-param stripping is not what
    that function is for — an address is not a tracked link."""
    assert 'href="mailto:someone@example.com"' in _linked("mailto:someone@example.com")
