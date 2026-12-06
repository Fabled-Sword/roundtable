"""chat character badges: member_stats.chat_chars + seeded chat badges

Revision ID: 0027
Revises: 0026
Create Date: 2026-06-22

Chat's only engagement mechanic is cosmetic: badges for sheer volume of
characters typed in chat, for fun. Chat feeds
nothing else (not streaks/standing/pulse/resonance). Adds the per-member counter
and seeds the funny threshold badges.
"""
import uuid

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0027"
down_revision = "0026"
branch_labels = None
depends_on = None

_CHAT_BADGES = [
    ("chat-1k", "Warming Up", "Typed 1,000 characters in chat.", "⌨️", "#8B7355", "chat"),
    ("chat-10k", "Chatterbox", "Typed 10,000 characters in chat.", "💬", "#4A5D7E", "chat"),
    ("chat-100k", "Motormouth", "Typed 100,000 characters in chat.", "🗣️", "#6B5B95", "chat"),
    ("chat-1m", "Filibuster", "Typed a million characters in chat. Touch grass.", "📜", "#C04A1F", "chat"),
]


def upgrade() -> None:
    op.add_column(
        "member_stats",
        sa.Column("chat_chars", sa.Integer(), nullable=False, server_default="0"),
    )
    badges = sa.table(
        "badges",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("key", sa.Text),
        sa.column("name", sa.Text),
        sa.column("description", sa.Text),
        sa.column("icon", sa.Text),
        sa.column("color", sa.Text),
        sa.column("category", sa.Text),
        sa.column("is_auto", sa.Boolean),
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
            for key, name, desc, icon, color, category in _CHAT_BADGES
        ],
    )


def downgrade() -> None:
    op.execute("DELETE FROM badges WHERE key IN ('chat-1k', 'chat-10k', 'chat-100k', 'chat-1m')")
    op.drop_column("member_stats", "chat_chars")
