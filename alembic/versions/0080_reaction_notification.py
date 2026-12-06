"""Somebody reacting to your words is worth being told about

Revision ID: 0080
Revises: 0079
Create Date: 2026-08-19

A reaction was the one response to your writing that reached nobody. It is also
the CHEAPEST response there is — one tap — which is exactly why it needed a rule
about interrupting: the notification is written already-read for a recipient who
had the message in view when it landed, so an emoji you watched arrive never
lights the bell it already answered.

Points at the message or the post, so `source_type` in ('message', 'post')
resolves through the link builder unchanged.

The whitelist is stated in full rather than diffed, for the reason 0065 exists:
0064 rebuilt this constraint from `models/notification.py`, which was three kinds
stale, and silently broke every group-review notification. So this list is
reconciled against the migrations that own the constraint (0033, 0053, 0054,
0064, 0065, 0079), not against the model — and `tests/test_notify.py`
cross-checks every `kind=` emitted in `src/` against the model besides.
"""
from alembic import op

revision = "0080"
down_revision = "0079"
branch_labels = None
depends_on = None

_KINDS = (
    "kind IN ('mention', 'comment_on_post', 'reply', 'report', 'appeal', "
    "'achievement', 'handle_request', 'handle_approved', 'handle_rejected', "
    "'group_added', 'group_invite', 'group_join_request', 'group_join_approved', "
    "'group_submitted', 'group_approved', 'group_rejected', 'photo_tag', "
    "'promoted', 'reaction')"
)

_KINDS_0079 = (
    "kind IN ('mention', 'comment_on_post', 'reply', 'report', 'appeal', "
    "'achievement', 'handle_request', 'handle_approved', 'handle_rejected', "
    "'group_added', 'group_invite', 'group_join_request', 'group_join_approved', "
    "'group_submitted', 'group_approved', 'group_rejected', 'photo_tag', "
    "'promoted')"
)


def upgrade() -> None:
    op.drop_constraint("ck_notifications_kind", "notifications", type_="check")
    op.create_check_constraint("ck_notifications_kind", "notifications", _KINDS)


def downgrade() -> None:
    # The rows the narrower whitelist cannot hold go first — same shape as every
    # other downgrade that has touched this constraint.
    op.execute("DELETE FROM notifications WHERE kind = 'reaction'")
    op.drop_constraint("ck_notifications_kind", "notifications", type_="check")
    op.create_check_constraint("ck_notifications_kind", "notifications", _KINDS_0079)
