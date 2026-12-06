"""Server-authoritative TipTap → HTML renderer for posts and comments.

This is *generate-safe*, not sanitize-after: we walk a known ProseMirror/TipTap
JSON schema and emit only whitelisted tags with all text and attributes
HTML-escaped. Untrusted HTML (e.g. oEmbed embed_html) is never inlined here —
link cards render a click-to-load placeholder. So the output needs no separate
HTML sanitizer pass. The composer (web + mobile) must conform to this vocabulary.
"""
import html as _html
import re
from urllib.parse import quote, urlsplit

from roundtable.links.clearurls import clean_url

# inline mark type -> wrapping tag
INLINE_MARK_TAGS = {"bold": "strong", "italic": "em", "strike": "s", "code": "code"}
# block container node type -> tag (children rendered inside)
BLOCK_TAGS = {
    "paragraph": "p",
    "blockquote": "blockquote",
    "bulletList": "ul",
    "orderedList": "ol",
    "listItem": "li",
}
ALLOWED_LINK_SCHEMES = ("http://", "https://", "mailto:")
# A link's preview image must be at least this big (source pixels) to earn the
# hero (big-image) card; smaller previews stay compact. ~16:9 at 400px wide.
HERO_MIN_WIDTH = 400
HERO_MIN_HEIGHT = 225
_LINK_REL = 'rel="noopener noreferrer nofollow" target="_blank"'


def _esc(text: str) -> str:
    return _html.escape(text or "", quote=True)


# Inline #hashtags → tag-filter links. Runs over already-escaped text, so the
# lookbehind also excludes `&` to avoid matching the `#` inside numeric HTML
# entities (e.g. the &#x27; that escaping produces for an apostrophe).
_HASHTAG_RE = re.compile(r"(?<![\w&])#(\w[\w-]{0,63})", re.UNICODE)


def _linkify_hashtags(escaped: str) -> str:
    def repl(m: "re.Match[str]") -> str:
        word = m.group(1)
        slug = quote(word.lower(), safe="")
        return f'<a class="hashtag" href="/?tag={slug}">#{word}</a>'

    return _HASHTAG_RE.sub(repl, escaped)


def _safe_href(href: str) -> str | None:
    """Return an escaped, tracker-stripped href if its scheme is allowed.

    The stripping was missing here, and its absence made a visible claim false.
    A link CARD has always pointed at `cleaned_url` and says so on its face —
    "✓ Tracking parameters removed". The bare link in the sentence beside it did
    not: it carried whatever `?utm_source=…&fbclid=…` was pasted, straight
    through to the reader. Somebody pasting a URL gets both, so the pill was
    describing one of the two links on screen.

    Done at render rather than at compose so it covers every route a link can
    take into a body — typed, pasted, autolinked, edited in later — and so a
    body already stored with a tracker in it is cleaned the next time it is
    rendered. `clean_url` is pure and does no network (links/clearurls.py).

    Only http(s) is passed through it: the allowlist also admits `mailto:`, and
    query-param surgery on an address is not what that function is for.
    """
    h = (href or "").strip()
    if not h.lower().startswith(ALLOWED_LINK_SCHEMES):
        return None
    if h.lower().startswith(("http://", "https://")):
        h = clean_url(h)
    return _esc(h)


