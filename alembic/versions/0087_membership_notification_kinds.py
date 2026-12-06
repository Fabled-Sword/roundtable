"""Gaining a title, and losing one, and being named into a room

Revision ID: 0087
Revises: 0086
Create Date: 2026-08-23

Three kinds for the membership changes worth telling somebody about:

    role_granted  — "You're now a Moderator", and the channels that opens
    role_revoked  — and the ones that closed
    room_added    — somebody named you into a hand-managed room

One per CAUSE, never one per room: you gain a role, and one notification says
so and lists what it gives you access to. A role that opens four channels arriving as four
notifications is four times the interruption and none of the explanation — the
reader would have to infer the cause from the coincidence of them landing
together.

Nothing for everyone-style membership: joining the community's own channels
because you joined the community is not news, and six of them on first login is
a worse welcome than none.

## Why the whitelist below is written out in full

The CHECK is dropped and re-added in the same change as the new values, which is
the easy half. The hard half is which list to rebuild FROM, and this constraint
has been got wrong before: 0064 rebuilt it from `models/notification.py` while
that file was three kinds stale, silently narrowing the CHECK and breaking group
review until 0065 repaired it. The database was right; the model looked
authoritative.

So this list was reconciled against 0080 — the last migration to touch the
constraint — and then checked against the model's tuple AND the model's own
CheckConstraint string, all three of which agreed at 19 before the three below
were added. `tests/test_notify.py` holds the other end: it fails the build if
anything emits a `kind=` the model does not list.
"""
from alembic import op

revision = "0087"
down_revision = "0086"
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
    "'promoted', 'reaction', 'role_granted', 'role_revoked', 'room_added')"
)

# What 0080 left behind — where `downgrade()` puts it back to.
_KINDS_0080 = (
    "kind IN ('mention', 'comment_on_post', 'reply', 'report', 'appeal', "
    "'achievement', 'handle_request', 'handle_approved', 'handle_rejected', "
    "'group_added', 'group_invite', 'group_join_request', 'group_join_approved', "
    "'group_submitted', 'group_approved', 'group_rejected', 'photo_tag', "
    "'promoted', 'reaction')"
)


def upgrade() -> None:
    op.drop_constraint("ck_notifications_kind", "notifications", type_="check")
    op.create_check_constraint("ck_notifications_kind", "notifications", _KINDS)


def downgrade() -> None:
    # The rows the narrower whitelist cannot hold go first — the same shape every
    # other downgrade of this constraint has used.
    op.execute(
        "DELETE FROM notifications WHERE kind IN ('role_granted', 'role_revoked', 'room_added')"
    )
    op.drop_constraint("ck_notifications_kind", "notifications", type_="check")
    op.create_check_constraint("ck_notifications_kind", "notifications", _KINDS_0080)
