"""Being promoted is worth being told about

Revision ID: 0079
Revises: 0078
Create Date: 2026-08-19

Promoting a stretch of conversation notified nobody — including the people whose
words were lifted. A REPLY notifies nobody (a reply is how you point at what
you are answering in a cluttered channel, not how you address somebody); this
is the notification instead: the rare, deliberate act that says
a lot of people are talking about this.

Points at the promoted POST, so `source_type='post'` already resolves to
`/posts/<id>` with no change to link building.

The whitelist is stated in full rather than diffed, for the reason 0065 exists:
0064 rebuilt this constraint from `models/notification.py`, which was three
kinds stale, and silently broke every group-review notification. So this list is
reconciled against the migrations that own the constraint (0033, 0053, 0054,
0064, 0065), not against the model — and `tests/test_notify.py` cross-checks
every `kind=` emitted in `src/` against the model besides.
"""
from alembic import op

revision = "0079"
down_revision = "0078"
branch_labels = None
depends_on = None

_KINDS = (
    "kind IN ('mention', 'comment_on_post', 'reply', 'report', 'appeal', "
    "'achievement', 'handle_request', 'handle_approved', 'handle_rejected', "
    "'group_added', 'group_invite', 'group_join_request', 'group_join_approved', "
    "'group_submitted', 'group_approved', 'group_rejected', 'photo_tag', "
    "'promoted')"
)

_KINDS_0065 = (
    "kind IN ('mention', 'comment_on_post', 'reply', 'report', 'appeal', "
    "'achievement', 'handle_request', 'handle_approved', 'handle_rejected', "
    "'group_added', 'group_invite', 'group_join_request', 'group_join_approved', "
    "'group_submitted', 'group_approved', 'group_rejected', 'photo_tag')"
)


def upgrade() -> None:
    op.drop_constraint("ck_notifications_kind", "notifications", type_="check")
    op.create_check_constraint("ck_notifications_kind", "notifications", _KINDS)


def downgrade() -> None:
    # The rows the narrower whitelist cannot hold go first — same shape as every
    # other downgrade that has touched this constraint.
    op.execute("DELETE FROM notifications WHERE kind = 'promoted'")
    op.drop_constraint("ck_notifications_kind", "notifications", type_="check")
    op.create_check_constraint("ck_notifications_kind", "notifications", _KINDS_0065)
