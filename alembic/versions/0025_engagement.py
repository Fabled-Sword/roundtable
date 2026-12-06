"""engagement engine: member_stats, content_scores, badges, user_badges

Revision ID: 0025
Revises: 0024
Create Date: 2026-06-22

The Pulse + Achievements engine. `member_stats` holds per-member standing/level/
streaks (visible game layer) + hidden decaying pulse; `content_scores` holds the
per-post resonance aggregate that surfaces what the community likes (never shown
as a number, never a ranking of people). `badges` is an admin-extensible catalog
(built-in auto badges seeded here; admins add custom ones); `user_badges` records
earned badges (awarded_by_id NULL = system/auto). Adds the 'achievement'
notification kind (the CHECK is dropped and re-added in this same change).
"""
import uuid

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None


# Built-in auto-awarded badges. Keys are referenced by engagement/badges.py.
_BUILTIN_BADGES = [
    ("streak-7", "Week-Long", "Active seven days in a row.", "🔥", "#8B7355", "streak"),
    ("streak-30", "Monthlong", "Active thirty days in a row.", "🔥", "#C04A1F", "streak"),
    ("level-5", "Regular", "Reached level 5.", "⭐", "#4A5D7E", "level"),
    ("level-10", "Pillar", "Reached level 10.", "🏛️", "#4A5D3F", "level"),
    ("taste-maker", "Taste-Maker", "Spotted what the community loved before it took off.", "🔮", "#6B5B95", "resonance"),
]


def upgrade() -> None:
    op.create_table(
        "member_stats",
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("standing_score", sa.Float(), nullable=False, server_default="0"),
        sa.Column("level", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("current_streak", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("longest_streak", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_active_on", sa.Date(), nullable=True),
        sa.Column("pulse_score", sa.Float(), nullable=False, server_default="0"),
        sa.Column("pulse_norm", sa.Float(), nullable=False, server_default="0"),
        sa.Column("taste_points", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "content_scores",
        sa.Column("target_type", sa.Text(), primary_key=True),
        sa.Column("target_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("hot_score", sa.Float(), nullable=False, server_default="0"),
        sa.Column("tasted_done", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("last_engaged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("target_type IN ('post')", name="ck_content_scores_target_type"),
    )
    op.create_index("ix_content_scores_hot", "content_scores", ["hot_score"])

    badges = op.create_table(
        "badges",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("key", sa.Text(), nullable=False, unique=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("icon", sa.Text(), nullable=False, server_default="🏅"),
        sa.Column("color", sa.Text(), nullable=False, server_default="#4A5D7E"),
        sa.Column("category", sa.Text(), nullable=False, server_default="custom"),
        sa.Column("is_auto", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.bulk_insert(
        badges,
        [
            {
                "id": uuid.uuid4(),
                "key": key,
                "name": name,
                "description": desc,
                "icon": icon,
                "color": color,
                "category": category,
                "is_auto": True,
            }
            for key, name, desc, icon, color, category in _BUILTIN_BADGES
        ],
    )

    op.create_table(
        "user_badges",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "badge_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("badges.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "awarded_by_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("awarded_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("user_id", "badge_id", name="uq_user_badges_unique"),
    )
    op.create_index("ix_user_badges_user", "user_badges", ["user_id"])

    # Add the 'achievement' notification kind (badge earned / level up).
    op.drop_constraint("ck_notifications_kind", "notifications", type_="check")
    op.create_check_constraint(
        "ck_notifications_kind",
        "notifications",
        "kind IN ('mention', 'comment_on_post', 'reply', 'report', 'appeal', 'achievement')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_notifications_kind", "notifications", type_="check")
    op.create_check_constraint(
        "ck_notifications_kind",
        "notifications",
        "kind IN ('mention', 'comment_on_post', 'reply', 'report', 'appeal')",
    )
    op.drop_index("ix_user_badges_user", table_name="user_badges")
    op.drop_table("user_badges")
    op.drop_table("badges")
    op.drop_index("ix_content_scores_hot", table_name="content_scores")
    op.drop_table("content_scores")
    op.drop_table("member_stats")
