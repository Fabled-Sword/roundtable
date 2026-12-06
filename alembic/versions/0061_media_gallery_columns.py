"""Every photo belongs to whoever uploaded it

Revision ID: 0061
Revises: 0060
Create Date: 2026-08-05

Photos belong to the account that uploaded them: everything someone uploads,
personal or shared, appears in a gallery on their profile.

Adds `media_assets.source` (direct | shared) and `media_assets.visibility`
(members | private), the foundation the profile gallery is built on.

**`visibility` fails closed, and the backfill is the reason to explain why.**
An image's audience is decided by where it was shared, and most rooms are far
narrower than the community: a DM is two people, a group channel is that group's
members — public or private, since a public group is merely *findable* and its
content reach is still membership. Only a main-space standing room
(`group_id IS NULL AND kind = 'standing'`) is genuinely everyone.

So a gallery that defaulted to `members` would lift a photo out of a DM and hang
it on a community-visible profile. Nothing would error and no diff would show
it. The rule adopted instead: **the gallery never widens a photo's audience.**
The column defaults to `private`, and the backfill below promotes only the
images that were already community-wide.

This is the same principle 0059-era promotions settled on — "a promotion
inherits the audience of the room it came from" — applied to the
other thing a room can leak.

Note what `visibility` does NOT do: it governs the gallery, never the message.
Marking a photo private pulls it from the profile grid and leaves it exactly
where it was shared. Nothing here can un-share something.
"""
from alembic import op
import sqlalchemy as sa

revision = "0061"
down_revision = "0060"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # `shared` is right for every existing row: until this revision the only way
    # to create an asset was /api/media/upload feeding the composer.
    op.add_column(
        "media_assets",
        sa.Column("source", sa.Text(), nullable=False, server_default="shared"),
    )
    op.add_column(
        "media_assets",
        sa.Column("visibility", sa.Text(), nullable=False, server_default="private"),
    )
    op.create_check_constraint(
        "ck_media_source", "media_assets", "source IN ('direct', 'shared')"
    )
    op.create_check_constraint(
        "ck_media_visibility", "media_assets", "visibility IN ('members', 'private')"
    )
    op.create_index("ix_media_gallery", "media_assets", ["owner_id", "created_at"])

    # Promote only what the whole community could already see.
    #
    # `$.**.mediaId` walks the TipTap doc at any depth — image nodes nest inside
    # paragraphs, lists and blockquotes, so a fixed path would miss most of them.
    # The regex guard matters: a malformed or null mediaId in some old draft
    # would otherwise abort the migration on a uuid cast.
    #
    # Deleted messages are excluded. Someone who removed a message did not intend
    # its picture to reappear on their profile.
    op.execute(
        """
        UPDATE media_assets a
           SET visibility = 'members'
         WHERE a.id IN (
               SELECT (mid #>> '{}')::uuid
                 FROM messages m
                 JOIN rooms r ON r.id = m.room_id
                 CROSS JOIN LATERAL
                      jsonb_path_query(m.body_json, '$.**.mediaId') AS mid
                WHERE r.kind = 'standing'
                  AND r.group_id IS NULL
                  AND m.deleted_at IS NULL
                  AND jsonb_typeof(mid) = 'string'
                  AND (mid #>> '{}') ~
                      '^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$'
         )
        """
    )


def downgrade() -> None:
    op.drop_index("ix_media_gallery", table_name="media_assets")
    op.drop_constraint("ck_media_visibility", "media_assets", type_="check")
    op.drop_constraint("ck_media_source", "media_assets", type_="check")
    op.drop_column("media_assets", "visibility")
    op.drop_column("media_assets", "source")
