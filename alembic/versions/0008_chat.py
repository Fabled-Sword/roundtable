"""chat

Revision ID: 0008
Revises: 0007
Create Date: 2026-06-19

In-house chat (built in, not Matrix): rooms, room_members (membership +
last_read_at receipts), messages (shared render + body_search tsvector). Also
widens the reactions/mentions polymorphic CHECK whitelists to include 'message'
so chat reuses the existing reaction + mention machinery.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR, UUID

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

_BODY_SEARCH = "to_tsvector('english', regexp_replace(coalesce(body_html, ''), '<[^>]+>', ' ', 'g'))"


def upgrade() -> None:
    op.create_table(
        "rooms",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=True),
        sa.Column("created_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("kind IN ('dm', 'standing')", name="ck_rooms_kind"),
    )

    op.create_table(
        "room_members",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("room_id", UUID(as_uuid=True), sa.ForeignKey("rooms.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.Text(), nullable=False, server_default="member"),
        sa.Column("last_read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("role IN ('member', 'admin')", name="ck_room_member_role"),
        sa.UniqueConstraint("room_id", "user_id", name="uq_room_member"),
    )
    op.create_index("ix_room_members_user", "room_members", ["user_id"])
    op.create_index("ix_room_members_room", "room_members", ["room_id"])

    op.create_table(
        "messages",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("room_id", UUID(as_uuid=True), sa.ForeignKey("rooms.id", ondelete="CASCADE"), nullable=False),
        sa.Column("author_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("body_json", JSONB(), nullable=False),
        sa.Column("body_html", sa.Text(), nullable=False),
        sa.Column("body_search", TSVECTOR(), sa.Computed(_BODY_SEARCH, persisted=True)),
        sa.Column("edited_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_messages_room", "messages", ["room_id", "created_at"])
    op.create_index("ix_messages_body_search", "messages", ["body_search"], postgresql_using="gin")

    # Widen the polymorphic whitelists so chat reuses reactions + mentions.
    op.drop_constraint("ck_reactions_target_type", "reactions", type_="check")
    op.create_check_constraint(
        "ck_reactions_target_type", "reactions", "target_type IN ('post', 'comment', 'message')"
    )
    op.drop_constraint("ck_mentions_source_type", "mentions", type_="check")
    op.create_check_constraint(
        "ck_mentions_source_type", "mentions", "source_type IN ('post', 'comment', 'message')"
    )


def downgrade() -> None:
    op.drop_constraint("ck_mentions_source_type", "mentions", type_="check")
    op.create_check_constraint("ck_mentions_source_type", "mentions", "source_type IN ('post', 'comment')")
    op.drop_constraint("ck_reactions_target_type", "reactions", type_="check")
    op.create_check_constraint("ck_reactions_target_type", "reactions", "target_type IN ('post', 'comment')")

    op.drop_table("messages")
    op.drop_table("room_members")
    op.drop_table("rooms")
