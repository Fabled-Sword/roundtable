"""user status line: users.status_text

Revision ID: 0017
Revises: 0016
Create Date: 2026-06-20

A short, user-settable "current thought / activity" shown on the member rail
and profile. Free text, nullable; the API caps length.
"""
from alembic import op
import sqlalchemy as sa

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("status_text", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "status_text")
