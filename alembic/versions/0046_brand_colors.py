"""per-community brand colors

Revision ID: 0046
Revises: 0045
Create Date: 2026-07-14

Optional per-instance brand colors that override the default --fs-accent /
--fs-secondary tokens app-wide. NULL = use the shipped theme defaults.
"""
from alembic import op
import sqlalchemy as sa

revision = "0046"
down_revision = "0045"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("site_settings", sa.Column("brand_accent", sa.Text(), nullable=True))
    op.add_column("site_settings", sa.Column("brand_secondary", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("site_settings", "brand_secondary")
    op.drop_column("site_settings", "brand_accent")
