"""multi-provider OIDC auth registry

Revision ID: 0045
Revises: 0044
Create Date: 2026-07-14

Replace the single hardcoded Authentik SSO config (three columns on
site_settings) with an auth_providers table — one row per OIDC provider an admin
wires up. Any existing Authentik config is migrated into a seeded 'authentik' row
so current SSO logins keep working, then the site_settings columns are dropped.
"""
import uuid

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "0045"
down_revision = "0044"
branch_labels = None
depends_on = None

DEFAULT_SCOPES = "openid email profile"


def upgrade() -> None:
    op.create_table(
        "auth_providers",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("slug", sa.Text(), nullable=False),
        sa.Column("display_name", sa.Text(), nullable=False),
        sa.Column("issuer", sa.Text(), nullable=False),
        sa.Column("client_id", sa.Text(), nullable=False),
        sa.Column("client_secret", sa.Text(), nullable=True),
        sa.Column("scopes", sa.Text(), nullable=False, server_default=DEFAULT_SCOPES),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("sort_index", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("slug", name="uq_auth_providers_slug"),
    )

    # Carry an already-configured Authentik provider forward into the new table so
    # a running instance's SSO keeps working across the upgrade.
    conn = op.get_bind()
    row = conn.execute(
        sa.text(
            "SELECT authentik_issuer, authentik_client_id, authentik_client_secret "
            "FROM site_settings WHERE id = 1"
        )
    ).first()
    if row and row[0] and row[1]:
        conn.execute(
            sa.text(
                "INSERT INTO auth_providers "
                "(id, slug, display_name, issuer, client_id, client_secret, scopes, enabled, sort_index) "
                "VALUES (:id, 'authentik', 'Authentik', :issuer, :client_id, :client_secret, :scopes, true, 0)"
            ),
            {
                "id": str(uuid.uuid4()),
                "issuer": row[0],
                "client_id": row[1],
                "client_secret": row[2],
                "scopes": DEFAULT_SCOPES,
            },
        )

    op.drop_column("site_settings", "authentik_issuer")
    op.drop_column("site_settings", "authentik_client_id")
    op.drop_column("site_settings", "authentik_client_secret")


def downgrade() -> None:
    op.add_column("site_settings", sa.Column("authentik_issuer", sa.Text(), nullable=True))
    op.add_column("site_settings", sa.Column("authentik_client_id", sa.Text(), nullable=True))
    op.add_column("site_settings", sa.Column("authentik_client_secret", sa.Text(), nullable=True))

    # Best-effort restore of the Authentik row into the legacy columns.
    conn = op.get_bind()
    row = conn.execute(
        sa.text(
            "SELECT issuer, client_id, client_secret FROM auth_providers WHERE slug = 'authentik'"
        )
    ).first()
    if row:
        conn.execute(
            sa.text(
                "UPDATE site_settings SET authentik_issuer = :issuer, "
                "authentik_client_id = :client_id, authentik_client_secret = :client_secret "
                "WHERE id = 1"
            ),
            {"issuer": row[0], "client_id": row[1], "client_secret": row[2]},
        )

    op.drop_table("auth_providers")
