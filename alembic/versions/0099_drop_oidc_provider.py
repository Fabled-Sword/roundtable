"""Drop the four tables behind the OIDC identity provider.

Roundtable was built to be an identity provider as well as a consumer of one:
the Phase-0 design had a family of FabledSword apps sharing one login, with
Roundtable issuing it. That plan went away and the endpoints stayed
(`/.well-known/openid-configuration`, `/oidc/jwks`, `/oidc/authorize`,
`/oidc/token`, `/oidc/userinfo`).

They were not merely unused. They were **unreachable**: `/oidc/authorize`
requires a matching row in `oidc_clients`, and nothing in the product could
create one — no admin route, no API, no UI. Registering a relying party meant
hand-inserting a row into Postgres. So this removes an authentication surface
that no legitimate flow ever entered, and that had no test asserting anything
about it.

"the auth provider feature is likely very stale because it's reason for
inception has evaporated and I don't believe it is needed going forward".

What is destroyed: on a real instance, one auto-generated RSA signing key. The
other three tables can only hold rows if somebody registered a client by hand
and used it. Nothing here is a record of a member — the signing key is the
instance's own, and codes and refresh tokens are short-lived credentials that
have no meaning once the endpoints that mint them are gone.

Kept, and worth stating because the names are one letter apart: the RELYING
party stays. `auth_providers` (the "Sign in with Google/Authentik" buttons) and
`external_identities` are a different feature pointing the other direction, and
are untouched.

Revision ID: 0099
Revises: 0098
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0099"
down_revision = "0098"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Children before parents: both code and token tables carry a users FK.
    op.drop_table("oidc_refresh_tokens")
    op.drop_table("oidc_authorization_codes")
    op.drop_table("oidc_clients")
    op.drop_table("oidc_signing_keys")


def downgrade() -> None:
    # The schema comes back empty — mirroring 0004, which is where these came
    # from. There is no data to restore and there should not be: a signing key
    # regenerates itself, and a code or refresh token that outlived its
    # endpoints would be a credential nothing can verify.
    op.create_table(
        "oidc_signing_keys",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("kid", sa.Text(), nullable=False, unique=True),
        sa.Column("algorithm", sa.Text(), nullable=False, server_default="RS256"),
        sa.Column("private_key_pem", sa.Text(), nullable=False),
        sa.Column("public_key_pem", sa.Text(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "oidc_clients",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("client_id", sa.Text(), nullable=False, unique=True),
        sa.Column("client_secret_hash", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("redirect_uris", JSONB(), nullable=False),
        sa.Column("allowed_scopes", sa.Text(), nullable=False, server_default="openid email profile"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "oidc_authorization_codes",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("code", sa.Text(), nullable=False, unique=True),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("client_id", sa.Text(), nullable=False),
        sa.Column("redirect_uri", sa.Text(), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("nonce", sa.Text(), nullable=True),
        sa.Column("code_challenge", sa.Text(), nullable=True),
        sa.Column("code_challenge_method", sa.Text(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "oidc_refresh_tokens",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("token", sa.Text(), nullable=False, unique=True),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("client_id", sa.Text(), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
