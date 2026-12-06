"""Sign-in providers gain a kind: OIDC, or a plain-OAuth2 adapter such as Patreon

Revision ID: 0106
Revises: 0105
Create Date: 2026-10-17

Every existing row is an OIDC provider and reads as one. The value is checked
against auth/oauth2.py's registry in the admin routes rather than by a CHECK
constraint, so a new adapter is code alone.
"""
import sqlalchemy as sa
from alembic import op

revision = "0106"
down_revision = "0105"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("auth_providers", sa.Column("kind", sa.Text(), nullable=False, server_default="oidc"))


def downgrade():
    op.drop_column("auth_providers", "kind")
