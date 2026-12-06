"""Telling a member they levelled up

Revision ID: 0100
Revises: 0099
Create Date: 2026-10-16

One kind, `level_up`: "You reached a new level". Until now a level changed
silently — only badges announced themselves. Levels now keep going past the
old ceiling of 11 and ordinary chat earns standing, so a level is news that
keeps arriving, and it gets the same treatment a badge does.

The whitelist below is 0088's verbatim plus the one new kind, checked against
the model's tuple and its own CheckConstraint string (all three agree at 25).
`tests/test_notify.py` cross-checks the model against the first whitelist in
the latest migration touching this constraint, which is this one.
"""
from alembic import op

revision = "0100"
down_revision = "0099"
branch_labels = None
depends_on = None

# The list `upgrade()` installs — FIRST in the file, by the convention
# `tests/test_notify.py` relies on.
_KINDS = (
    "kind IN ('mention', 'comment_on_post', 'reply', 'report', 'appeal', "
    "'achievement', 'handle_request', 'handle_approved', 'handle_rejected', "
    "'group_added', 'group_invite', 'group_join_request', 'group_join_approved', "
    "'group_submitted', 'group_approved', 'group_rejected', 'photo_tag', "
    "'promoted', 'reaction', 'role_granted', 'role_revoked', 'room_added', "
    "'group_owner_granted', 'group_owner_revoked', 'level_up')"
)

# What 0088 left behind — where `downgrade()` puts it back to.
_PREVIOUS = (
    "kind IN ('mention', 'comment_on_post', 'reply', 'report', 'appeal', "
    "'achievement', 'handle_request', 'handle_approved', 'handle_rejected', "
    "'group_added', 'group_invite', 'group_join_request', 'group_join_approved', "
    "'group_submitted', 'group_approved', 'group_rejected', 'photo_tag', "
    "'promoted', 'reaction', 'role_granted', 'role_revoked', 'room_added', "
    "'group_owner_granted', 'group_owner_revoked')"
)


def upgrade():
    op.drop_constraint("ck_notifications_kind", "notifications", type_="check")
    op.create_check_constraint("ck_notifications_kind", "notifications", _KINDS)


def downgrade():
    # The levels themselves stay; only the record of having been told goes,
    # which is the part the narrower CHECK has no room for.
    op.execute("DELETE FROM notifications WHERE kind = 'level_up'")
    op.drop_constraint("ck_notifications_kind", "notifications", type_="check")
    op.create_check_constraint("ck_notifications_kind", "notifications", _PREVIOUS)
