"""link_unwrap_cache.og_image_{width,height} — for hero vs compact card layout

Revision ID: 0030
Revises: 0029
Create Date: 2026-06-23

Source og:image pixel dimensions (pre-resize), captured during unwrap so the
renderer can show a big "hero" card for substantial images and a compact side
thumbnail otherwise. Nullable — rows cached before this fall back to compact.
"""
from alembic import op
import sqlalchemy as sa

revision = "0030"
down_revision = "0029"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("link_unwrap_cache", sa.Column("og_image_width", sa.Integer(), nullable=True))
    op.add_column("link_unwrap_cache", sa.Column("og_image_height", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("link_unwrap_cache", "og_image_height")
    op.drop_column("link_unwrap_cache", "og_image_width")
