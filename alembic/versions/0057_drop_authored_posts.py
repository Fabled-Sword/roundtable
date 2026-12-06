"""Clear the stream: every post predates promotion

Revision ID: 0057
Revises: 0056
Create Date: 2026-08-03

**Intentional data loss.** When this ran, every post in existence was test
content from before promotion existed, and removing them was the point.

Every row in `posts` was authored through the composer deleted in 0055's
sibling change (`POST /api/posts`, gone). Under the new model a post is a chat
message someone promoted, and none of these are — they have no `post_captures`
row, so nothing can render their origin, their transcript, or the channel their
reactions are supposed to land in. They are not old-format posts; they are
posts the current code has no way to display honestly.

Deliberately unconditional rather than `WHERE NOT EXISTS (post_captures)`. At
the time of writing no promotions exist, so the two are equivalent — but if
this migration is ever run late, on a database that has both, its job is
still "the existing posts", meaning these, and a clever predicate would
silently spare rows that are meant to go. Guarded by the revision itself:
alembic won't run it twice.

Everything owned by a post cascades on its FK — `post_media`, `post_tags`,
`post_highlights`, `post_captures`, `polls` (and their options and votes). Only
the polymorphic side tables, which have no FK to hang a cascade on, need
clearing by hand.
"""
from alembic import op
import sqlalchemy as sa

revision = "0057"
down_revision = "0056"
branch_labels = None
depends_on = None


# (table, discriminator column) — polymorphic references to a post, no FK.
_POLYMORPHIC = [
    ("reactions", "target_type"),
    ("mentions", "source_type"),
    ("content_revisions", "target_type"),
    ("reports", "target_type"),
    ("content_scores", "target_type"),
    ("notifications", "source_type"),
    ("unfurl_jobs", "target_type"),
]


def upgrade() -> None:
    conn = op.get_bind()

    # Before the posts, or these rows lose the id that identifies them.
    for table, column in _POLYMORPHIC:
        conn.execute(sa.text(f"DELETE FROM {table} WHERE {column} = 'post'"))

    conn.execute(sa.text("DELETE FROM posts"))


def downgrade() -> None:
    raise NotImplementedError(
        "Irreversible: the posts and everything hanging off them are gone."
    )
