"""Lifetime counters behind the badge tracks

Revision ID: 0102
Revises: 0101
Create Date: 2026-10-16

Five columns on `member_stats`, one per new track:

    chat_chars       — characters written in chat (Words)
    active_days      — days you showed up, cumulative (Days here)
    years_here       — whole years since joining (Anniversary)
    lifted           — promotions holding something you said (Lifted)
    reactions_given  — reactions you have put on others' words (Appreciator)

No backfill here. The engagement job derives all of them from full history on
its next pass, and raises `active_days` to at least the number of days you
wrote something — so the cost lands in the background job on the live table,
not in a migration CI runs against an empty one.
"""
import sqlalchemy as sa
from alembic import op

revision = "0102"
down_revision = "0101"
branch_labels = None
depends_on = None

_COLUMNS = (
    ("chat_chars", sa.BigInteger()),
    ("active_days", sa.Integer()),
    ("years_here", sa.Integer()),
    ("lifted", sa.Integer()),
    ("reactions_given", sa.Integer()),
)


def upgrade() -> None:
    for name, type_ in _COLUMNS:
        op.add_column("member_stats", sa.Column(name, type_, nullable=False, server_default="0"))


def downgrade() -> None:
    for name, _type in reversed(_COLUMNS):
        op.drop_column("member_stats", name)
