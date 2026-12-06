"""Two switches for the headers that can lock a deployment out: CSP and HSTS

Revision ID: 0105
Revises: 0104
Create Date: 2026-10-17

    site_settings.csp_enforce   — the measured content policy, enforcing
    site_settings.hsts_enabled  — Strict-Transport-Security over HTTPS

Both default off. The content policy is sent report-only until an operator who
has read the reports turns enforcement on; HSTS is the one header a browser
remembers after the operator changes their mind, so it is opted into, never
inherited (security/headers.py).
"""
import sqlalchemy as sa
from alembic import op

revision = "0105"
down_revision = "0104"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("site_settings", sa.Column("csp_enforce", sa.Boolean(), nullable=False, server_default="false"))
    op.add_column("site_settings", sa.Column("hsts_enabled", sa.Boolean(), nullable=False, server_default="false"))


def downgrade():
    op.drop_column("site_settings", "hsts_enabled")
    op.drop_column("site_settings", "csp_enforce")
