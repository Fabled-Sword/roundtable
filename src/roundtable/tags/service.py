"""Hashtag-style post tags: normalization, post linkage, autocomplete, trending.

Tags are freeform — any member mints one by using it — but normalized so the
vocabulary converges (autocomplete nudges toward existing tags). No product cap
on tags-per-post (trusted small community); only a payload safety bound.
"""
import re
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from roundtable.models.tag import PostTag, Tag

# Per-tag length cap; a generous bound that still holds short multi-word tags.
MAX_TAG_LEN = 64
# Not a product cap — just a guard against pathological payloads.
MAX_TAGS_PER_POST = 30
_WS = re.compile(r"\s+")


def normalize_tag(raw: object) -> str | None:
    """Canonical form: strip a leading '#', trim, collapse internal whitespace,
    lowercase. Returns None for empty or over-long input."""
    if not isinstance(raw, str):
        return None
    s = _WS.sub(" ", raw.strip().lstrip("#").strip()).lower()
    if not s or len(s) > MAX_TAG_LEN:
        return None
    return s


def normalize_tags(raw_list: object) -> list[str]:
    """Normalize + de-dupe a list of raw tag strings, preserving first-seen order
    and bounding the count."""
    if not isinstance(raw_list, list):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for raw in raw_list:
        t = normalize_tag(raw)
        if t and t not in seen:
            seen.add(t)
            out.append(t)
            if len(out) >= MAX_TAGS_PER_POST:
                break
    return out


async def _ensure_tags(db, labels: list[str]) -> dict[str, object]:
    """Upsert Tag rows for `labels`; return {label: tag_id}."""
    if not labels:
        return {}
    await db.execute(
        pg_insert(Tag)
        .values([{"label": label} for label in labels])
        .on_conflict_do_nothing(index_elements=["label"])
    )
    rows = (await db.execute(select(Tag.id, Tag.label).where(Tag.label.in_(labels)))).all()
    return {label: tid for tid, label in rows}


async def sync_post_tags(db, post_id, labels: list[str]) -> list[str]:
    """Replace a post's tags with `labels` (already normalized). Idempotent —
    used by both create and edit. Returns the labels for serialization."""
    await db.execute(delete(PostTag).where(PostTag.post_id == post_id))
    if not labels:
        return []
    ids = await _ensure_tags(db, labels)
    for label in labels:
        tid = ids.get(label)
        if tid is not None:
            db.add(PostTag(post_id=post_id, tag_id=tid))
    return labels


async def tags_for_posts(db, post_ids: list) -> dict:
    """{post_id: [label, ...]} for a page of posts, in one query."""
    if not post_ids:
        return {}
    rows = (
        await db.execute(
            select(PostTag.post_id, Tag.label)
            .join(Tag, Tag.id == PostTag.tag_id)
            .where(PostTag.post_id.in_(post_ids))
            .order_by(Tag.label)
        )
    ).all()
    out: dict = defaultdict(list)
    for post_id, label in rows:
        out[post_id].append(label)
    return out


def _like_prefix(s: str) -> str:
    """Escape LIKE wildcards so a typed '%'/'_' matches literally."""
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


async def autocomplete(db, query: str, limit: int = 8) -> list[dict]:
    """Tags whose label starts with `query`, ranked by overall usage. Empty query
    returns the most-used tags overall."""
    prefix = (normalize_tag(query) or "").strip()
    stmt = (
        select(Tag.label, func.count(PostTag.tag_id))
        .outerjoin(PostTag, PostTag.tag_id == Tag.id)
        .group_by(Tag.id, Tag.label)
    )
    if prefix:
        stmt = stmt.where(Tag.label.like(_like_prefix(prefix), escape="\\"))
    stmt = stmt.order_by(func.count(PostTag.tag_id).desc(), Tag.label).limit(limit)
    return [{"label": label, "count": n} for label, n in (await db.execute(stmt)).all()]


async def trending(db, days: int = 14, limit: int = 8) -> list[dict]:
    """Top tags by recent application (last `days`)."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    stmt = (
        select(Tag.label, func.count(PostTag.post_id))
        .join(PostTag, PostTag.tag_id == Tag.id)
        .where(PostTag.created_at >= cutoff)
        .group_by(Tag.id, Tag.label)
        .order_by(func.count(PostTag.post_id).desc(), Tag.label)
        .limit(limit)
    )
    return [{"label": label, "count": n} for label, n in (await db.execute(stmt)).all()]
