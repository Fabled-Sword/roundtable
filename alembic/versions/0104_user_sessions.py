"""Server-side sessions: one row per signed-in device

Revision ID: 0104
Revises: 0103
Create Date: 2026-10-17

The session cookie used to carry only the user id, signed, so the server could
neither list a person's sessions nor end one. Each cookie now also carries a
random token, and this table holds its SHA-256 (models/user_session.py).

A cookie from before this migration has no token and is signed out on its next
request. That is the one cost of deploying it, accepted rather than adopting
those cookies: an adopted cookie would survive a password reset that was meant
to end it.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0104"
down_revision = "0103"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "user_sessions",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False, unique=True),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("user_agent", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_user_sessions_user", "user_sessions", ["user_id"])


def downgrade():
    op.drop_index("ix_user_sessions_user", table_name="user_sessions")
    op.drop_table("user_sessions")
