"""A group becomes a space that holds channels

Revision ID: 0055
Revises: 0054
Create Date: 2026-08-02

`groups.room_id` made a group exactly one chat channel. This reverses the
pointer — `rooms.group_id` — so a space can hold several, while the instance's
own standing rooms and every DM keep `group_id NULL` and stay the main space.

A group is a way to group channels: the main space belongs to the owner, and
other people can create spaces of their own. Flat, not nested: a space holds channels, never other spaces. One membership
object, one ACL boundary, one level of nav.

**The old column goes,** with no compatibility path: a group whose channels are reachable two
ways is a group whose two ways will disagree. Backfilled first, so every
existing group keeps the room it already had, and a one-channel space is
indistinguishable from what a group was yesterday.

**Reversing the pointer also fixes an ACL leak**. Captures built
their post with `group_id` NULL — meaning *community* — so capturing a private
group's chat republished the transcript to everyone. The right audience is
"whatever the source room belongs to", which was unanswerable while the FK
pointed group→room: you could not get from a room to its group without scanning
every group. Now you can, and captures/routes.py does.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "0055"
down_revision = "0054"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # NULL = a main-space room: an admin-managed standing room, or a DM.
    op.add_column(
        "rooms",
        sa.Column(
            "group_id",
            UUID(as_uuid=True),
            sa.ForeignKey("groups.id", ondelete="CASCADE"),
            nullable=True,
        ),
    )
    # Every channel list is "the rooms of this group", so this is the hot read.
    op.create_index("ix_rooms_group", "rooms", ["group_id"])

    # Carry the existing 1:1 across before dropping the old side.
    op.execute(
        "UPDATE rooms SET group_id = g.id FROM groups g WHERE g.room_id = rooms.id"
    )
    op.drop_column("groups", "room_id")

    # A ceiling on channels per space. Not to be stingy — a space with fifty
    # channels is one nobody can find anything in, and the sidebar is shared
    # with every other space a person belongs to.
    op.add_column(
        "site_settings",
        sa.Column("group_max_channels", sa.Integer(), nullable=False, server_default="10"),
    )


def downgrade() -> None:
    op.drop_column("site_settings", "group_max_channels")

    op.add_column(
        "groups",
        sa.Column(
            "room_id",
            UUID(as_uuid=True),
            sa.ForeignKey("rooms.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    # A group may now hold several channels but the old column holds one, so
    # this is lossy by nature: keep the oldest, which is the one the group was
    # created with and the only one that existed before 0055.
    op.execute(
        """
        UPDATE groups SET room_id = (
            SELECT r.id FROM rooms r
            WHERE r.group_id = groups.id
            ORDER BY r.created_at
            LIMIT 1
        )
        """
    )
    op.drop_index("ix_rooms_group", table_name="rooms")
    op.drop_column("rooms", "group_id")
