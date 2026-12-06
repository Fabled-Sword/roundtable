"""Badge display registry + per-member pins.

`GET /api/badges/display` is the app-wide registry the client loads once (like
roles/emoji/presence): for every member, the ≤3 badges shown next to their name —
their pinned picks, or their 3 most-recently-earned as a fallback. A badge that
is one tier of a track stands for the track: the strip shows the highest tier
held, once (engagement/badges.py).
`PATCH /api/badges/pins` lets a member choose which earned badges they're proud of.
"""
import uuid
from collections import defaultdict

from quart import Blueprint, jsonify, request
from sqlalchemy import select

from roundtable.auth.sessions import current_user_id
from roundtable.auth.guards import require_auth
from roundtable.engagement import badges as badge_rules
from roundtable.engagement.upsert import upsert_member_stats
from roundtable.models import async_session
from roundtable.models.badge import Badge
from roundtable.models.member_stats import MemberStats
from roundtable.models.user_badge import UserBadge

badges_bp = Blueprint("badges", __name__, url_prefix="/api/badges")

DISPLAY_LIMIT = 3


@badges_bp.route("/display", methods=["GET"])
@require_auth
async def display():
    async with async_session() as db:
        # Earned badges, most-recent first (drives the fallback ordering).
        earned: dict = defaultdict(list)
        for uid, bid in (
            await db.execute(
                select(UserBadge.user_id, UserBadge.badge_id).order_by(UserBadge.awarded_at.desc())
            )
        ).all():
            earned[uid].append(bid)
        pins = {
            s.user_id: list(s.pinned_badge_ids or [])
            for s in (await db.execute(select(MemberStats))).scalars().all()
        }

        all_badges = {b.id: b for b in (await db.execute(select(Badge))).scalars().all()}

        displays: dict = {}
        needed: set = set()
        for uid, bids in earned.items():
            held = [all_badges[b] for b in bids if b in all_badges]
            # A tier stands for its whole track: whichever rung was pinned (or
            # earned most recently), the strip shows the highest one held, once.
            top = {b.track: b for b in badge_rules.highest_per_track(held) if b.track}
            held_ids = {b.id for b in held}
            pinned = [_shown(all_badges[b], top) for b in pins.get(uid, []) if b in held_ids]
            # fallback: most recent
            chosen = _dedupe(pinned) or _dedupe(_shown(b, top) for b in held)
            chosen = chosen[:DISPLAY_LIMIT]
            if chosen:
                displays[str(uid)] = [str(b.id) for b in chosen]
                needed.update(b.id for b in chosen)

        catalog = {str(bid): badge_rules.public(all_badges[bid]) for bid in needed}
    return jsonify({"badges": catalog, "displays": displays}), 200


def _shown(badge, top: dict):
    """What stands in for `badge` on the strip: its track's top tier, or itself."""
    return top[badge.track] if badge.track else badge


def _dedupe(badges) -> list:
    out, seen = [], set()
    for b in badges:
        if b.id not in seen:
            seen.add(b.id)
            out.append(b)
    return out


@badges_bp.route("/pins", methods=["PATCH"])
@require_auth
async def set_pins():
    uid = current_user_id()
    payload = await request.get_json(silent=True) or {}
    raw = payload.get("badge_ids") or []
    if not isinstance(raw, list):
        return jsonify({"error": "invalid"}), 400

    # Parse + dedupe (preserve order).
    wanted: list = []
    for item in raw:
        try:
            bid = uuid.UUID(str(item))
        except (ValueError, TypeError):
            return jsonify({"error": "invalid_badge"}), 400
        if bid not in wanted:
            wanted.append(bid)

    async with async_session() as db:
        earned = {
            b
            for (b,) in (
                await db.execute(select(UserBadge.badge_id).where(UserBadge.user_id == uid))
            ).all()
        }
        # Only pin badges the member actually holds; cap at the display limit.
        valid = [b for b in wanted if b in earned][:DISPLAY_LIMIT]
        await upsert_member_stats(db, uid, {"pinned_badge_ids": valid})
        await db.commit()
    return jsonify({"pinned": [str(b) for b in valid]}), 200
