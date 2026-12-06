"""chat pinned messages: messages.pinned_at + pinned_by

Revision ID: 0016
Revises: 0015
Create Date: 2026-06-20

Room-admins / site-admins can pin notable messages. pinned_by SET NULL so a
removed user doesn't drop the pin; a partial index keeps the per-room pinned
lookup cheap.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("messages", sa.Column("pinned_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "messages",
        sa.Column("pinned_by", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_messages_pinned_by",
        "messages",
        "users",
        ["pinned_by"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_messages_pinned",
        "messages",
        ["room_id", "pinned_at"],
        postgresql_where=sa.text("pinned_at IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_messages_pinned", table_name="messages")
    op.drop_constraint("fk_messages_pinned_by", "messages", type_="foreignkey")
    op.drop_column("messages", "pinned_by")
    op.drop_column("messages", "pinned_at")
