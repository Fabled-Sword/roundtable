"""Link resolution as a callable, plus the document scan that decides which
links in a body still need a card.

Extracted from `links/routes.py` so the same pipeline serves two callers: the
client's interactive `POST /api/links/resolve` (composer preview) and the
server-side unfurl that runs after a post or message is written. The second one
is why this exists — unfurling must never gate sending, and it must not depend
on the client having done it, or a non-web client (the Android app) would
publish links that never become cards.
"""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from roundtable.config import Config
from roundtable.links.clearurls import clean_url
from roundtable.links.unwrap import unwrap_url
from roundtable.media.images import unlink_relpath
from roundtable.models.link_cache import LinkUnwrapCache

# Success rows are reusable for a month; failures retry after an hour (spec).
SUCCESS_TTL = timedelta(days=30)
FAILURE_TTL = timedelta(hours=1)

# Fields the unwrap result writes into the cache row / upsert.
RESULT_FIELDS = (
    "cleaned_url",
    "oembed_provider",
    "embed_html",
    "og_title",
    "og_description",
    "og_image_url",
    "og_site_name",
    "thumbnail_path",
    "og_image_width",
    "og_image_height",
)

# Bare-text URL scan. Mirrors the composer's client-side detection so the two
# agree on what counts as a link; trailing sentence punctuation is trimmed below
# so "see https://x.com/y." doesn't capture the period.
URL_RE = re.compile(r"\bhttps?://[^\s<>\"']+", re.IGNORECASE)
# Cap how many links one body auto-unfurls. A wall of cards helps no one, and it
# bounds the fan-out of a single write into outbound fetches.
MAX_CARDS = 4


def is_fresh(row: LinkUnwrapCache, now: datetime) -> bool:
    ttl = FAILURE_TTL if row.failed else SUCCESS_TTL
    return row.fetched_at is not None and (now - row.fetched_at) < ttl


def trim_url(url: str) -> str:
    """Strip trailing punctuation the URL regex tends to over-capture."""
    return url.strip().rstrip(").,!?;:'\"")


async def resolve_and_cache(db, url: str) -> LinkUnwrapCache | None:
    """The cache row for `url`, fetching it if missing or stale.

    Never raises: an SSRF reject, a timeout, a non-2xx or a parse error all
    cache a short-lived failure row, so a hostile or dead link costs one attempt
    per hour rather than one per view. Returns None only if the row can't be
    read back at all.
    """
    now = datetime.now(timezone.utc)
    row = (
        await db.execute(select(LinkUnwrapCache).where(LinkUnwrapCache.original_url == url))
    ).scalar_one_or_none()
    if row is not None and is_fresh(row, now):
        return row
    # What the row pointed at BEFORE this refresh. The upsert below overwrites
    # `thumbnail_path` in place, so without this the old file is orphaned — once
    # every SUCCESS_TTL, for every cached link, forever.
    stale_thumbnail = row.thumbnail_path if row is not None else None

    try:
        result = await unwrap_url(url, Config.MEDIA_ROOT)
        failed = False
    except Exception:
        result = {**{f: None for f in RESULT_FIELDS}, "cleaned_url": clean_url(url)}
        failed = True

    values = {
        "id": uuid.uuid4(),
        "original_url": url,
        "failed": failed,
        "fetched_at": datetime.now(timezone.utc),
        **{f: result[f] for f in RESULT_FIELDS},
    }
    # Upsert on original_url — race-free if two people resolve the same link at once.
    stmt = pg_insert(LinkUnwrapCache).values(**values)
    stmt = stmt.on_conflict_do_update(
        index_elements=["original_url"],
        set_={k: v for k, v in values.items() if k not in ("id", "original_url")},
    )
    await db.execute(stmt)
    await db.commit()
    # After the commit: until it lands, the old thumbnail is still the one being
    # served. A re-fetch that produced no image at all (a failure row) still
    # retires it — the row no longer points there either way.
    if stale_thumbnail and stale_thumbnail != result.get("thumbnail_path"):
        unlink_relpath(stale_thumbnail, Config.MEDIA_ROOT)
    return (
        await db.execute(select(LinkUnwrapCache).where(LinkUnwrapCache.original_url == url))
    ).scalar_one_or_none()


def pending_urls(doc: dict) -> list[str]:
    """URLs in a body that don't already have a card, in document order.

    A link the composer already turned into a `linkCard` is deliberately skipped
    — that card is the author's decision, including their decision to delete one
    they didn't want. Server-side unfurl fills gaps; it never overrides.
    """
    urls: list[str] = []
    carded: set[str] = set()

    def visit(node) -> None:
        if not isinstance(node, dict):
            return
        attrs = node.get("attrs") or {}
        if node.get("type") == "linkCard" and isinstance(attrs.get("url"), str):
            carded.add(trim_url(attrs["url"]))
        if node.get("type") == "text":
            for mark in node.get("marks") or []:
                if mark.get("type") == "link":
                    href = (mark.get("attrs") or {}).get("href")
                    if isinstance(href, str):
                        urls.append(href)
            urls.extend(URL_RE.findall(node.get("text") or ""))
        for child in node.get("content") or []:
            visit(child)

    visit(doc)

    out: list[str] = []
    seen: set[str] = set()
    for raw in urls:
        url = trim_url(raw)
        if not url.lower().startswith(("http://", "https://")):
            continue
        if url in seen or url in carded:
            continue
        seen.add(url)
        out.append(url)
        if len(out) >= MAX_CARDS:
            break
    return out


def append_cards(doc: dict, rows: list[LinkUnwrapCache]) -> dict:
    """Append a `linkCard` node per resolved link. Cards go at the END of the
    body, matching where the composer puts an auto-unfurl, so a link mentioned
    mid-sentence still reads as prose with its preview underneath."""
    cards = [
        {
            "type": "linkCard",
            "attrs": {
                "url": row.original_url,
                "title": row.og_title or row.og_site_name or row.original_url,
                "description": row.og_description,
                "thumbnailUrl": f"/media/{row.thumbnail_path}" if row.thumbnail_path else None,
                "trackingRemoved": bool(row.cleaned_url and row.cleaned_url != row.original_url),
            },
        }
        # A failed resolve has no preview to show, so the link stays plain text.
        for row in rows
        if row is not None and not row.failed
    ]
    if not cards:
        return doc
    return {**doc, "content": [*(doc.get("content") or []), *cards]}
