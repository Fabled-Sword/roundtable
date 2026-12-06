"""Who is in a photo, with a remove that stays removed

Revision ID: 0064
Revises: 0063
Create Date: 2026-08-06

Members can name the people in a photo.

Adds `photo_people` — the second way a photo reaches a profile, and the first
one *other people* control. The profile gallery answers "what did this
person post"; this answers "where does this person appear", which is a claim
made about them rather than by them.

**Not called `photo_tags`.** `tags` / `post_tags` already mean the purpose
labels on threads, and two things called tags would collide in the code and on
the same screens. Schema and code say people; the UI says "Who's in this photo".

**`removed_at` is a tombstone, not tidiness.** "In photos" is visible to
visitors and removable by you, so the entire consent story rests on the remove
being permanent. The unique constraint spans removed rows precisely so
that a re-add collides with the tombstone; a hard delete would let whoever
added you put you straight back, and "remove" would mean nothing. There is
deliberately no way to undo a removal: that asymmetry IS the feature.

**Partial indexes.** Both read paths — one person's entries ("In photos") and
one photo's entries ("who's in this photo") — only ever want live rows, and the
tombstones are expected to accumulate forever.

**No backfill.** Nothing to derive: nobody has ever recorded who is in a photo.

Widens the notification-kind whitelist with `photo_tag` (dropped and re-added in
this same change). There is no kind for the removal — being taken out of a photo
is nobody's news but yours, and telling the person who added you would make
removing yourself feel like an accusation.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "0064"
down_revision = "0063"
branch_labels = None
depends_on = None

_KINDS_OLD = (
    "kind IN ('mention', 'comment_on_post', 'reply', 'report', 'appeal', "
    "'achievement', 'handle_request', 'handle_approved', 'handle_rejected', "
    "'group_added', 'group_invite', 'group_join_request', 'group_join_approved')"
)
_KINDS_NEW = (
    "kind IN ('mention', 'comment_on_post', 'reply', 'report', 'appeal', "
    "'achievement', 'handle_request', 'handle_approved', 'handle_rejected', "
    "'group_added', 'group_invite', 'group_join_request', "
    "'group_join_approved', 'photo_tag')"
)


def upgrade() -> None:
    op.create_table(
        "photo_people",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "media_asset_id",
            UUID(as_uuid=True),
            sa.ForeignKey("media_assets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        # The person in the photo. CASCADE — when the account goes there is
        # nobody left for the claim to be about.
        sa.Column(
            "user_id",
            UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        # Who made the claim. SET NULL, not CASCADE: a deleted account must not
        # take other people's entries with it.
        sa.Column(
            "added_by",
            UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "removed_by",
            UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        # Spans tombstones on purpose — this is what a re-add hits. In the
        # database rather than a SELECT-then-INSERT in the route, because two
        # concurrent adds would both pass that check.
        sa.UniqueConstraint("media_asset_id", "user_id", name="uq_photo_person"),
    )
    op.create_index(
        "ix_photo_people_user",
        "photo_people",
        ["user_id", "created_at"],
        postgresql_where=sa.text("removed_at IS NULL"),
    )
    op.create_index(
        "ix_photo_people_asset",
        "photo_people",
        ["media_asset_id"],
        postgresql_where=sa.text("removed_at IS NULL"),
    )

    op.drop_constraint("ck_notifications_kind", "notifications", type_="check")
    op.create_check_constraint("ck_notifications_kind", "notifications", _KINDS_NEW)


def downgrade() -> None:
    # Drop rows the narrower whitelist would reject, or the ADD fails.
    op.execute("DELETE FROM notifications WHERE kind = 'photo_tag'")
    op.drop_constraint("ck_notifications_kind", "notifications", type_="check")
    op.create_check_constraint("ck_notifications_kind", "notifications", _KINDS_OLD)

    op.drop_index("ix_photo_people_asset", table_name="photo_people")
    op.drop_index("ix_photo_people_user", table_name="photo_people")
    op.drop_table("photo_people")
