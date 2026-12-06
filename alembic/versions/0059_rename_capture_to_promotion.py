"""capture → promotion, and posts.source_kind goes

Revision ID: 0059
Revises: 0058
Create Date: 2026-08-04

"Capture" was the code's word for this and "Promote" the product's. After the
composer was deleted the two named the same and only thing, so keeping both was
just a second name for the whole system.

`post_captures` → `post_promotions`.

**`posts.source_kind` is dropped.** It held 'authored' | 'capture'; nothing can
be authored any more, so the column could only ever say 'capture'. A column
with one possible value is a lie about the model — worse, it invites code to
branch on a condition that is always true. Its CHECK goes with it (the
constraint is dropped explicitly rather than left to fall with the column,
so the intent is legible in the migration rather than implied).

The session-windowing knobs are renamed too, but NOT into the promotion
vocabulary: `capture_*` → `session_*`. They describe gap detection over a
room's conversation and are shared with burst detection, which is deliberately
*not* a promotion (a burst is the machine's guess; a promotion is a person's
judgement). Calling them `promotion_*` would have been the same mislabelling in
a new coat. Renamed in place in the JSONB so a tuned value survives.
"""
from alembic import op
import sqlalchemy as sa

revision = "0059"
down_revision = "0058"
branch_labels = None
depends_on = None

_CONFIG_RENAMES = [
    ("capture_min_gap_minutes", "session_min_gap_minutes"),
    ("capture_max_gap_hours", "session_max_gap_hours"),
    ("capture_gap_tempo_multiple", "session_gap_tempo_multiple"),
]


def upgrade() -> None:
    op.rename_table("post_captures", "post_promotions")

    op.drop_constraint("ck_posts_source_kind", "posts", type_="check")
    op.drop_column("posts", "source_kind")

    conn = op.get_bind()
    for old, new in _CONFIG_RENAMES:
        conn.execute(
            sa.text(
                "UPDATE site_settings "
                f"SET engagement_config = (engagement_config - '{old}') "
                f"    || jsonb_build_object('{new}', engagement_config->'{old}') "
                f"WHERE engagement_config ? '{old}'"
            )
        )


def downgrade() -> None:
    raise NotImplementedError(
        "source_kind cannot be reconstructed: every surviving post is a "
        "promotion, and the authored ones it distinguished are gone."
    )
