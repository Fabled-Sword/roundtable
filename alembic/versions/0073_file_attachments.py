"""File attachments: media kind 'file', the uploader's filename, and the two settings

Revision ID: 0073
Revises: 0072
Create Date: 2026-08-17

Images and audio were the only things a member could attach, so a PDF, a log or
a save file had nowhere to go. The asset table gains the kind and the one piece
of metadata a download needs — what it was called.

The CHECK is dropped and rebuilt with the new value in the same change:
adding 'file' to the column's vocabulary without it would fail every
insert the feature exists to make.
"""
from alembic import op
import sqlalchemy as sa

revision = "0073"
down_revision = "0072"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("media_assets", sa.Column("filename", sa.Text(), nullable=True))
    op.drop_constraint("ck_media_kind", "media_assets", type_="check")
    op.create_check_constraint(
        "ck_media_kind", "media_assets", "kind IN ('image', 'audio', 'file')"
    )
    op.add_column(
        "site_settings", sa.Column("attachment_extensions", sa.Text(), nullable=True)
    )
    op.add_column(
        "site_settings",
        sa.Column("attachment_max_mb", sa.Integer(), nullable=False, server_default="25"),
    )


def downgrade() -> None:
    op.drop_column("site_settings", "attachment_max_mb")
    op.drop_column("site_settings", "attachment_extensions")
    # Rows of the new kind would violate the narrowed constraint, so they go
    # with it — the files they point at are swept by the same orphan logic that
    # handles a deleted asset.
    op.execute("DELETE FROM media_assets WHERE kind = 'file'")
    op.drop_constraint("ck_media_kind", "media_assets", type_="check")
    op.create_check_constraint("ck_media_kind", "media_assets", "kind IN ('image', 'audio')")
    op.drop_column("media_assets", "filename")
