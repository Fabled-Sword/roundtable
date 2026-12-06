"""Batch aggregation for the feed and post detail: reaction summaries.

Kept separate from serialize so both the single-post detail and the N-post feed
load these without N+1 queries.
"""
from collections import defaultdict

from sqlalchemy import select

from roundtable.blocks.service import blocked_ids
from roundtable.models.reaction import Reaction


async def reaction_summaries(db, target_ids, viewer_id, *, target_type: str = "post") -> dict:
    """{target_id: [{"emoji", "count", "you"}]} sorted by count desc, emoji asc.

    Aggregated in Python — the community is small (≤200), so the reaction rows
    per page are bounded and a single IN query + grouping beats a SQL pivot.

    A blocked member's reactions are dropped from the COUNT, not merely from a
    list nobody renders: the count is the only part of a reaction most viewers
    ever see, so leaving it in would let someone the viewer has stopped hearing
    from keep tapping their content and be felt every time. Because this is per
    viewer, two people legitimately see different numbers on the same message.
    """
    if not target_ids:
        return {}
    hidden = await blocked_ids(db, viewer_id)
    rows = (
        await db.execute(
            select(Reaction.target_id, Reaction.emoji, Reaction.user_id).where(
                Reaction.target_type == target_type, Reaction.target_id.in_(target_ids)
            )
        )
    ).all()

    agg: dict = defaultdict(lambda: defaultdict(lambda: {"count": 0, "you": False}))
    for target_id, emoji, uid in rows:
        if uid in hidden:
            continue
        cell = agg[target_id][emoji]
        cell["count"] += 1
        if viewer_id is not None and str(uid) == str(viewer_id):
            cell["you"] = True

    out: dict = {}
    for target_id, emojis in agg.items():
        summary = [{"emoji": e, "count": c["count"], "you": c["you"]} for e, c in emojis.items()]
        summary.sort(key=lambda s: (-s["count"], s["emoji"]))
        out[target_id] = summary
    return out
