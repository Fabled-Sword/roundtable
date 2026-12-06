"""post_media was write-dead

Revision ID: 0063
Revises: 0062
Create Date: 2026-08-05

Drops `post_media`. Nothing had constructed a row since 0057 removed authored
posts: a promotion's body is only `_title_doc(title)`, so `build_body` returns
no media refs and there was nothing to materialize. `grep -rn "PostMedia("`
matched the class definition and nothing else.

Meanwhile every post fetch queried it — once per detail view and once per feed
page — to serialize a list that could only be empty.

**No data is lost.** 0057 emptied `posts`, and `post_media.post_id` cascades, so
the table has been empty since. Images and link cards were superseded rather
than dropped: both now render inline into `body_html` at compose time
(`posts/render.py` with the media/cards context), which is why a promoted
transcript still shows pictures and cards without this table.

The `media` key goes off the post payload with it. Both clients had a dead
renderer for it — the web declared a `MediaItem` type nothing read, and Android
called `PostMediaList` on a list that was always empty. Removed there too, in
the same change, so no client is left decoding a field that no longer exists.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0063"
down_revision = "0062"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_table("post_media")


def downgrade() -> None:
    # Recreated empty, matching 0005. There is nothing to restore into it —
    # every row it ever held died with the posts in 0057.
    op.create_table(
        "post_media",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "post_id",
            UUID(as_uuid=True),
            sa.ForeignKey("posts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("data", JSONB(), nullable=True),
        sa.Column(
            "link_cache_id",
            UUID(as_uuid=True),
            sa.ForeignKey("link_unwrap_cache.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("kind IN ('image', 'oembed_video', 'og_link')", name="ck_post_media_kind"),
        sa.UniqueConstraint("post_id", "ordinal", name="uq_post_media_post_ordinal"),
    )
