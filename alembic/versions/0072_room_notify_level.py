"""room_members.muted becomes notify_level (all | mentions | none)

Revision ID: 0072
Revises: 0071
Create Date: 2026-08-16

A boolean offered the choice between drowning and going deaf. The level adds
the middle setting people actually want in a busy channel, and adds `all` —
which is new capability, because before this the app pushed for mentions and
nothing else, whatever the member preferred.

Mapping: muted=true → 'none' (their silence is preserved exactly), everything
else → 'mentions', which is what the code did for them already. Nobody's
notifications change on deploy.
"""
from alembic import op
import sqlalchemy as sa

revision = "0072"
down_revision = "0071"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "room_members",
        sa.Column("notify_level", sa.Text(), nullable=False, server_default="mentions"),
    )
    op.execute("UPDATE room_members SET notify_level = 'none' WHERE muted IS TRUE")
    op.create_check_constraint(
        "ck_room_member_notify_level",
        "room_members",
        "notify_level IN ('all', 'mentions', 'none')",
    )
    op.drop_column("room_members", "muted")


def downgrade() -> None:
    op.add_column(
        "room_members",
        sa.Column("muted", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.execute("UPDATE room_members SET muted = TRUE WHERE notify_level = 'none'")
    op.drop_constraint("ck_room_member_notify_level", "room_members", type_="check")
    op.drop_column("room_members", "notify_level")
