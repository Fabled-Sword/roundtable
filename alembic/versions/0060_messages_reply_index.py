"""Index the downward reply edge

Revision ID: 0060
Revises: 0059
Create Date: 2026-08-04

`messages.reply_to_id` has always been read UPWARD — given a reply, show the
message it quotes — and that direction is a primary-key lookup, so it never
needed help.

Gathering a message's replies reads it DOWNWARD, and that direction had no
index at all. It runs once per message page (the reply counts) and again per
expand, so a sequential scan of `messages` was about to become the most
frequent query in the room view.

Partial: most messages are not replies, so indexing only the rows that are
keeps it a fraction of the size for exactly the rows the query wants.
"""
from alembic import op

revision = "0060"
down_revision = "0059"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_messages_reply_to",
        "messages",
        ["reply_to_id"],
        postgresql_where="reply_to_id IS NOT NULL",
    )


def downgrade() -> None:
    op.drop_index("ix_messages_reply_to", table_name="messages")
