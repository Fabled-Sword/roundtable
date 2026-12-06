"""Rooms get an order somebody chose

Revision ID: 0083
Revises: 0082
Create Date: 2026-08-23

A channel had no ordering column. Only `room_members.pin_order`, which is one
person's own arrangement and only covers what they pinned — so the answer to
"what order are the channels in" was whatever each client decided on its own.
The web read `rooms.updated_at DESC`, which nothing touches when a message
lands, so it was creation order wearing a recency label. The phone gave up and
sorted alphabetically, and wrote the missing column into a comment:

    "Alphabetical because rooms carry no ordering column: only `pinOrder`,
     which is per-person and only covers pinned rooms."

This is that column. Not a preference — the arrangement is the same for
everybody: an admin sets the sidebar order for all members. A per-admin sort
would be an order nobody else can see, and the whole value of a fixed order is
that a member can point at a channel without reading the list first.

Ordering is WITHIN a space. `group_id` already partitions rooms into the main
space and each group's channels, and no surface ever interleaves them, so one
column serves both rather than one per scope.

The backfill numbers channels by `created_at`, the same rule new channels follow from here on: a room appends to the end of
its space when it is made. So the seeded order is not a one-off convention that
the app then abandons; it is the order the column would already hold if it had
existed since the first channel was created.

It does mean the first render after this migration differs from the last render
before it, because both clients were sorting by name on their own. That is a
one-time move, into an order somebody can then change — which is the point.

DMs keep 0. They are not places, they have no fixed home in a list, and the one
who just spoke is the one you want — recency is right for a person and wrong for
a room.
"""
import sqlalchemy as sa
from alembic import op

revision = "0083"
down_revision = "0082"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "rooms",
        sa.Column("position", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )
    # Numbered within each space (PARTITION BY group_id), oldest first — the
    # order these channels would already be in if the column had existed when
    # they were made.
    op.execute(
        """
        UPDATE rooms SET position = ranked.rn
        FROM (
            SELECT id,
                   ROW_NUMBER() OVER (
                       PARTITION BY group_id ORDER BY created_at, id
                   ) AS rn
            FROM rooms
            WHERE kind = 'standing'
        ) AS ranked
        WHERE rooms.id = ranked.id
        """
    )
    op.create_index("ix_rooms_group_position", "rooms", ["group_id", "position"])


def downgrade() -> None:
    op.drop_index("ix_rooms_group_position", table_name="rooms")
    op.drop_column("rooms", "position")
