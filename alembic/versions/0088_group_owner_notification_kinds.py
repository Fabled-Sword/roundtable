"""A space changing hands

Revision ID: 0088
Revises: 0087
Create Date: 2026-08-24

Two kinds for the two ends of an ownership transfer:

    group_owner_granted  — "made you the owner of a space"
    group_owner_revoked  — "moved your space to a new owner"

`revoked` only ever reaches somebody whose space was moved by an INSTANCE
ADMIN. An owner who hands their own space on already knows, and a notification
telling you what you just did is noise.

Not spelled `role_granted` / `role_revoked`. That pair is about community-wide
titles; this is about one space, and reusing the words would make a
notifications list where "granted" means two different scopes.

## Why the whitelist below is written out in full

The CHECK is dropped and re-added in the same change as the new values, which is
the easy half. The hard half is which list to rebuild FROM, and this constraint
has been got wrong before: 0064 rebuilt it from `models/notification.py` while
that file was three kinds stale, silently narrowing the CHECK and breaking group
review until 0065 repaired it. The database was right; the model looked
authoritative.

So this list is 0087's, verbatim, plus the two below — and the model's tuple and
the model's own CheckConstraint string were checked against each other before
either was touched, both agreeing at 22. `tests/test_notify.py` holds the other
end: it fails the build if anything emits a `kind=` the model does not list.
"""
from alembic import op

revision = "0088"
down_revision = "0087"
branch_labels = None
depends_on = None

# The list `upgrade()` installs, and FIRST in the file on purpose:
# `tests/test_notify.py` cross-checks the model against the first whitelist it
# finds here, which is the convention every migration touching this constraint
# follows. (Careful writing prose above it — that test greps for the literal
# opening of the expression, so a comment quoting one shadows the real thing.)
_KINDS = (
    "kind IN ('mention', 'comment_on_post', 'reply', 'report', 'appeal', "
    "'achievement', 'handle_request', 'handle_approved', 'handle_rejected', "
    "'group_added', 'group_invite', 'group_join_request', 'group_join_approved', "
    "'group_submitted', 'group_approved', 'group_rejected', 'photo_tag', "
    "'promoted', 'reaction', 'role_granted', 'role_revoked', 'room_added', "
    "'group_owner_granted', 'group_owner_revoked')"
)

# What 0087 left behind — where `downgrade()` puts it back to.
_PREVIOUS = (
    "kind IN ('mention', 'comment_on_post', 'reply', 'report', 'appeal', "
    "'achievement', 'handle_request', 'handle_approved', 'handle_rejected', "
    "'group_added', 'group_invite', 'group_join_request', 'group_join_approved', "
    "'group_submitted', 'group_approved', 'group_rejected', 'photo_tag', "
    "'promoted', 'reaction', 'role_granted', 'role_revoked', 'room_added')"
)


def upgrade():
    op.drop_constraint("ck_notifications_kind", "notifications", type_="check")
    op.create_check_constraint("ck_notifications_kind", "notifications", _KINDS)


def downgrade():
    # Rows carrying the two new kinds would fail the narrower CHECK, so they go
    # first. A transfer that has already happened stays happened — this only
    # drops the record of having been told about it, which is the part the old
    # schema has no room for.
    op.execute(
        "DELETE FROM notifications "
        "WHERE kind IN ('group_owner_granted', 'group_owner_revoked')"
    )
    op.drop_constraint("ck_notifications_kind", "notifications", type_="check")
    op.create_check_constraint("ck_notifications_kind", "notifications", _PREVIOUS)
