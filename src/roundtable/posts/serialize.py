from roundtable.models.group import Group
from roundtable.models.post import Post
from roundtable.models.user import User


def serialize_post(
    post: Post,
    author: User | None,
    *,
    reactions: list | None = None,
    removed_by: User | None = None,
    group: Group | None = None,
    tags: list[str] | None = None,
    promotion: dict | None = None,
    origin: dict | None = None,
) -> dict:
    """Shared post shape for the create response, post-detail, and the feed.

    A removed (soft-deleted) post is only serialized for the author or a
    moderator — callers exclude it otherwise — and carries removed_by/_at so the
    client can render the muted "removed" treatment.

    `group` is the post's group (when group_id is set) so the client can attribute
    a surfaced group post / announcement in the main feed.
    """
    removed = post.deleted_at is not None
    return {
        "id": str(post.id),
        "author": author.to_public_dict() if author else None,
        # Audience: null = community post; else the group it belongs to.
        "group_id": str(post.group_id) if post.group_id else None,
        # Compact group attribution for feed cards (null for community posts).
        "group": (
            {"id": str(group.id), "name": group.name, "visibility": group.visibility}
            if group is not None
            else None
        ),
        # Moderator broadcast — the one post that reaches the whole community's
        # main feed regardless of membership or mute.
        "is_announcement": post.is_announcement,
        "body_html": post.body_html,
        "body_json": post.body_json,  # canonical doc — lets the author re-open it in the editor
        "reactions": [] if removed else (reactions or []),
        "edited": post.edited_at is not None,
        "removed": removed,
        "removed_at": post.deleted_at.isoformat() if removed else None,
        "removed_by": removed_by.to_public_dict() if (removed and removed_by) else None,
        "created_at": post.created_at.isoformat(),
        "last_activity_at": post.last_activity_at.isoformat(),
        # PURPOSE labels — what this thread is about. Freeform, normalized;
        # drives the chips and the tag-filtered stream.
        "tags": tags or [],
        # ORIGIN label — which channel this landed from, or null when it was
        # authored straight into the stream. The two axes together are what make
        # the stream skimmable.
        "origin": origin,
        # The room slice this promotion names: origin label, anchor message,
        # transcript preview, live flag. Every post has one — a post IS a
        # promoted message — so a null here means the row is broken, not that
        # it's some other kind of post.
        "promotion": promotion,
    }
