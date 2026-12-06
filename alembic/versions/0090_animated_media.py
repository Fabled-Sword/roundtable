"""media_assets gains animation: a flag set at upload, a state set by the worker

Two columns doing deliberately different jobs.

`animated` records what the SOURCE was, and is written synchronously during the
upload request from a header read. It must not wait for the transcode: a body's
HTML is built when a message is sent and then persisted, so a message sent while
its transcode was still queued would be permanently static with nothing to
notice and no later pass to fix it.

`transcode_state` records how the animated rendition is getting on, and is the
worker's to write. It separates `failed` from `oversize` because those differ in
the only way a member cares about — whether offering "try again" is honest.
An oversize refusal is policy, not a fault; the same file will be refused again.

No backfill. Every existing asset was flattened to a single frame by the old
pipeline, so `animated = false` is not a default standing in for unknown data —
it is the truth about all of them.

Revision ID: 0090
Revises: 0089
"""
import sqlalchemy as sa
from alembic import op

revision = "0090"
down_revision = "0089"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "media_assets",
        sa.Column("animated", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("media_assets", sa.Column("transcode_state", sa.Text(), nullable=True))
    op.add_column("media_assets", sa.Column("transcode_error", sa.Text(), nullable=True))
    # NULL is the ordinary case (a static image has no transcode to be in a
    # state about), so the constraint permits it explicitly rather than making
    # every still image carry a filler value.
    op.create_check_constraint(
        "ck_media_transcode_state",
        "media_assets",
        "transcode_state IS NULL OR transcode_state IN"
        " ('pending', 'ready', 'failed', 'oversize')",
    )
    # Finding the assets a re-render has to chase after a transcode finishes.
    op.create_index(
        "ix_media_transcode",
        "media_assets",
        ["transcode_state"],
        postgresql_where=sa.text("transcode_state IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_media_transcode", table_name="media_assets")
    op.drop_constraint("ck_media_transcode_state", "media_assets", type_="check")
    op.drop_column("media_assets", "transcode_error")
    op.drop_column("media_assets", "transcode_state")
    op.drop_column("media_assets", "animated")
