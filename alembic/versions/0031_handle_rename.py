"""Rename users.matrix_localpart → handle; drop dead users.matrix_user_id

Revision ID: 0031
Revises: 0030
Create Date: 2026-06-23

Matrix is no longer used. The localpart column was always just the account
*handle* (public @mention/profile ID), so rename it; matrix_user_id (the full
@user:server id) is dead, so drop it. The column's unique constraint carries over
under its original (now cosmetic) name.
"""
from alembic import op
import sqlalchemy as sa

revision = "0031"
down_revision = "0030"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("users", "matrix_localpart", new_column_name="handle")
    op.drop_column("users", "matrix_user_id")


def downgrade() -> None:
    op.add_column("users", sa.Column("matrix_user_id", sa.Text(), nullable=True))
    op.alter_column("users", "handle", new_column_name="matrix_localpart")
