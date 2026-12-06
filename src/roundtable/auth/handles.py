"""Account handle generation.

A handle is the unique, URL-safe public identifier for an account — what
@mentions resolve against and what profile URLs use (`users.handle`).

Handles are derived from the display name: the bare slug when it's free, with a
short random suffix added only on a collision — so most members get a clean
handle like `ana-k` and only duplicates get `ana-k-tcup`. Native registration
lets the user pick/confirm theirs; SSO auto-allocates.
"""
import re
import secrets
import string
from typing import Callable

from sqlalchemy import or_, select
from unidecode import unidecode

from roundtable.models.user import User

ALPHANUM = string.ascii_lowercase + string.digits
SLUG_CHARS = set(ALPHANUM + "_-")


def _slugify(display_name: str) -> str:
    transliterated = unidecode(display_name).lower()
    cleaned = "".join(ch if ch in SLUG_CHARS else "-" for ch in transliterated)
    cleaned = re.sub(r"-+", "-", cleaned).strip("-_")
    return cleaned[:20]


def _random_suffix(length: int = 4) -> str:
    return "".join(secrets.choice(ALPHANUM) for _ in range(length))


# A valid handle: 2–20 chars, a-z 0-9 _ -, with alphanumeric ends (no leading or
# trailing separators). The composer/profile rendering assumes this shape.
HANDLE_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,18}[a-z0-9]$")


def derive_handle(display_name: str) -> str:
    """The bare handle suggested from a display name (no uniqueness check).
    Empty when the name has no usable characters."""
    return _slugify(display_name)


def normalize_handle(raw: str) -> str | None:
    """Lower-case + validate a user-supplied handle. Returns the clean handle, or
    None if it doesn't fit the allowed shape."""
    handle = (raw or "").strip().lower()
    return handle if HANDLE_RE.match(handle) else None


async def is_handle_taken(db, handle: str) -> bool:
    """Whether a handle is already in use (case-insensitive on the stored value)."""
    return (await db.scalar(select(User.id).where(User.handle == handle))) is not None


def generate_handle(
    display_name: str,
    is_taken: Callable[[str], bool] | None = None,
    max_attempts: int = 16,
) -> str:
    """Generate a handle from a display name.

    Prefers the bare slug (`ana-k`); appends a 4-char random suffix
    (`ana-k-tcup`) only when `is_taken` reports the candidate is already in use.
    An empty slug (name was all symbols) falls back to 12 random chars.
    """
    slug = _slugify(display_name)
    if slug and (is_taken is None or not is_taken(slug)):
        return slug
    for _ in range(max_attempts):
        candidate = f"{slug}-{_random_suffix()}" if slug else "".join(
            secrets.choice(ALPHANUM) for _ in range(12)
        )
        if is_taken is None or not is_taken(candidate):
            return candidate
    raise RuntimeError(f"Could not generate unique handle for {display_name!r} after {max_attempts} attempts")


async def allocate_handle(db, display_name: str) -> str:
    """Pick a handle unique against the DB: the bare slug if free, else suffixed.

    Pre-fetches only the handles that could collide with this slug (an exact match
    or `<slug>-*`), then resolves against that set. The column's unique constraint
    remains the final guard for the rare concurrent-signup race.
    """
    slug = _slugify(display_name)
    taken: set[str] = set()
    if slug:
        # Escape LIKE wildcards: slug may contain `_` (a single-char wildcard).
        safe = slug.replace("\\", "\\\\").replace("_", "\\_")
        rows = (
            await db.execute(
                select(User.handle).where(
                    or_(
                        User.handle == slug,
                        User.handle.like(f"{safe}-%", escape="\\"),
                    )
                )
            )
        ).scalars().all()
        taken = set(rows)
    return generate_handle(display_name, is_taken=taken.__contains__)
