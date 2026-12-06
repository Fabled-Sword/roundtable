"""Shared member_stats upsert.

Several passes write disjoint slices of a member's stats row — the recompute job
owns standing/pulse/level, `streaks.py` owns the streak fields, the
badge-pin endpoint owns `pinned_badge_ids`. Each must insert-or-update ONLY its
own columns and leave the others untouched, so they never clobber each other. This
one helper captures that `pg_insert(...).on_conflict_do_update(...)` shape instead
of repeating it at every call site.
"""
from sqlalchemy.dialects.postgresql import insert as pg_insert

from roundtable.models.member_stats import MemberStats


async def upsert_member_stats(db, user_id, values: dict, *, touch=None) -> None:
    """Insert-or-update one member_stats row, setting only `values` on conflict
    (other columns are owned by other passes and left as-is). Pass `touch` (a
    timestamp) to also bump `updated_at`. Does not commit — the caller owns the
    transaction."""
    set_ = dict(values)
    if touch is not None:
        set_["updated_at"] = touch
    stmt = pg_insert(MemberStats).values(user_id=user_id, **values).on_conflict_do_update(
        index_elements=["user_id"], set_=set_
    )
    await db.execute(stmt)
