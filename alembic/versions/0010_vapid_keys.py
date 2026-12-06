"""vapid_keys

Revision ID: 0010
Revises: 0009
Create Date: 2026-06-19

Singleton VAPID keypair for Web Push, auto-generated at first boot (like the
OIDC signing key) so a hoster needs no manual key setup.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "vapid_keys",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("application_server_key", sa.Text(), nullable=False),  # base64url public key
        sa.Column("private_pem", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("vapid_keys")
