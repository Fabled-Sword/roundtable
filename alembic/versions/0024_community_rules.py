"""community rules: list + ack-version + cite-in-reports

Revision ID: 0024
Revises: 0023
Create Date: 2026-06-21

An admin-curated, ordered list of community rules (community_rules) that members
read anytime, with a site-level rules_version bumped on every mutation and a
per-user rules_ack_version driving the on-change resurface banner. Reports may
optionally cite a rule (reports.rule_id, SET NULL so deleting a rule keeps the
report). Table named community_rules to avoid clashing with the wider 'rule'
vocabulary.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "community_rules",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False, server_default=""),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("highlighted", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_community_rules_position", "community_rules", ["position"])

    # Per-user acknowledged version; banner shows while < site rules_version.
    op.add_column(
        "users",
        sa.Column("rules_ack_version", sa.Integer(), nullable=False, server_default="0"),
    )
    # Site-level version bumped on every rule create/update/delete/reorder.
    op.add_column(
        "site_settings",
        sa.Column("rules_version", sa.Integer(), nullable=False, server_default="0"),
    )
    # Optional rule a report cites. SET NULL: deleting a rule doesn't drop reports.
    op.add_column(
        "reports",
        sa.Column(
            "rule_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("community_rules.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("reports", "rule_id")
    op.drop_column("site_settings", "rules_version")
    op.drop_column("users", "rules_ack_version")
    op.drop_index("ix_community_rules_position", table_name="community_rules")
    op.drop_table("community_rules")
