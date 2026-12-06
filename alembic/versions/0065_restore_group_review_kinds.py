"""Put back the three notification kinds 0064 dropped

Revision ID: 0065
Revises: 0064
Create Date: 2026-08-07

**0064 narrowed `ck_notifications_kind` without meaning to.** It added
`photo_tag` correctly, but rebuilt the whitelist from a list that was already
three kinds short: `group_submitted`, `group_approved` and `group_rejected`,
added by 0054 for the group-review flow, were missing. Every one of them is
actively emitted by `groups/routes.py`, so after 0064 applied, submitting a
group for review — or approving or rejecting one — would fail on INSERT.

**How it happened, because the mechanism matters more than the fix.** 0064's
`_KINDS_OLD` was copied from `models/notification.py`, and that file had never
been updated when 0054 widened the constraint. The model looked authoritative
and was not. The database was right the whole time; the ORM's copy of it was
three versions stale, and a DROP-then-ADD faithfully rebuilt the constraint from
the wrong source.

So this migration repairs the constraint, and the same change fixes
`models/notification.py` to match. `tests/test_notify.py` now cross-checks every
`kind=` emitted anywhere in `src/` against `NOTIFICATION_KINDS`, which is what
found this — the model being wrong is now a red build rather than a surprise in
production.

Idempotent in effect: it states the full, correct list rather than diffing
against what it expects to find, so it lands the same whether 0064 has been
applied to a database or not.
"""
from alembic import op

revision = "0065"
down_revision = "0064"
branch_labels = None
depends_on = None

# The complete set, reconciled against every migration that has ever touched
# this constraint (0033, 0053, 0054, 0064) rather than against the model.
_KINDS = (
    "kind IN ('mention', 'comment_on_post', 'reply', 'report', 'appeal', "
    "'achievement', 'handle_request', 'handle_approved', 'handle_rejected', "
    "'group_added', 'group_invite', 'group_join_request', 'group_join_approved', "
    "'group_submitted', 'group_approved', 'group_rejected', 'photo_tag')"
)

# What 0064 left behind: correct except for the three group-review kinds.
_KINDS_0064 = (
    "kind IN ('mention', 'comment_on_post', 'reply', 'report', 'appeal', "
    "'achievement', 'handle_request', 'handle_approved', 'handle_rejected', "
    "'group_added', 'group_invite', 'group_join_request', "
    "'group_join_approved', 'photo_tag')"
)


def upgrade() -> None:
    op.drop_constraint("ck_notifications_kind", "notifications", type_="check")
    op.create_check_constraint("ck_notifications_kind", "notifications", _KINDS)


def downgrade() -> None:
    # Going back means going back to the broken whitelist, so the rows it can't
    # hold have to go first — the same shape as every other downgrade here.
    op.execute(
        "DELETE FROM notifications WHERE kind IN "
        "('group_submitted', 'group_approved', 'group_rejected')"
    )
    op.drop_constraint("ck_notifications_kind", "notifications", type_="check")
    op.create_check_constraint("ck_notifications_kind", "notifications", _KINDS_0064)
