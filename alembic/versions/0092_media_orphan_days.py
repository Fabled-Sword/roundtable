"""media_orphan_days site setting (default 7)

Revision ID: 0092
Revises: 0091
Create Date: 2026-08-27

How long a file under the media root that NOTHING in the database points at is
kept before the nightly sweep deletes it. 0 = never delete, which is the same
"off" idiom `notification_retention_days` already uses on the same page.

Seven days, matching AUDIO_ORPHAN_DAYS and STAGED_SOURCE_DAYS. The grace is not
politeness — it is the correctness guard. Files are written before the row that
claims them commits, so a sweep with no grace could delete a rendition in the
window between `process_image` writing it and the insert landing. Age is the
only thing that distinguishes "orphaned" from "a second old".
"""
from alembic import op
import sqlalchemy as sa

revision = "0092"
down_revision = "0091"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "site_settings",
        sa.Column("media_orphan_days", sa.Integer(), nullable=False, server_default="7"),
    )


def downgrade() -> None:
    op.drop_column("site_settings", "media_orphan_days")
