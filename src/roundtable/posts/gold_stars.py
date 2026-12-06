"""The gold star: a scarce reaction that means "this was really good".

One kind, and it IS a reaction — the 🌟 emoji, reserved. Riding the reactions
table gets the count, the "who gave it" list, the live frames and the toggle
for free, and a client that has never heard of gold stars still shows a 🌟
chip, which is the right fallback. What makes it a gold star is the rules here:

* **Off until the site owner turns it on** (`site_settings.gold_stars_enabled`).
  Off, 🌟 cannot be given at all, and clients hide the chip and its tracks.
* **A weekly allowance** — `gold_stars_per_week` (3 by default) in any rolling
  seven days. Scarcity is the whole point: less than one a day, so a member
  takes a while to learn what they want to spend one on.
  Taking a star back frees it; the refill is the oldest star in
  the window plus seven days, and clients show it so the cap never surprises.
* **Never on your own words.**

Who gave a star is public, the same as any reactor list.
"""
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from roundtable.models.reaction import Reaction

GOLD_STAR = "🌟"
WINDOW = timedelta(days=7)
# The admin field's bounds. 21 is three a day — past that a star is a reaction
# with a counter on it, which is the thing this exists not to be.
PER_WEEK_MIN, PER_WEEK_MAX = 1, 21


async def allowance(db, user_id, settings, now: datetime | None = None) -> dict:
    """How many stars `user_id` has left, and when the next one comes back."""
    now = now or datetime.now(timezone.utc)
    per_week = settings.gold_stars_per_week
    used, oldest = (
        await db.execute(
            select(func.count(), func.min(Reaction.created_at)).where(
                Reaction.user_id == user_id,
                Reaction.emoji == GOLD_STAR,
                Reaction.created_at > now - WINDOW,
            )
        )
    ).one()
    left = max(0, per_week - used)
    return {
        "enabled": settings.gold_stars_enabled,
        "per_week": per_week,
        "left": left,
        # Only meaningful while something is spent; null when the hand is full.
        "next_refill": (oldest + WINDOW).isoformat() if used and oldest else None,
    }
