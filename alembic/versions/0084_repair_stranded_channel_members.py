"""Put back everyone who left a channel they could never rejoin

Revision ID: 0084
Revises: 0083
Create Date: 2026-08-23

A space's channels come WITH the space — `groups.routes._add_to_channels` has
said so since spaces existed:

    "Membership is of the SPACE, not of individual channels — someone let into
     a group should find its rooms already there rather than having to hunt for
     them. Per-channel quiet is what `RoomMember.notify_level` is for."

That was only ever enforced on the way in. `DELETE /api/chat/rooms/<id>/membership`
refused exactly one thing — `room.auto_join` — and a space's channel has
auto_join false, so a member could drop one channel out of a space they still
belonged to. Nothing re-adds anybody: `_add_to_channels` runs at group-join and
at channel creation and nowhere else. The channel vanished from their rail
permanently, and no surface in either client offers a way back.

The route is closed in the same change. This repairs what it already let
through, because closing a door does not let back in the people already outside
it. Every group member gets a row for every channel of their space they are
missing.

Deliberately silent — no `room_added` notification, once those exist. "You have
been added to #general" about a room somebody left months ago is a notification
about a bug, not about their membership.

Not reversible, and that is honest rather than lazy: the rows this creates are
indistinguishable from the ones a normal join creates, which is the point. A
downgrade that deleted "the ones 0084 added" would have to guess, and guessing
wrong means removing somebody who belongs.
"""
from alembic import op

revision = "0084"
down_revision = "0083"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # `notify_level` and `created_at` come from their column defaults; `role`
    # is 'member' explicitly, because a room admin is a thing somebody was
    # made, never a thing a repair should hand out.
    op.execute(
        """
        INSERT INTO room_members (id, room_id, user_id, role)
        SELECT gen_random_uuid(), r.id, gm.user_id, 'member'
        FROM group_members gm
        JOIN rooms r ON r.group_id = gm.group_id
        WHERE NOT EXISTS (
            SELECT 1 FROM room_members rm
            WHERE rm.room_id = r.id AND rm.user_id = gm.user_id
        )
        """
    )


def downgrade() -> None:
    """Nothing to undo — see the note above."""
