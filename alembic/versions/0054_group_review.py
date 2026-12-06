"""Group creation becomes reviewable, so near-duplicate spaces don't pile up

Revision ID: 0054
Revises: 0053
Create Date: 2026-08-01

A community fragments when six overlapping spaces exist for one interest. The
point of review is therefore COMPARATIVE — "does this already exist?" — not
gatekeeping, and the thing being compared is the group's own `description`.

There is no separate review-only `purpose` field. If a reviewer can't tell two groups apart
from their descriptions, that similarity IS the finding. A private
justification box would only let a group argue for its distinctness in prose no
member ever reads — the wrong incentive when the goal is fewer duplicates.

So: no new text column. `description` (already here, already public) becomes
required at creation, enforced in the route. Existing groups with a NULL
description are grandfathered — they were created under different rules and
forcing an edit would be retroactive.

**No pg_trgm**, despite the plan calling for it. Similarity search on a table
holding a few dozen rows in a 25–200 person community is a sequential scan
either way; the word-overlap match in `groups/similar.py` is indistinguishable
in practice and costs no extension. `CREATE EXTENSION` needs privileges the
app's own DB role may not have on a self-hosted instance, and failing a
migration chain over a nice-to-have index is a bad trade. Revisit only if a
directory ever grows past a few hundred groups.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "0054"
down_revision = "0053"
branch_labels = None
depends_on = None

_KINDS_OLD = (
    "kind IN ('mention', 'comment_on_post', 'reply', 'report', 'appeal', "
    "'achievement', 'handle_request', 'handle_approved', 'handle_rejected', "
    "'group_added', 'group_invite', 'group_join_request', 'group_join_approved')"
)
_KINDS_NEW = (
    "kind IN ('mention', 'comment_on_post', 'reply', 'report', 'appeal', "
    "'achievement', 'handle_request', 'handle_approved', 'handle_rejected', "
    "'group_added', 'group_invite', 'group_join_request', 'group_join_approved', "
    "'group_submitted', 'group_approved', 'group_rejected')"
)


def upgrade() -> None:
    # server_default 'active' is what makes this migration safe: every group
    # that already exists was already approved by virtue of existing.
    op.add_column(
        "groups", sa.Column("status", sa.Text(), nullable=False, server_default="active")
    )
    op.create_check_constraint(
        "ck_groups_status", "groups", "status IN ('pending', 'active', 'rejected')"
    )
    # Shown to the creator. A silent no on something someone put effort into
    # reads as contempt — deliberately unlike a declined invitation (0053),
    # where the asker initiated and silence is the kindness.
    op.add_column("groups", sa.Column("rejection_reason", sa.Text(), nullable=True))
    op.add_column(
        "groups",
        sa.Column(
            "reviewed_by",
            UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "groups", sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True)
    )
    # The review queue is "everything pending, oldest first" — nothing else
    # filters on status, so one partial index covers it.
    op.create_index(
        "ix_groups_pending",
        "groups",
        ["created_at"],
        postgresql_where=sa.text("status = 'pending'"),
    )

    #   off      — members cannot create groups at all
    #   open     — created live, no review
    #   approval — created pending, a reviewer decides
    # Defaults to `approval`: with two reach holes found
    # the same week, the safe path should be the one you get without choosing.
    op.add_column(
        "site_settings",
        sa.Column("group_creation", sa.Text(), nullable=False, server_default="approval"),
    )
    op.create_check_constraint(
        "ck_site_settings_group_creation",
        "site_settings",
        "group_creation IN ('off', 'open', 'approval')",
    )

    op.drop_constraint("ck_notifications_kind", "notifications", type_="check")
    op.create_check_constraint("ck_notifications_kind", "notifications", _KINDS_NEW)


def downgrade() -> None:
    op.execute(
        "DELETE FROM notifications WHERE kind IN "
        "('group_submitted', 'group_approved', 'group_rejected')"
    )
    op.drop_constraint("ck_notifications_kind", "notifications", type_="check")
    op.create_check_constraint("ck_notifications_kind", "notifications", _KINDS_OLD)

    op.drop_constraint("ck_site_settings_group_creation", "site_settings", type_="check")
    op.drop_column("site_settings", "group_creation")

    op.drop_index("ix_groups_pending", table_name="groups")
    op.drop_column("groups", "reviewed_at")
    op.drop_column("groups", "reviewed_by")
    op.drop_column("groups", "rejection_reason")
    op.drop_constraint("ck_groups_status", "groups", type_="check")
    # Rows still pending would violate nothing once the column is gone, but a
    # rejected group would silently become visible again — so drop those first.
    op.execute("DELETE FROM groups WHERE status = 'rejected'")
    op.drop_column("groups", "status")
