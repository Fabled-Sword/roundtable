"""remove cosmetic chat-character badges + member_stats.chat_chars

Revision ID: 0041
Revises: 0040
Create Date: 2026-06-27

Chat already feeds the unified engagement level via the presence streak (WS
connect → touch_active_day → standing → level). The separate `chat_chars`
counter and its cosmetic volume badges were a redundant parallel track that
mildly rewarded chat verbosity — exactly what the engagement design wanted to
avoid. Removed (the old path is deleted, not kept beside the new one). Reverses migration 0027.

CORRECTION (2026-10-16): the premise above was false. `touch_active_day` only
ever wrote the streak fields; standing never read them, so from this migration
until 2026-10-16 ordinary chat earned no standing at all. Chat now counts by
the character in `engagement/jobs.py::_standing_raw`, and character badges
return as a tiered track. This migration is history and runs
as written.
"""
import uuid

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0041"
down_revision = "0040"
branch_labels = None
depends_on = None

# Mirror of 0027's seed, so downgrade restores it exactly.
_CHAT_BADGES = [
    ("chat-1k", "Warming Up", "Typed 1,000 characters in chat.", "⌨️", "#8B7355", "chat"),
    ("chat-10k", "Chatterbox", "Typed 10,000 characters in chat.", "💬", "#4A5D7E", "chat"),
    ("chat-100k", "Motormouth", "Typed 100,000 characters in chat.", "🗣️", "#6B5B95", "chat"),
    ("chat-1m", "Filibuster", "Typed a million characters in chat. Touch grass.", "📜", "#C04A1F", "chat"),
]


def upgrade() -> None:
    op.execute(
        "DELETE FROM user_badges WHERE badge_id IN "
        "(SELECT id FROM badges WHERE key IN ('chat-1k', 'chat-10k', 'chat-100k', 'chat-1m'))"
    )
    op.execute("DELETE FROM badges WHERE key IN ('chat-1k', 'chat-10k', 'chat-100k', 'chat-1m')")
    op.drop_column("member_stats", "chat_chars")


def downgrade() -> None:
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
