"""A space can carry its own picture

Revision ID: 0078
Revises: 0077
Create Date: 2026-08-19

A group had a name, a description, a visibility and a join policy — and no
identity. In the rail that left a space heading as the smallest text on screen
labelling the most significant grouping in the app.

Same shape as `users.avatar_path`: a media relpath produced by the existing
image pipeline, not a blob and not a separate table. Nullable, because a space
is perfectly usable without one and requiring a picture to create a space would
be a toll gate on the one action this feature is meant to encourage.
"""
from alembic import op
import sqlalchemy as sa

revision = "0078"
down_revision = "0077"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("groups", sa.Column("avatar_path", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("groups", "avatar_path")
