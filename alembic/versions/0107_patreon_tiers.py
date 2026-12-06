"""Patreon tiers carry over: a connected campaign, its tiers, and what the sync granted

Revision ID: 0107
Revises: 0106
Create Date: 2026-12-05

    patreon_campaigns  — the creator's campaign and its tokens (one per instance)
    patreon_tiers      — each tier, and the space and role it grants here
    patreon_grants     — what the sync itself added, so a lapse can take it back
    notifications kinds 'pledge_granted', 'pledge_lapsed'

`tests/test_notify.py` cross-checks the model's kinds against the first
whitelist in the latest migration touching that constraint, which is this one.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0107"
down_revision = "0106"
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
    "'group_owner_granted', 'group_owner_revoked', 'level_up', 'gold_star', "
    "'pledge_granted', 'pledge_lapsed')"
)

# What 0103 left behind — where `downgrade()` puts it back to.
_PREVIOUS = (
    "kind IN ('mention', 'comment_on_post', 'reply', 'report', 'appeal', "
    "'achievement', 'handle_request', 'handle_approved', 'handle_rejected', "
    "'group_added', 'group_invite', 'group_join_request', 'group_join_approved', "
    "'group_submitted', 'group_approved', 'group_rejected', 'photo_tag', "
    "'promoted', 'reaction', 'role_granted', 'role_revoked', 'room_added', "
    "'group_owner_granted', 'group_owner_revoked', 'level_up', 'gold_star')"
)


def upgrade():
    op.create_table(
        "patreon_campaigns",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "provider_id",
            UUID(as_uuid=True),
            sa.ForeignKey("auth_providers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("campaign_id", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False, server_default=""),
        sa.Column("access_token", sa.Text(), nullable=False),
        sa.Column("refresh_token", sa.Text(), nullable=False),
        sa.Column("token_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("patron_count", sa.Integer(), nullable=True),
        sa.Column("linked_count", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "patreon_tiers",
        sa.Column("tier_id", sa.Text(), primary_key=True),
        sa.Column("title", sa.Text(), nullable=False, server_default=""),
        sa.Column("amount_cents", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("group_id", UUID(as_uuid=True), sa.ForeignKey("groups.id", ondelete="SET NULL"), nullable=True),
        sa.Column("role_id", UUID(as_uuid=True), sa.ForeignKey("roles.id", ondelete="SET NULL"), nullable=True),
    )
    op.create_table(
        "patreon_grants",
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("target_id", UUID(as_uuid=True), nullable=False),
        sa.PrimaryKeyConstraint("user_id", "kind", "target_id", name="pk_patreon_grants"),
        sa.CheckConstraint("kind IN ('space', 'role')", name="ck_patreon_grants_kind"),
    )
    op.drop_constraint("ck_notifications_kind", "notifications", type_="check")
    op.create_check_constraint("ck_notifications_kind", "notifications", _KINDS)


def downgrade():
    op.execute("DELETE FROM notifications WHERE kind IN ('pledge_granted', 'pledge_lapsed')")
    op.drop_constraint("ck_notifications_kind", "notifications", type_="check")
    op.create_check_constraint("ck_notifications_kind", "notifications", _PREVIOUS)
    op.drop_table("patreon_grants")
    op.drop_table("patreon_tiers")
    op.drop_table("patreon_campaigns")
