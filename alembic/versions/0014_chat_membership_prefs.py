"""chat membership prefs: pin / mute + auto-join rooms

Revision ID: 0014
Revises: 0013
Create Date: 2026-06-20

Per-user-per-room state on room_members (pin_order, muted) and an admin
"everyone is a member" flag on rooms (auto_join).
"""
from alembic import op
import sqlalchemy as sa

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # NULL = unpinned; otherwise the sort index among the user's pinned rooms.
    op.add_column("room_members", sa.Column("pin_order", sa.Integer(), nullable=True))
    op.add_column(
        "room_members",
        sa.Column("muted", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    # Admin "all-users-by-default" room — every user is auto-joined (mandatory).
    op.add_column(
        "rooms",
        sa.Column("auto_join", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("rooms", "auto_join")
    op.drop_column("room_members", "muted")
    op.drop_column("room_members", "pin_order")
