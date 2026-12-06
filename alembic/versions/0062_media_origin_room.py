"""A photo remembers where it was posted

Revision ID: 0062
Revises: 0061
Create Date: 2026-08-05

Photos are sorted by where they were posted, on the profile as well, and every
channel has a gallery of its own.

Adds `media_assets.room_id`: the room a photo was FIRST shared into, NULL for
one uploaded straight to a profile. It is the same fact seen from two ends — a
bucket on the owner's profile, and the contents of that channel's gallery.

0061 already knew this and threw it away. It read the room to decide whether a
photo could be seen community-wide and then dropped it on the floor, because
nothing yet asked where a picture came from.

**SET NULL, not CASCADE.** Deleting a channel must not delete its members'
photos. The picture is the owner's; only the label it sorted under is gone.

**First-wins.** The backfill takes the EARLIEST message referencing each asset,
and the collector only writes when the column is still NULL. Re-sharing an old
picture therefore doesn't move it out of the bucket people already found it in.

Note the backfill is deliberately wider than 0061's: that one only looked at
main-space rooms, because it was deciding who may look. This one records every
room, including DMs and private groups — a photo nobody else can see still
belongs to a bucket in its own owner's gallery. Who may read the room's NAME is
a separate question, answered per-viewer at request time rather than stored.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "0062"
down_revision = "0061"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "media_assets",
        sa.Column(
            "room_id",
            UUID(as_uuid=True),
            sa.ForeignKey("rooms.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index("ix_media_room", "media_assets", ["room_id", "created_at"])

    # DISTINCT ON picks one row per asset, and the ORDER BY decides which one:
    # earliest message wins, so an asset shared twice keeps its first home.
    #
    # `$.**.mediaId` walks the TipTap doc at any depth — image nodes nest inside
    # paragraphs, lists and blockquotes. The uuid regex guard keeps a malformed
    # mediaId in some old draft from aborting the migration on a cast.
    #
    # Deleted messages are excluded, matching 0061: a message someone removed
    # shouldn't decide where their photo files itself.
    op.execute(
        """
        UPDATE media_assets a
           SET room_id = o.room_id
          FROM (
               SELECT DISTINCT ON (mid #>> '{}')
                      (mid #>> '{}')::uuid AS asset_id,
                      m.room_id
                 FROM messages m
                 CROSS JOIN LATERAL
                      jsonb_path_query(m.body_json, '$.**.mediaId') AS mid
                WHERE m.deleted_at IS NULL
                  AND jsonb_typeof(mid) = 'string'
                  AND (mid #>> '{}') ~
                      '^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$'
                ORDER BY (mid #>> '{}'), m.created_at, m.id
               ) o
         WHERE a.id = o.asset_id
        """
    )


def downgrade() -> None:
    op.drop_index("ix_media_room", table_name="media_assets")
    op.drop_column("media_assets", "room_id")
