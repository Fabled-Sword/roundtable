"""site_settings: trusted reverse-proxy hop count

Revision ID: 0071
Revises: 0070
Create Date: 2026-08-10

Real-client-IP resolution (clientip.py) counts this many rightmost
X-Forwarded-For entries as proxy-appended and therefore trustworthy. Default 1:
the TLS-terminating reverse proxy the app always deploys behind
(docs/reverse-proxy.md); 2 covers an outer CDN proxy such as Cloudflare.
"""
import sqlalchemy as sa
from alembic import op

revision = "0071"
down_revision = "0070"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "site_settings",
        sa.Column("trusted_proxy_hops", sa.Integer(), nullable=False, server_default="1"),
    )


def downgrade() -> None:
    op.drop_column("site_settings", "trusted_proxy_hops")
