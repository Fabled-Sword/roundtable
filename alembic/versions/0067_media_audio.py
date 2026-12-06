"""A media asset can be an audio clip

Revision ID: 0067
Revises: 0066
Create Date: 2026-08-08

Foundation for soundboards. A clip is a `MediaAsset` like a
photo — same ownership, same orphan collection, same serving path — so the only
change needed is to stop the schema insisting every asset is an image.

**`kind` widens to `image | audio`**, so its CHECK is dropped
and re-added in this same change.

**`width` and `height` become nullable.** A clip has no dimensions, and null is
the honest answer. Zero was the alternative and is worse: a client dividing by
height to get an aspect ratio would silently compute nonsense rather than fail.

**`duration_ms`** is the one thing worth knowing about a clip before playing it,
and it is null for images.

Nothing is backfilled and nothing changes for existing rows: every asset today
is an image, and every image keeps its dimensions and its null duration.

Note for whoever adds the soundboard UI: the gallery queries in
`media/gallery.py` now filter on `kind = 'image'`. Without that a clip would
turn up in a member's photo grid, which is the sort of thing that only shows up
after someone uploads one.
"""
from alembic import op
import sqlalchemy as sa

revision = "0067"
down_revision = "0066"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("ck_media_kind", "media_assets", type_="check")
    op.create_check_constraint("ck_media_kind", "media_assets", "kind IN ('image', 'audio')")
    op.alter_column("media_assets", "width", existing_type=sa.Integer(), nullable=True)
    op.alter_column("media_assets", "height", existing_type=sa.Integer(), nullable=True)
    op.add_column("media_assets", sa.Column("duration_ms", sa.Integer(), nullable=True))


def downgrade() -> None:
    # Audio rows have no dimensions, so they cannot survive the columns going
    # back to NOT NULL — and they are not images, so the narrower CHECK would
    # reject them anyway. They go first, files included by orphan collection.
    op.execute("DELETE FROM media_assets WHERE kind = 'audio'")
    op.drop_column("media_assets", "duration_ms")
    op.alter_column("media_assets", "height", existing_type=sa.Integer(), nullable=False)
    op.alter_column("media_assets", "width", existing_type=sa.Integer(), nullable=False)
    op.drop_constraint("ck_media_kind", "media_assets", type_="check")
    op.create_check_constraint("ck_media_kind", "media_assets", "kind IN ('image')")
