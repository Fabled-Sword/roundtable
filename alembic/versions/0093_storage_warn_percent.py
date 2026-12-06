"""storage_warn_percent site setting (default 80)

Revision ID: 0093
Revises: 0092
Create Date: 2026-08-27

How full the disk holding the media root has to be before the storage card
stops merely reporting and starts warning. 80% by default.

A setting rather than a constant because the card reports the whole FILESYSTEM,
so the right answer is a property of the box and not of this application —
80% of 15 TB is three terabytes of headroom, 80% of a 32 GB VPS is six. So it is
a defensible default that moves without a redeploy.

0 = never warn. The same "off" idiom notification_retention_days and
media_orphan_days already use on this page.

Replaces a hard-coded 0.9 in AdminView.vue that nothing surfaced and nobody
chose.
"""
from alembic import op
import sqlalchemy as sa

revision = "0093"
down_revision = "0092"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "site_settings",
        sa.Column("storage_warn_percent", sa.Integer(), nullable=False, server_default="80"),
    )


def downgrade() -> None:
    op.drop_column("site_settings", "storage_warn_percent")
