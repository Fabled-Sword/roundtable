"""The gold star: an owner toggle, a weekly allowance, a notification, two counters

Revision ID: 0103
Revises: 0102
Create Date: 2026-10-16

A gold star is the 🌟 reaction, reserved and rationed (posts/gold_stars.py).
It rides the reactions table, so this adds no table of its own — only:

    site_settings.gold_stars_enabled   — off until the owner turns it on
    site_settings.gold_stars_per_week  — the allowance, 3 by default
    member_stats.stars_received        — the Gold Stars track
    member_stats.stars_given           — the Star-Giver track
    notifications kind 'gold_star'     — "gave you a gold star"

The kind whitelist below is 0100's verbatim plus the one new kind, checked
against the model's tuple and its own CheckConstraint string (all three agree
at 26). `tests/test_notify.py` cross-checks the model against the first
whitelist in the latest migration touching this constraint, which is this one.
"""
import sqlalchemy as sa
from alembic import op

revision = "0103"
down_revision = "0102"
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
    "'group_owner_granted', 'group_owner_revoked', 'level_up', 'gold_star')"
)

# What 0100 left behind — where `downgrade()` puts it back to.
_PREVIOUS = (
    "kind IN ('mention', 'comment_on_post', 'reply', 'report', 'appeal', "
    "'achievement', 'handle_request', 'handle_approved', 'handle_rejected', "
    "'group_added', 'group_invite', 'group_join_request', 'group_join_approved', "
    "'group_submitted', 'group_approved', 'group_rejected', 'photo_tag', "
    "'promoted', 'reaction', 'role_granted', 'role_revoked', 'room_added', "
    "'group_owner_granted', 'group_owner_revoked', 'level_up')"
)


def upgrade():
    op.add_column(
        "site_settings",
        sa.Column("gold_stars_enabled", sa.Boolean(), nullable=False, server_default="false"),
    )
    op.add_column(
        "site_settings",
        sa.Column("gold_stars_per_week", sa.Integer(), nullable=False, server_default="3"),
    )
    op.add_column("member_stats", sa.Column("stars_received", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("member_stats", sa.Column("stars_given", sa.Integer(), nullable=False, server_default="0"))
    op.drop_constraint("ck_notifications_kind", "notifications", type_="check")
    op.create_check_constraint("ck_notifications_kind", "notifications", _KINDS)


def downgrade():
    # The stars themselves are 🌟 reactions and stay as ordinary ones; only the
    # record of having been told goes, which the narrower CHECK has no room for.
    op.execute("DELETE FROM notifications WHERE kind = 'gold_star'")
    op.drop_constraint("ck_notifications_kind", "notifications", type_="check")
    op.create_check_constraint("ck_notifications_kind", "notifications", _PREVIOUS)
    op.drop_column("member_stats", "stars_given")
    op.drop_column("member_stats", "stars_received")
    op.drop_column("site_settings", "gold_stars_per_week")
    op.drop_column("site_settings", "gold_stars_enabled")
