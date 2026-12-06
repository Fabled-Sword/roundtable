"""A reporter can take back a report they filed

Revision ID: 0081
Revises: 0080
Create Date: 2026-08-21

Reporting somebody used to be a one-way door: the three statuses were `open`,
`resolved` and `dismissed`, and the last two are moderator verdicts. A member who
filed in anger, or on a misreading, had no way to say "never mind" — the only
exits were somebody else judging the content.

`withdrawn` is the reporter's own act. It takes the report out of the open queue
without claiming the content was fine, which is the distinction `dismissed` could
not carry: a dismissal says a moderator looked and disagreed.

Only the reporter sets it, and only while the report is still `open` — once a
moderator has ruled, the record of that ruling is not the reporter's to erase.
"""
from alembic import op

revision = "0081"
down_revision = "0080"
branch_labels = None
depends_on = None

_STATUSES = "status IN ('open', 'resolved', 'dismissed', 'withdrawn')"
_STATUSES_0080 = "status IN ('open', 'resolved', 'dismissed')"


def upgrade() -> None:
    op.drop_constraint("ck_reports_status", "reports", type_="check")
    op.create_check_constraint("ck_reports_status", "reports", _STATUSES)


def downgrade() -> None:
    # A withdrawn report going backwards becomes a dismissal rather than being
    # deleted: the content was looked at and not acted on, which is the closest
    # true statement the old whitelist can hold.
    op.execute("UPDATE reports SET status = 'dismissed' WHERE status = 'withdrawn'")
    op.drop_constraint("ck_reports_status", "reports", type_="check")
    op.create_check_constraint("ck_reports_status", "reports", _STATUSES_0080)
