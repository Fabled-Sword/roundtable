"""Comments die; replies replace them

Revision ID: 0056
Revises: 0055
Create Date: 2026-08-03

Comments go; replies replace them.

A post is now a chat message someone promoted, and a promotion has no comment
tree of its own — reacting or replying from the stream lands on the anchor
message back in its channel. So the discussion never had two homes; the comment
subsystem was the second one, and it goes.

Discussion lives in the channels. `messages.reply_to_id` is the replacement,
and its resonance signal moves with it (`weight_comment` → `weight_reply`,
recomputed from the messages inside each promoted range).

Five CHECK enums carried 'comment' and are DROPped + re-ADDed rather than
altered. Their orphaned rows are cleaned FIRST — a re-ADD against
rows the new constraint rejects would fail the migration.
"""
from alembic import op
import sqlalchemy as sa

revision = "0056"
down_revision = "0055"
branch_labels = None
depends_on = None


# (table, constraint name, column, allowed values after this migration)
_ENUMS = [
    ("reactions", "ck_reactions_target_type", "target_type", ("post", "message")),
    ("unfurl_jobs", "ck_unfurl_jobs_target_type", "target_type", ("post", "message")),
    ("mentions", "ck_mentions_source_type", "source_type", ("post", "message")),
    ("reports", "ck_reports_target_type", "target_type", ("post", "message")),
    (
        "content_revisions",
        "ck_content_revisions_target_type",
        "target_type",
        ("post", "message"),
    ),
]


def _values(vals: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in vals)


def upgrade() -> None:
    conn = op.get_bind()

    # Polymorphic rows pointing at comments have nothing left to point at.
    # Cleared before the constraints are re-added, or the ADD would fail.
    for table, _name, column, _vals in _ENUMS:
        conn.execute(sa.text(f"DELETE FROM {table} WHERE {column} = 'comment'"))
    # Notifications carry no CHECK, but a 'comment' row deep-links to a post
    # section that no longer renders — it would open an empty page.
    conn.execute(sa.text("DELETE FROM notifications WHERE source_type = 'comment'"))

    for table, name, column, vals in _ENUMS:
        op.drop_constraint(name, table, type_="check")
        op.create_check_constraint(name, table, f"{column} IN ({_values(vals)})")

    op.drop_table("comments")

    # The resonance knob outlives the thing it was named for: it has always
    # meant "a substantive contribution, as opposed to a reaction", and
    # engagement/bursts.py already applied it to chat messages. Renamed in place
    # so an operator who tuned it keeps their value instead of silently
    # reverting to the default.
    conn.execute(
        sa.text(
            "UPDATE site_settings "
            "SET engagement_config = (engagement_config - 'weight_comment') "
            "    || jsonb_build_object('weight_reply', engagement_config->'weight_comment') "
            "WHERE engagement_config ? 'weight_comment'"
        )
    )


def downgrade() -> None:
    raise NotImplementedError(
        "Irreversible: the comment bodies are gone, and there is no way to "
        "reconstruct a tree from the replies that replaced it."
    )
