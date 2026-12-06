"""remove shared lists (collaborative checklists)

Revision ID: 0047
Revises: 0046
Create Date: 2026-07-31

Shared Lists is removed (direction 2026-07-31): a collaborative checklist is
"something for outside of the app" — the coordination job it reached for is
served by polls (and poll→event promotion) instead.

Unlike the forum removal (0039), Lists never joined the shared polymorphic
whitelists — no reactions, mentions, reports, revisions, content_scores or
notifications ever targeted a list — so there is nothing to purge or narrow
here. Dropping the two tables from 0035 is the whole excision.
"""
from alembic import op

revision = "0047"
down_revision = "0046"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Children first; both indexes go with their tables.
    op.drop_index("ix_list_items_list", table_name="list_items")
    op.drop_table("list_items")
    op.drop_index("ix_lists_group", table_name="lists")
    op.drop_table("lists")


def downgrade() -> None:
    # One-way removal (nothing old is kept). Recover from a
    # pre-0047 backup if the data is ever needed.
    raise NotImplementedError("Lists removal (0047) is irreversible.")
