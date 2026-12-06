"""the animated ceiling becomes two operator settings

Revision ID: 0091
Revises: 0090
Create Date: 2026-08-27

The width an animation is served at, and how much animation may come out of one
upload, were constants in media/images.py. They are a judgement call — "what am
I willing to hand a phone" — and nobody knows the right number for an instance
until real GIFs have gone through it, so they belong where the operator can move
them without a redeploy.

The budget is stored in MEGApixels rather than pixels. The number an operator
reads and types is then 40 rather than 40000000, which is the difference between
a figure someone can reason about and a row of zeroes they will miscount. The
pipeline multiplies it back up at the one place it is used.

Defaults are the constants they replace, so an existing instance behaves
identically until somebody changes something.
"""
from alembic import op
import sqlalchemy as sa

revision = "0091"
down_revision = "0090"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "site_settings",
        sa.Column("animated_max_width", sa.Integer(), nullable=False, server_default="480"),
    )
    op.add_column(
        "site_settings",
        sa.Column("animated_budget_mp", sa.Integer(), nullable=False, server_default="40"),
    )


def downgrade() -> None:
    op.drop_column("site_settings", "animated_budget_mp")
    op.drop_column("site_settings", "animated_max_width")
