"""chat_bursts + content_scores carries chat bursts

Revision ID: 0049
Revises: 0048
Create Date: 2026-07-31

A *burst* is a lively stretch of a room's conversation that the engagement job
found on its own — the machine half of a capture. Captures answer "a human
named this"; bursts answer "this was worth naming, and you weren't there."

Bursts need an identity of their own because `content_scores.target_id` is a
UUID and a conversation slice has no natural one: it is `(room, started_at,
ends_at)`. This table supplies that identity and caches the slice's shape
(counts + liveliness) so ranking a page of them costs one query rather than a
re-walk of every room's history.

Deliberately NOT stored here: whether a burst has been captured. That is
derived at read time by overlapping against `post_captures`, because the same
stretch can be captured, the capture deleted, or its range redrawn — a cached
flag would go stale in all three cases while the overlap query is always right.

`content_scores.target_type` is gated by a CHECK whitelist, so the
constraint is DROPped and re-ADDed with the widened set in this same change.
Precedent: 0026 widened it for `forum_thread`, 0039 narrowed it back to posts.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "0049"
down_revision = "0048"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "chat_bursts",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "room_id",
            UUID(as_uuid=True),
            sa.ForeignKey("rooms.id", ondelete="CASCADE"),
            nullable=False,
        ),
        # The slice, as timestamps rather than endpoint message ids — same
        # reasoning as post_captures: a soft-deleted endpoint would otherwise
        # corrupt the range.
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        # NULL while the conversation is still going; the job fills it in once a
        # tempo-relative gap closes the session.
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "anchor_message_id",
            UUID(as_uuid=True),
            sa.ForeignKey("messages.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("message_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("participants", sa.Integer(), nullable=False, server_default="0"),
        # session_score(): how much this stretch is worth surfacing at all,
        # weighted toward breadth of participation over raw volume.
        sa.Column("liveliness", sa.Float(), nullable=False, server_default="0"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    # The job re-runs every few hours and must recognise a burst it already
    # recorded rather than duplicating it; a session's start is what stays fixed
    # as it grows, so that is the upsert key.
    op.create_unique_constraint("uq_chat_bursts_slice", "chat_bursts", ["room_id", "started_at"])
    op.create_index("ix_chat_bursts_room_started", "chat_bursts", ["room_id", "started_at"])

    op.drop_constraint("ck_content_scores_target_type", "content_scores", type_="check")
    op.create_check_constraint(
        "ck_content_scores_target_type",
        "content_scores",
        "target_type IN ('post', 'chat_burst')",
    )


def downgrade() -> None:
    # Bursts are the only holder of the widened target_type, so they have to go
    # before the constraint narrows back or the re-ADD fails on live rows.
    op.execute("DELETE FROM content_scores WHERE target_type = 'chat_burst'")
    op.drop_constraint("ck_content_scores_target_type", "content_scores", type_="check")
    op.create_check_constraint(
        "ck_content_scores_target_type", "content_scores", "target_type IN ('post')"
    )
    op.drop_index("ix_chat_bursts_room_started", table_name="chat_bursts")
    op.drop_constraint("uq_chat_bursts_slice", "chat_bursts", type_="unique")
    op.drop_table("chat_bursts")
