"""An auto-join room gains an audience

Revision ID: 0085
Revises: 0084
Create Date: 2026-08-23

A room's auto-join can be scoped to roles.

`rooms.auto_join` said "everybody is in this room" and could say nothing else.
The only way to build a room for moderators was to hand-add every moderator and
hand-remove each one who stopped being a moderator — a list maintained by
memory, in a system that already knows who the moderators are.

`room_auto_roles` narrows the WHO without changing what the flag means:

    auto_join true, no rows    -> everyone   (exactly today's behaviour)
    auto_join true, some rows  -> holders of ANY of those roles
    auto_join false            -> hand-managed; rows are refused

Nothing to backfill, and that is the reason for this shape rather than a
`room_audience` enum: every existing auto-join room is already an everyone-room,
and an everyone-room is spelled "no rows".

ANY of the roles rather than all. Somebody wears several titles, and a room
requiring two of them at once is a room almost nobody can reach — not what an
operator picking two roles from a list is asking for.

CASCADE from both sides. From the room because a deleted room's audience is
meaningless; from the role because a dangling role_id would be a room whose
audience refers to nothing. The role side has a real hazard behind it — a room
scoped to only that role would lose its last row and, by the rule above, become
an everyone-room. `chat.audience.release_role` runs first and turns such a room
hand-managed instead, so a role deletion can never widen who can read something.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0085"
down_revision = "0084"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "room_auto_roles",
        sa.Column("room_id", UUID(as_uuid=True), sa.ForeignKey("rooms.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role_id", UUID(as_uuid=True), sa.ForeignKey("roles.id", ondelete="CASCADE"), nullable=False),
        sa.PrimaryKeyConstraint("room_id", "role_id", name="pk_room_auto_roles"),
    )
    # Indexed from the role side: "which rooms does deleting this role change?"
    # is the question with a destructive answer, and it is asked on every role
    # delete. The room side is served by the primary key's leading column.
    op.create_index("ix_room_auto_roles_role", "room_auto_roles", ["role_id"])


def downgrade() -> None:
    op.drop_index("ix_room_auto_roles_role", table_name="room_auto_roles")
    op.drop_table("room_auto_roles")
