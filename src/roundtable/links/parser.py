from html.parser import HTMLParser


class MetaParser(HTMLParser):
    """Extracts OG/Twitter meta, <title>, meta description, and an oEmbed link.

    Stdlib-only (no bs4 dependency). First value wins for each key, so the
    document's own <meta> ordering decides precedence.
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.meta: dict[str, str] = {}
        self.title: str | None = None
        self.oembed_href: str | None = None
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "meta":
            key = a.get("property") or a.get("name")
            content = a.get("content")
            if key and content:
                self.meta.setdefault(key.lower(), content)
        elif tag == "title":
            self._in_title = True
        elif tag == "link":
            rel = a.get("rel", "").lower()
            typ = a.get("type", "").lower()
            href = a.get("href")
            if "alternate" in rel and "oembed" in typ and href and self.oembed_href is None:
                self.oembed_href = href

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._in_title and self.title is None:
            text = data.strip()
            if text:
                self.title = text
