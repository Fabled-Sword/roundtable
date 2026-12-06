"""Groups (circles) + group-scoped posts

Revision ID: 0033
Revises: 0032
Create Date: 2026-06-23

A group is an invite/subscribe subset of the community with its own feed + a
linked chat room. Posts carry an optional group_id audience. Adds the
group_added notification kind (the CHECK is dropped and re-added in this same change).
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "0033"
down_revision = "0032"
branch_labels = None
depends_on = None

_KINDS_OLD = (
    "kind IN ('mention', 'comment_on_post', 'reply', 'report', 'appeal', "
    "'achievement', 'handle_request', 'handle_approved', 'handle_rejected')"
)
_KINDS_NEW = (
    "kind IN ('mention', 'comment_on_post', 'reply', 'report', 'appeal', "
    "'achievement', 'handle_request', 'handle_approved', 'handle_rejected', "
    "'group_added')"
)


def upgrade() -> None:
    op.create_table(
        "groups",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("visibility", sa.Text(), nullable=False, server_default="private"),
        sa.Column("surface_in_main_feed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("room_id", UUID(as_uuid=True), sa.ForeignKey("rooms.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("visibility IN ('public', 'private')", name="ck_groups_visibility"),
    )

    op.create_table(
        "group_members",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("group_id", UUID(as_uuid=True), sa.ForeignKey("groups.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.Text(), nullable=False, server_default="member"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("role IN ('owner', 'member')", name="ck_group_members_role"),
        sa.UniqueConstraint("group_id", "user_id", name="uq_group_members_group_user"),
    )
    op.create_index("ix_group_members_group", "group_members", ["group_id"])
    op.create_index("ix_group_members_user", "group_members", ["user_id"])

    # Post audience: NULL = community (main feed); else the group it belongs to.
    op.add_column(
        "posts",
        sa.Column("group_id", UUID(as_uuid=True), sa.ForeignKey("groups.id", ondelete="CASCADE"), nullable=True),
    )
    op.create_index("ix_posts_group", "posts", ["group_id"])

    op.drop_constraint("ck_notifications_kind", "notifications", type_="check")
    op.create_check_constraint("ck_notifications_kind", "notifications", _KINDS_NEW)


def downgrade() -> None:
    op.drop_constraint("ck_notifications_kind", "notifications", type_="check")
    op.create_check_constraint("ck_notifications_kind", "notifications", _KINDS_OLD)
    op.drop_index("ix_posts_group", table_name="posts")
    op.drop_column("posts", "group_id")
    op.drop_index("ix_group_members_user", table_name="group_members")
    op.drop_index("ix_group_members_group", table_name="group_members")
    op.drop_table("group_members")
    op.drop_table("groups")
