"""A promotion holds a chosen set of messages, fixed when promoted

Revision ID: 0108
Revises: 0107
Create Date: 2026-12-05

    post_promotion_messages  — the messages each promotion holds
    post_promotions          — drops started_at / ends_at

A promotion was a time range over its room that kept growing while the
conversation went on. It is now the messages the promoter chose. Each existing
range becomes the messages it covered: up to its end, or for one still growing,
up to the moment it was promoted, which is what its promoter saw. Deleted
messages are left out, as the card never showed them. A runaway range is cut
at the first 500, the cap the card's reader always had.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0108"
down_revision = "0107"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "post_promotion_messages",
        sa.Column(
            "post_id",
            UUID(as_uuid=True),
            sa.ForeignKey("posts.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "message_id",
            UUID(as_uuid=True),
            sa.ForeignKey("messages.id", ondelete="CASCADE"),
            primary_key=True,
        ),
    )
    op.create_index(
        "ix_post_promotion_messages_message", "post_promotion_messages", ["message_id"]
    )
    op.execute(
        """
        INSERT INTO post_promotion_messages (post_id, message_id)
        SELECT post_id, message_id FROM (
            SELECT pp.post_id, m.id AS message_id,
                   row_number() OVER (PARTITION BY pp.post_id ORDER BY m.created_at) AS n
            FROM post_promotions pp
            JOIN messages m ON m.room_id = pp.room_id
            WHERE m.deleted_at IS NULL
              AND m.created_at >= pp.started_at
              AND m.created_at <= COALESCE(pp.ends_at, pp.created_at)
        ) covered
        WHERE n <= 500
        """
    )
    # The anchor is always one of the promoted messages. One the range no longer
    # reaches (a live promotion whose anchor was said after it was promoted) is
    # added rather than dropped, so no card loses its headline.
    op.execute(
        """
        INSERT INTO post_promotion_messages (post_id, message_id)
        SELECT pp.post_id, pp.anchor_message_id
        FROM post_promotions pp
        WHERE pp.anchor_message_id IS NOT NULL
        ON CONFLICT DO NOTHING
        """
    )
    op.drop_column("post_promotions", "ends_at")
    op.drop_column("post_promotions", "started_at")


def downgrade() -> None:
    op.add_column(
        "post_promotions", sa.Column("started_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "post_promotions", sa.Column("ends_at", sa.DateTime(timezone=True), nullable=True)
    )
    # Back to the narrowest range that covers each set; a promotion with no
    # messages left falls back to the moment it was made.
    op.execute(
        """
        UPDATE post_promotions pp
        SET started_at = COALESCE(r.first_at, pp.created_at),
            ends_at = COALESCE(r.last_at, pp.created_at)
        FROM post_promotions p
        LEFT JOIN (
            SELECT ppm.post_id, min(m.created_at) AS first_at, max(m.created_at) AS last_at
            FROM post_promotion_messages ppm
            JOIN messages m ON m.id = ppm.message_id
            GROUP BY ppm.post_id
        ) r ON r.post_id = p.post_id
        WHERE p.post_id = pp.post_id
        """
    )
    op.alter_column("post_promotions", "started_at", nullable=False)
    op.drop_index("ix_post_promotion_messages_message", table_name="post_promotion_messages")
    op.drop_table("post_promotion_messages")
