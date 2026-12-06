"""Shared user-loading helpers.

Every serializing surface (feed, comments, chat, notifications, admin
queues) batch-loads the `User` rows for a set of author/actor ids into an
`{id: User}` map. This is that one query.
"""
from sqlalchemy import select

from roundtable.models.user import User


async def load_users_by_ids(db, ids) -> dict:
    """`{user.id: User}` for the given ids (empty dict for an empty set, skipping
    the query). The caller supplies whatever id collection it has."""
    ids = set(ids)
    if not ids:
        return {}
    rows = (await db.execute(select(User).where(User.id.in_(ids)))).scalars().all()
    return {u.id: u for u in rows}


def like_pattern(q: str) -> str:
    """A contains-pattern for [q] with the LIKE wildcards escaped.

    The security-relevant half of any picker: without it, typing `%` matches
    everyone and `_` matches anything, which is a search behaving as an
    enumeration. Extracted from [name_match] when the mention picker needed the
    same escaping for role names — which is precisely the copy that comment was
    written to prevent.

    Pair it with `escape="\\"` on the `ilike`.
    """
    safe = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{safe}%"


def name_match(q: str):
    """A case-insensitive display-name-or-handle match for a people picker."""
    pattern = like_pattern(q)
    return User.display_name.ilike(pattern, escape="\\") | User.handle.ilike(pattern, escape="\\")