def _host_label(url: str) -> str:
    """Bare display host for a link card (drops a leading www.), or ''."""
    try:
        host = (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


def _walk(node: dict, on_node) -> None:
    if not isinstance(node, dict):
        return
    on_node(node)
    for child in node.get("content") or []:
        _walk(child, on_node)


def collect_mentions(doc: dict) -> set[str]:
    """All user-id strings referenced by mention nodes."""
    ids: set[str] = set()

    def visit(node: dict) -> None:
        if node.get("type") == "mention":
            mid = (node.get("attrs") or {}).get("id")
            if mid:
                ids.add(str(mid))

    _walk(doc, visit)
    return ids


def collect_role_mentions(doc: dict) -> set[str]:
    """All role-id strings referenced by roleMention nodes.

    Separate from [collect_mentions] on purpose, and the node type is separate
    for the same reason: that set is looked up against `users`, so a role id
    folded into it would resolve to nothing and vanish without an error. Two
    kinds of id, two collectors.
    """
    ids: set[str] = set()

    def visit(node: dict) -> None:
        if node.get("type") == "roleMention":
            rid = (node.get("attrs") or {}).get("id")
            if rid:
                ids.add(str(rid))

    _walk(doc, visit)
    return ids


def collect_forwards(doc) -> list[dict]:
    """Every forwarded-message NODE, in document order.

    Hands back the nodes themselves rather than ids, because the caller
    (chat/forwards.py) fills their snapshot in place — and because the renderer
    needs the count to decide whether a forward gets the full card or the
    compact one.
    """
    out: list[dict] = []

    def visit(node: dict) -> None:
        if node.get("type") == "forwardedMessage":
            out.append(node)

    _walk(doc, visit)
    return out


def collect_media_and_cards(doc: dict) -> list[dict]:
    """Image and link-card references in document order.

    Feeds the render context so both get written straight into body_html."""
    out: list[dict] = []

    def visit(node: dict) -> None:
        t = node.get("type")
        attrs = node.get("attrs") or {}
        if t == "image":
            out.append({"kind": "image", "media_id": attrs.get("mediaId"), "attrs": attrs})
        elif t == "fileAttachment":
            out.append({"kind": "file", "media_id": attrs.get("mediaId"), "attrs": attrs})
        elif t == "linkCard":
            out.append({"kind": "card", "url": attrs.get("url")})

    _walk(doc, visit)
    return out


def _render_text(node: dict) -> str:
    marks = node.get("marks") or []
    mark_types = {m.get("type") for m in marks}
    text = _esc(node.get("text") or "")
    # Linkify #hashtags only in plain runs — never inside inline code or an
    # existing link (can't nest <a>, and code is verbatim).
    if "code" not in mark_types and "link" not in mark_types:
        text = _linkify_hashtags(text)
    for mark in marks:
        mt = mark.get("type")
        if mt in INLINE_MARK_TAGS:
            tag = INLINE_MARK_TAGS[mt]
            text = f"<{tag}>{text}</{tag}>"
        elif mt == "link":
            href = _safe_href((mark.get("attrs") or {}).get("href", ""))
            if href:
                text = f'<a href="{href}" {_LINK_REL}>{text}</a>'
    # Applied last, and so outermost, whatever order the marks arrived in: a
    # cover has to sit over the bold or the link, not inside it. Rendered as a
    # button because revealing it is an action someone takes deliberately —
    # keyboard included, which a bare span would not give.
    if "spoiler" in mark_types:
        text = f'<span class="spoiler" role="button" tabindex="0">{text}</span>'
    return text


def _render_node(node: dict, ctx: dict) -> str:
    if not isinstance(node, dict):
        return ""
    t = node.get("type")

    if t == "text":
        return _render_text(node)
    if t == "hardBreak":
        return "<br>"
    if t == "horizontalRule":
        return "<hr>"
    if t == "doc":
        return _render_children(node, ctx)
    if t in BLOCK_TAGS:
        tag = BLOCK_TAGS[t]
        return f"<{tag}>{_render_children(node, ctx)}</{tag}>"
    if t == "heading":
        level = (node.get("attrs") or {}).get("level", 1)
        level = level if level in (1, 2, 3) else 1  # composer emits 1-3 only
        return f"<h{level}>{_render_children(node, ctx)}</h{level}>"
    if t == "codeBlock":
        # No marks inside code; escape the raw text children.
        inner = "".join(_esc(c.get("text") or "") for c in node.get("content") or [])
        return f"<pre><code>{inner}</code></pre>"
    if t == "image":
        return _render_image(node, ctx)
    if t == "mention":
        return _render_mention(node, ctx)
    if t == "roleMention":
        return _render_role_mention(node, ctx)
    if t == "linkCard":
        return _render_card(node, ctx)
    if t == "fileAttachment":
        return _render_file(node, ctx)
    if t == "forwardedMessage":
        return _render_forward(node, ctx)
    # Unknown node: render its children defensively, dropping the wrapper.
    return _render_children(node, ctx)


def _render_children(node: dict, ctx: dict) -> str:
    return "".join(_render_node(c, ctx) for c in (node.get("content") or []))


def _render_transcode_placeholder(state: str, media_id: str, info: dict) -> str:
    """The space an animation will occupy, and what is happening in it.

    A body carries no picture at all for an animated upload that has not landed
    (content/compose.py has the why). What it carries instead is this: a box the
    size the picture will be, saying either that the conversion is running or
    that it failed.

    No `<img>` and no `src`, on purpose. The still is on disk and would render
    perfectly, which is exactly the problem — a photograph on screen is the
    report that the upload succeeded, and for a failed transcode that report is
    false.

    The REASON is not here. `body_html` is rendered once and read by everyone in
    the room, and a decoder's complaint about somebody's file is theirs; the
    owner's client fetches it (GET /api/media/<id>/transcode). What is here is
    the id to fetch it with, which is already the address of a picture the
    reader is looking at.
    """
    w, h = info.get("width"), info.get("height")
    # Reserve the shape only when both are known. A half-known box would be a
    # guess, and a wrong guess reflows the message when the picture arrives —
    # which is the thing the reservation exists to prevent.
    box = ""
    if isinstance(w, int) and isinstance(h, int) and w > 0 and h > 0:
        box = f' style="aspect-ratio:{w}/{h};width:{min(w, 320)}px"'
    label = (
        "Preparing this animation…"
        if state == "pending"
        else "This animation could not be prepared"
    )
    return (
        f'<span class="rt-hold" data-transcode="{_esc(state)}"'
        f' data-media-id="{_esc(media_id)}"{box}>'
        f'<span class="rt-hold-mark" aria-hidden="true"></span>'
        f'<span class="rt-hold-label">{_esc(label)}</span>'
        f"</span>"
    )


def _render_image(node: dict, ctx: dict) -> str:
    attrs = node.get("attrs") or {}
    media_id = str(attrs.get("mediaId") or "")
    info = ctx["media"].get(str(attrs.get("mediaId")))
    # Mutually exclusive with `src` — an asset gets one or the other, never
    # both. A body that has this has no picture to draw yet, or never will.
    state = (info or {}).get("transcode")
    if state in ("pending", "failed"):
        return _render_transcode_placeholder(state, media_id, info)
    src = info["src"] if info else attrs.get("src", "")
    # Only our own processed media is allowed as an <img> source.
    if not (isinstance(src, str) and src.startswith("/media/")):
        return ""
    # A covered picture carries the same class the text mark uses, so one rule
    # blurs both and one click reveals either.
    cls = ' class="spoiler" role="button" tabindex="0"' if attrs.get("spoiler") else ""
    # `src` is the size the transcript DRAWS; `data-full` is the size the viewer
    # opens. Both clients cap how tall a picture renders, so fetching full
    # resolution to draw it small was paying for pixels nobody saw.
    #
    # data-full is omitted when it would only repeat src — a body should not
    # carry an attribute that says nothing, and a client reading it back falls
    # through to src anyway.
    # Same guard as `src` above, and for the same reason: the viewer turns this
    # into an image source, so a body must not be able to point it at somebody
    # else's host. It is server-built today; the check is what keeps that true.
    full = (info or {}).get("full")
    if not (isinstance(full, str) and full.startswith("/media/")):
        full = None
    extra = f' data-full="{_esc(full)}"' if full and full != src else ""
    # The file that MOVES, and — when there isn't one — why not.
    #
    # Same `/media/` guard as `src` and `data-full`, for the same reason: a
    # client turns this into an image source, so a body must not be able to aim
    # it at somebody else's host. Server-built today; the check is what keeps
    # that true tomorrow.
    #
    # `data-animated` means there IS an animation to play. Its absence means
    # this is an ordinary still — an unfinished or failed animation never gets
    # this far (it renders as a placeholder above), so there is no third case
    # for an `<img>` to carry any more.
    animated = (info or {}).get("animated")
    plays = isinstance(animated, str) and animated.startswith("/media/")
    if plays:
        extra += f' data-animated="{_esc(animated)}"'
    img = (
        f'<img src="{_esc(src)}" alt="{_esc(attrs.get("alt") or "")}" '
        f'loading="lazy"{extra}{cls}>'
    )
    # A picture that can move is wrapped, so the play button has something to
    # sit on. An `<img>` cannot carry pseudo-elements or children, and bodies
    # reach the client as raw HTML — without a wrapper the client would have to
    # synthesise one per image after every render.
    #
    # The flag is repeated on the wrapper because that is what CSS can select;
    # it stays on the img too, because that is what the click handler reads off
    # the element it was actually given.
    if plays:
        return f'<span class="rt-anim" data-animated="1">{img}</span>'
    return img


def _render_file(node: dict, ctx: dict) -> str:
    """An attached file, as a link that downloads.

    The href is built HERE from the asset id rather than taken from the
    document, so a body cannot point this at somebody else's URL: the only
    address a file has is the download route, which is what makes it a download
    (media/files.py). A row whose asset has since been deleted renders as
    nothing, the same as a missing image.
    """
    attrs = node.get("attrs") or {}
    info = ctx["files"].get(str(attrs.get("mediaId")))
    if not info:
        return ""
    name = _esc(info["filename"])
    return (
        f'<a class="attachment" href="/api/media/file/{_esc(info["id"])}" '
        f'download="{name}" data-size="{info["byte_size"]}">{name}</a>'
    )


def _render_forward(node: dict, ctx: dict) -> str:
    """A message somebody forwarded here, as a quotation that links back.

    Every value comes from attrs the SERVER wrote (chat/forwards.py) — a client
    cannot assert who said what. A node with no `messageId` is one whose
    resolution failed, and renders as nothing rather than as an empty card.

    The href is built here from the two ids rather than taken from the document,
    the same discipline `_render_file` uses: the only address a forward has is
    the room it came from.
    """
    attrs = node.get("attrs") or {}
    message_id = attrs.get("messageId")
    room_id = attrs.get("roomId")
    if not (message_id and room_id):
        return ""
    cls = "forward-card forward-card--compact" if ctx.get("forwards_compact") else "forward-card"
    href = f"/rooms/{_esc(str(room_id))}?m={_esc(str(message_id))}"
    author = _esc(attrs.get("authorName") or "Somebody")
    room = attrs.get("roomName")
    # A DM has no name, and naming its other member here would tell the whole
    # destination room who you talk to privately. The attribution simply stops
    # at the person.
    where = f"{author} in #{_esc(str(room))}" if room else author
    parts = [
        f'<a class="{cls}" href="{href}" data-message-id="{_esc(str(message_id))}">',
        f'<span class="forward-card-head">{where}</span>',
    ]
    excerpt = attrs.get("excerpt")
    if excerpt:
        parts.append(f'<span class="forward-card-body">{_esc(str(excerpt))}</span>')
    parts.append("</a>")
    return "".join(parts)


def _render_mention(node: dict, ctx: dict) -> str:
    attrs = node.get("attrs") or {}
    mid = str(attrs.get("id") or "")
    label = _esc(attrs.get("label") or "")
    info = ctx["mentions"].get(mid)
    if info:
        return (
            f'<a class="mention" href="/u/{_esc(info["handle"])}" '
            f'data-user-id="{_esc(mid)}">@{label}</a>'
        )
    # Deleted / unknown / suspended user → plain text, no link (spec).
    return f"@{label}"


def _render_role_mention(node: dict, ctx: dict) -> str:
    """A mentioned role, as a chip in the role's own colour.

    Not a link: a role has no page to go to, and a chip that looks clickable and
    isn't is worse than one that doesn't. The colour comes from the stored role
    rather than the document, so a body cannot dress an arbitrary word up as
    staff — the same reason an attachment's name is read from its row.

    A role that has since been deleted degrades to plain text, matching what a
    deleted user's mention already does.
    """
    attrs = node.get("attrs") or {}
    rid = str(attrs.get("id") or "")
    label = _esc(attrs.get("label") or "")
    info = ctx["roles"].get(rid)
    if not info:
        return f"@{label}"
    return (
        f'<span class="mention mention--role" data-role-id="{_esc(rid)}" '
        f'style="--role-color:{_esc(info["color"])}">@{_esc(info["name"])}</span>'
    )


def _render_card(node: dict, ctx: dict) -> str:
    attrs = node.get("attrs") or {}
    url = attrs.get("url") or ""
    info = ctx["cards"].get(url)
    target = info["cleaned_url"] if info and info.get("cleaned_url") else url
    href = _safe_href(target)
    if not href:
        return ""
    # Click-to-load: embed_html is NOT inlined; the card links out and carries
    # data-card-url so the client can load a rich embed on demand. Text is wrapped
    # in .link-card-body (a column beside the optional thumbnail) so the card reads
    # as a card even when the title/description are missing.
    #
    # These class names are a CONTRACT, not just hooks for the stylesheet. The
    # Android client has no CSS: it reads the card back out of this markup by
    # class (util/LinkCard.kt in roundtable-android) and draws its own. Renaming
    # or restructuring them there is silent — the card does not break, it
    # degrades to one run-on line of link text. Its tests carry byte-for-byte
    # copies of what this function emits, so a change here should be made there
    # in the same breath.
    host = _host_label(target)
    thumb = info.get("thumbnail_url") if info else None
    embeddable = bool(info and info.get("embeddable"))
    # Hero layout (big image on top) for substantial visual links — embeds (video)
    # and images large enough to be the content itself — vs the compact side
    # thumbnail for article-style links / small or dimensionless previews.
    iw = (info or {}).get("image_width") or 0
    ih = (info or {}).get("image_height") or 0
    hero = embeddable or (bool(thumb) and iw >= HERO_MIN_WIDTH and ih >= HERO_MIN_HEIGHT)
    classes = ["link-card"]
    if hero:
        classes.append("link-card--hero")
    if embeddable:
        classes.append("link-card--embed")
    cls = " ".join(classes)
    extra = ' data-embed="1"' if embeddable else ""
    parts = [f'<a class="{cls}" href="{href}" {_LINK_REL} data-card-url="{_esc(url)}"{extra}>']
    if thumb or embeddable:
        parts.append('<span class="link-card-media">')
        if thumb:
            parts.append(f'<img class="link-card-thumb" src="{_esc(thumb)}" alt="" loading="lazy">')
        if embeddable:
            # Click-to-load play affordance over the thumbnail (CSS-drawn triangle).
            parts.append('<span class="link-card-play" aria-hidden="true"></span>')
        parts.append("</span>")
    parts.append('<span class="link-card-body">')
    if host:
        parts.append(f'<span class="link-card-host">{_esc(host)}</span>')
    title = _esc(info["title"]) if info and info.get("title") else _esc(host or target)
    parts.append(f'<span class="link-card-title">{title}</span>')
    if info and info.get("description"):
        parts.append(f'<span class="link-card-desc">{_esc(info["description"])}</span>')
    parts.append("</span></a>")
    return "".join(parts)


def render_html(
    doc: dict,
    *,
    mentions: dict,
    media: dict,
    cards: dict,
    files: dict | None = None,
    roles: dict | None = None,
) -> str:
    """Render a TipTap doc to safe HTML.

    mentions: {user_id: {"handle": str}} for valid (linkable) mentions.
    media:    {media_id: {"src": "/media/..."}}.
    cards:    {url: {"cleaned_url","title","description","thumbnail_url"}}.
    files:    {media_id: {"id","filename","byte_size"}} for attachments.
    roles:    {role_id: {"name","color"}} for mentionable roles.
    """
    ctx = {
        "mentions": mentions,
        "media": media,
        "cards": cards,
        "files": files or {},
        "roles": roles or {},
        # Automatic sizing: one forwarded message is worth
        # showing properly, several would turn the message into a wall of cards.
        # Decided per DOCUMENT, so every forward in one message agrees — mixing
        # a full card with compact ones reads as a ranking nobody chose.
        "forwards_compact": len(collect_forwards(doc)) > 1,
    }
    return _render_node(doc, ctx)
