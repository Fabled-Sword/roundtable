"""Soundboards — clips on a personal or a shared board

Revision ID: 0068
Revises: 0067
Create Date: 2026-08-08

The soundboard's storage. `0067` made a `MediaAsset` able to be audio; this
records that somebody put one on a board.

**Thin on purpose.** The audio, its 30-second cap and its validation belong to
the asset. A clip row is a label, a board and an order — the only facts a button
needs that the file doesn't carry.

**Two boards, one table.** A personal clip and a shared one differ in who may
see and fire them, not in what they are. Two tables would mean every listing,
delete and permission check written twice.

**CASCADE from the asset** so deleting the audio deletes the clip: a board entry
pointing at nothing is a button that plays silence.

Note on the delivery design this exists to serve, since it is the thing most
likely to surprise a reader: firing a clip does **not** put audio into the call.
Voice is a P2P mesh (decision 1186) with no server in the media path, so a
trigger is a realtime message and each client plays the clip itself. The task
that assumed a server-side agent (1157) was cancelled as unbuildable — it
predated the mesh decision by hours.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "0068"
down_revision = "0067"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "soundboard_clips",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        # Who put it on a board. For a personal clip this is also who may fire
        # it; for a shared one it records who curated it, nothing more.
        sa.Column(
            "owner_id",
            UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "media_asset_id",
            UUID(as_uuid=True),
            sa.ForeignKey("media_assets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("board", sa.Text(), nullable=False, server_default="personal"),
        # Drag-order within a board. A soundboard is muscle memory; a grid that
        # reshuffles itself is a grid you have to read every time.
        sa.Column("ordinal", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("board IN ('personal', 'shared')", name="ck_soundboard_board"),
    )
    op.create_index("ix_soundboard_owner", "soundboard_clips", ["owner_id", "board", "ordinal"])
    op.create_index("ix_soundboard_board", "soundboard_clips", ["board", "ordinal"])


def downgrade() -> None:
    op.drop_index("ix_soundboard_board", table_name="soundboard_clips")
    op.drop_index("ix_soundboard_owner", table_name="soundboard_clips")
    op.drop_table("soundboard_clips")
