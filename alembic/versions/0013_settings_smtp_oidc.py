"""move SMTP + Authentik config into site_settings

Revision ID: 0013
Revises: 0012
Create Date: 2026-06-19

Adds SMTP and Authentik-OIDC columns to the site_settings singleton so those are
configured in the admin UI instead of via environment variables.
"""
from alembic import op
import sqlalchemy as sa

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("site_settings", sa.Column("smtp_host", sa.Text(), nullable=True))
    op.add_column("site_settings", sa.Column("smtp_port", sa.Integer(), nullable=False, server_default="587"))
    op.add_column("site_settings", sa.Column("smtp_username", sa.Text(), nullable=True))
    op.add_column("site_settings", sa.Column("smtp_password", sa.Text(), nullable=True))
    op.add_column("site_settings", sa.Column("smtp_from", sa.Text(), nullable=True))
    op.add_column("site_settings", sa.Column("smtp_use_tls", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("site_settings", sa.Column("authentik_issuer", sa.Text(), nullable=True))
    op.add_column("site_settings", sa.Column("authentik_client_id", sa.Text(), nullable=True))
    op.add_column("site_settings", sa.Column("authentik_client_secret", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("site_settings", "authentik_client_secret")
    op.drop_column("site_settings", "authentik_client_id")
    op.drop_column("site_settings", "authentik_issuer")
    op.drop_column("site_settings", "smtp_use_tls")
    op.drop_column("site_settings", "smtp_from")
    op.drop_column("site_settings", "smtp_password")
    op.drop_column("site_settings", "smtp_username")
    op.drop_column("site_settings", "smtp_port")
    op.drop_column("site_settings", "smtp_host")
