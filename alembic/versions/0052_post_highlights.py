"""post_highlights — the human path into the review surface

Revision ID: 0052
Revises: 0051
Create Date: 2026-08-01

The review surface ("while you were away") has had exactly one way in since
0049: the engagement job notices a stretch of chat was lively. That is the
organic half. This table is the other half — someone responsible for a corner of
the community saying "this one is worth your time."

There is deliberately no third way in. A member cannot elevate their own post,
which is the whole point: moderators should never spend their time tearing down
things people promoted at themselves.

What actually bounds abuse here is not the permission check but REACH. A
highlight is only visible where the post already is — a community post to
everyone, a group post to that group's non-muted members — so the worst a
self-appointed group owner can manage is highlighting into a group nobody
joined. See `posts/audience.py::pushable_to`.

`expires_at` is NOT NULL on purpose. A highlight that had to be taken down by
hand would recreate the chore this feature is meant to avoid; the default
outcome is that it falls off by itself. Read paths filter on it, so expiry needs
no sweep job to be correct.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "0052"
down_revision = "0051"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "post_highlights",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        # CASCADE: removing a post takes its highlight with it, so a deleted
        # post can never linger in the review surface.
        sa.Column(
            "post_id",
            UUID(as_uuid=True),
            sa.ForeignKey("posts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        # SET NULL: the record of WHAT was highlighted outlives the account that
        # did it — attribution degrades to "a moderator", it doesn't vanish.
        sa.Column(
            "highlighted_by",
            UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        # Optional, shown verbatim on the card. A surface that can't say why
        # something is in front of you is the thing people distrust about feeds.
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        # One highlight per post: re-highlighting is not a way to stack weight.
        sa.UniqueConstraint("post_id", name="uq_post_highlights_post"),
    )
    # The read path is always "active right now", so expiry leads the index.
    op.create_index("ix_post_highlights_expires", "post_highlights", ["expires_at"])


def downgrade() -> None:
    op.drop_index("ix_post_highlights_expires", table_name="post_highlights")
    op.drop_table("post_highlights")
