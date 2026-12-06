"""What the media directory is actually holding.

Media storage is monotonic — nothing reaps images (see retention.py, which
sweeps audio only and says why) — and until now nothing reported it either.
That combination is the dangerous one: because files are served by path out of
dated subdirectories, nothing gets gradually slower as the directory grows. It
is a cliff, not a slope. Everything is fine until the disk is full and Postgres
cannot write, and there is no warning in the shape of things beforehand.

So this exists to turn an invisible cliff into a number somebody can look at.

Deliberately measures the FILES, not the rows. `MediaAsset.byte_size` records
the size of the ORIGINAL upload, which is not what is on disk: the original is
discarded and what remains is a set of re-encoded WebP renditions. Summing
byte_size would produce a confident number that answers a different question.

The gap between the two is itself the interesting figure. Bytes on disk that no
asset's renditions account for are files nothing points at — a different leak
from rows nothing references, and one no amount of database tidying would ever
reclaim.
"""
import os

from sqlalchemy import select

from roundtable.media.gallery import rendition_paths
from roundtable.models.custom_emoji import CustomEmoji
from roundtable.models.group import Group
from roundtable.models.link_cache import LinkUnwrapCache
from roundtable.models.media_asset import MediaAsset
from roundtable.models.user import User


def scan(media_root: str) -> dict[str, int]:
    """Every file under [media_root], as relpath -> size in bytes.

    One walk, sizes taken from the directory entry rather than a second stat
    per file. IO-bound over a large tree — call via an executor.

    A file that vanishes mid-walk is skipped rather than raising: this is a
    report, and a half-finished report is worse than one that quietly omits a
    file somebody deleted while it ran.
    """
    sizes: dict[str, int] = {}
    for dirpath, _dirs, filenames in os.walk(media_root):
        for name in filenames:
            abspath = os.path.join(dirpath, name)
            try:
                sizes[os.path.relpath(abspath, media_root)] = os.path.getsize(abspath)
            except OSError:
                continue
    return sizes


def attribute(sizes: dict[str, int], assets, extras: dict[str, list[str]] | None = None) -> dict:
    """Split what is on disk between everything that claims it and the rest.

    [assets] is any iterable of MediaAsset-shaped rows (`kind`, `renditions`).

    [extras] covers the media that is NOT a MediaAsset — emoji, avatars, group
    avatars, link-card thumbnails all live in their own tables with a bare
    relpath column. Without them they read as unexplained bytes, and the first
    instance this ran against reported over half its media root as unaccounted
    when almost all of it was tracked perfectly well somewhere else. A report
    that cries leak at healthy files is worse than no report, for the same
    reason one that understates is: somebody acts on it.

    Accounting is by PATH and each path is counted once, however many rows or
    rendition labels point at it. Renditions clamp to the source width, so "800"
    and "1600" are routinely the same file — counting per label would inflate
    the total past what the disk actually holds.
    """
    by_kind: dict[str, dict[str, int]] = {}
    seen: set[str] = set()

    def claim(kind: str, paths) -> None:
        row = by_kind.setdefault(kind, {"assets": 0, "bytes": 0})
        row["assets"] += 1
        for relpath in paths:
            if relpath in seen:
                continue
            seen.add(relpath)
            row["bytes"] += sizes.get(relpath, 0)

    for asset in assets:
        claim(asset.kind or "image", rendition_paths(asset))
    for kind, paths in (extras or {}).items():
        for relpath in paths:
            claim(kind, [relpath])

    total_bytes = sum(sizes.values())
    accounted = sum(row["bytes"] for row in by_kind.values())
    return {
        "total_bytes": total_bytes,
        "total_files": len(sizes),
        "by_kind": [
            {"kind": kind, "assets": row["assets"], "bytes": row["bytes"]}
            for kind, row in sorted(by_kind.items())
        ],
        # Bytes on disk that NOTHING claims — not an asset, not an avatar, not
        # an emoji or a card thumbnail. Renditions left by a half-failed delete,
        # files from an older layout, or written by something that never
        # recorded them. This is the figure that means "leak"; everything above
        # is tracked, wherever it is tracked from.
        #
        # Never negative — `accounted` only ever sums paths the walk found.
        "untracked_bytes": total_bytes - accounted,
        "untracked_files": len(sizes) - len(seen),
    }


async def media_claims(db) -> tuple[list, dict[str, list[str]]]:
    """Everything in the database that claims a file under the media root.

    Returns `(assets, extras)` in exactly the shape [attribute] takes.

    **One function because two callers must never disagree.** The storage card
    reads this to decide what is a leak; the retention sweep reads it to decide
    what to DELETE. If the sweep's idea of "claimed" were ever narrower than the
    card's, it would remove files the card had just called healthy — and the
    card was already wrong once this way (it read only `media_assets` and
    reported over half a real media root as unaccounted, when emoji and avatars
    were tracked perfectly well in their own tables). That was a bad report; the
    same mistake behind a delete is unrecoverable data loss.

    So a new table with a relpath column is added HERE, once, and both surfaces
    learn about it together.

    Every writer under the media root, and where it records what it wrote — if
    you add one, it belongs in this list AND in the query below:

        process_image      -> media_assets.renditions          (320/800/1600)
        process_animated   -> media_assets.renditions          ("animated")
        audio store        -> media_assets.renditions          ("source")
        file store (.bin)  -> media_assets.renditions          ("source")
        process_avatar     -> users.avatar_path
        process_avatar     -> groups.avatar_path
        process_emoji      -> custom_emoji.image_path
        process_thumbnail  -> link_unwrap_cache.thumbnail_path

    A writer missing from that list writes files the sweep will delete.
    """
    assets = (await db.execute(select(MediaAsset))).scalars().all()
    # Media that is NOT a MediaAsset. Each of these holds a bare relpath in its
    # own table, with no asset row to find it by.
    extras = {
        "emoji": [e for (e,) in await db.execute(select(CustomEmoji.image_path)) if e],
        "avatar": [a for (a,) in await db.execute(select(User.avatar_path)) if a],
        "space avatar": [a for (a,) in await db.execute(select(Group.avatar_path)) if a],
        "link thumbnail": [
            t for (t,) in await db.execute(select(LinkUnwrapCache.thumbnail_path)) if t
        ],
    }
    return assets, extras


def claimed_relpaths(assets, extras: dict[str, list[str]] | None = None) -> set[str]:
    """The flat set of relpaths [media_claims] accounts for.

    What the sweep tests a file against. A set for the same reason
    `rendition_paths` returns one: clamped renditions collapse onto the same
    file, so "800" and "1600" are routinely one path, and anything that treated
    these as a list would be asking a membership question of a bag.
    """
    claimed: set[str] = set()
    for asset in assets:
        claimed |= rendition_paths(asset)
    for paths in (extras or {}).values():
        claimed.update(p for p in paths if p)
    return claimed
