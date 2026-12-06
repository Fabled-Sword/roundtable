"""moderation: content revisions + reports + deleted_by + report notif kind

Revision ID: 0021
Revises: 0020
Create Date: 2026-06-21

Edit history (content_revisions) and user reports (reports) over the four content
types via the polymorphic target_type/target_id pattern (no FK; CHECK whitelist,
like reactions/mentions). deleted_by_id records who removed an item. Adds the
'report' notification kind (the CHECK is dropped and re-added in this same change).
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None

_TARGETS = "('post', 'comment', 'message', 'forum_post')"


def upgrade() -> None:
    op.create_table(
        "content_revisions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("target_type", sa.Text(), nullable=False),
        sa.Column("target_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("body_json", postgresql.JSONB(), nullable=False),
        sa.Column("body_html", sa.Text(), nullable=False),
        sa.Column(
            "author_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(f"target_type IN {_TARGETS}", name="ck_content_revisions_target_type"),
    )
    op.create_index("ix_content_revisions_target", "content_revisions", ["target_type", "target_id"])

    op.create_table(
        "reports",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("target_type", sa.Text(), nullable=False),
        sa.Column("target_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "reporter_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("category", sa.Text(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False, server_default="open"),
        sa.Column(
            "resolved_by_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(f"target_type IN {_TARGETS}", name="ck_reports_target_type"),
        sa.CheckConstraint(
            "category IN ('spam', 'harassment', 'inappropriate', 'misinformation', 'other')",
            name="ck_reports_category",
        ),
        sa.CheckConstraint("status IN ('open', 'resolved', 'dismissed')", name="ck_reports_status"),
    )
    op.create_index("ix_reports_status", "reports", ["status"])
    op.create_index("ix_reports_target", "reports", ["target_type", "target_id"])

    # Accountability: who removed an item (author on self-delete, mod otherwise).
    for table in ("posts", "comments", "messages", "forum_posts"):
        op.add_column(
            table,
            sa.Column(
                "deleted_by_id",
                postgresql.UUID(as_uuid=True),
                sa.ForeignKey("users.id", ondelete="SET NULL"),
                nullable=True,
            ),
        )

    # New 'report' notification kind (the CHECK is dropped and re-added in this same change).
    op.drop_constraint("ck_notifications_kind", "notifications", type_="check")
    op.create_check_constraint(
        "ck_notifications_kind",
        "notifications",
        "kind IN ('mention', 'comment_on_post', 'reply', 'report')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_notifications_kind", "notifications", type_="check")
    op.create_check_constraint(
        "ck_notifications_kind",
        "notifications",
        "kind IN ('mention', 'comment_on_post', 'reply')",
    )
    for table in ("forum_posts", "messages", "comments", "posts"):
        op.drop_column(table, "deleted_by_id")
    op.drop_index("ix_reports_target", table_name="reports")
    op.drop_index("ix_reports_status", table_name="reports")
    op.drop_table("reports")
    op.drop_index("ix_content_revisions_target", table_name="content_revisions")
    op.drop_table("content_revisions")
