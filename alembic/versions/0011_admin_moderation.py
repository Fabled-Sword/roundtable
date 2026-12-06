"""admin role + user suspension

Revision ID: 0011
Revises: 0010
Create Date: 2026-06-19

Adds the two columns admin/moderation tooling needs: is_admin (the moderator
role gate) and suspended_at (NULL = active; a timestamp = locked out). The first
admin is bootstrapped from ROUNDTABLE_ADMIN_EMAILS on login/session (see
users.routes), so no manual DB edit is required to stand the instance up.
"""
from alembic import op
import sqlalchemy as sa

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("is_admin", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "users",
        sa.Column("suspended_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("users", "suspended_at")
    op.drop_column("users", "is_admin")
