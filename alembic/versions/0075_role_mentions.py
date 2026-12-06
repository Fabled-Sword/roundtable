"""Roles can be mentioned, and an operator can say which ones

Revision ID: 0075
Revises: 0074
Create Date: 2026-08-18

`@moderators` needed a way to exist without `@everyone` coming with it. There
is no channel-wide ping, because announcements are already the deliberate
broadcast.

The flag is what keeps those two apart. A role mention reaches the role's
members, which is a bounded audience today because nothing seeds or auto-grants
a role. The day an operator makes a role every member holds, `@thatrole` IS
`@everyone`, and this column is the switch that stops it.

Defaults true: a fresh instance has only roles somebody deliberately created and
deliberately granted, and a feature that appears dead until an admin finds a
toggle is a feature nobody discovers.
"""
from alembic import op
import sqlalchemy as sa

revision = "0075"
down_revision = "0074"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "roles",
        sa.Column("mentionable", sa.Boolean(), nullable=False, server_default=sa.true()),
    )


def downgrade() -> None:
    op.drop_column("roles", "mentionable")
