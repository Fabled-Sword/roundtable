"""registration gating + invites

Revision ID: 0012
Revises: 0011
Create Date: 2026-06-19

site_settings singleton (registration_mode + members_can_invite) and the invites
table. Seeds the singleton row with invite-only registration so a freshly-exposed
instance is closed by default; the first registered user bootstraps as admin.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "site_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("registration_mode", sa.Text(), nullable=False, server_default="invite"),
        sa.Column("members_can_invite", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("id = 1", name="ck_site_settings_singleton"),
        sa.CheckConstraint(
            "registration_mode IN ('invite', 'open', 'closed')",
            name="ck_site_settings_registration_mode",
        ),
    )
    # Seed the singleton so get_settings always finds a row.
    op.execute("INSERT INTO site_settings (id) VALUES (1)")

    op.create_table(
        "invites",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("token", sa.Text(), nullable=False, unique=True),
        sa.Column(
            "created_by",
            UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("email", sa.Text(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("max_uses", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("uses", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_invites_creator", "invites", ["created_by"])


def downgrade() -> None:
    op.drop_index("ix_invites_creator", table_name="invites")
    op.drop_table("invites")
    op.drop_table("site_settings")
