"""A member can block another member

Revision ID: 0074
Revises: 0073
Create Date: 2026-08-18

The only remedy for someone you'd rather not hear from was asking a moderator to
act community-wide, which is the wrong size of response and put every small
friction on the moderators' desk.

Directional: `blocker_id` stops seeing `blocked_id`, and the reverse direction is
a separate row. One-way follows from
the invisibility requirement — a two-way block announces itself the moment the
blocked member's own messages stop appearing for someone.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0074"
down_revision = "0073"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "blocks",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "blocker_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "blocked_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        # Blocking yourself would quietly hide your own messages from you.
        sa.CheckConstraint("blocker_id <> blocked_id", name="ck_blocks_not_self"),
        sa.UniqueConstraint("blocker_id", "blocked_id", name="uq_blocks_pair"),
    )
    # "Who has this viewer blocked" — asked once per request that renders anyone
    # else's content, so it is the index that matters.
    op.create_index("ix_blocks_blocker", "blocks", ["blocker_id"])


def downgrade() -> None:
    op.drop_index("ix_blocks_blocker", table_name="blocks")
    op.drop_table("blocks")
