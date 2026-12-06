"""A suspension can name the report it answers

Revision ID: 0082
Revises: 0081
Create Date: 2026-08-21

`suspend_user` already demanded a reason — an empty one is a 400. What it could
not do was point at the thing that caused it, so the reason was a moderator's
paraphrase of an incident with no way back to the incident itself.

This is the join. One column turns three different readings of the same record
into one lookup: a moderator reviewing another moderator sees whether the action
answered anything; the suspended member reads the words they were suspended for
rather than somebody's summary of them; and an appeal arrives with both halves
already attached.

Nullable, and that is the decision rather than an omission: a suspension
without a reason should be obvious, which is an audit property that works by being legible, not by being refused. Real
suspensions have no report behind them (a spambot flood, something a moderator
watched happen), and a hard requirement would only push moderators into filing
reports against themselves in order to act. So an uncited suspension stays
possible, and every surface that shows one says so.

SET NULL rather than CASCADE: losing the report must not take the suspension
record with it.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0082"
down_revision = "0081"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("suspension_report_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_users_suspension_report_id",
        "users",
        "reports",
        ["suspension_report_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("fk_users_suspension_report_id", "users", type_="foreignkey")
    op.drop_column("users", "suspension_report_id")
