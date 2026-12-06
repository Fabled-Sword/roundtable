import uuid

from sqlalchemy import Boolean, Integer, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from roundtable.models import Base
from roundtable.models.base import TimestampMixin

# openid is required; email + profile get us the sub/email/name claims the
# link-or-create flow reads. Admin can widen per provider if needed.
DEFAULT_OIDC_SCOPES = "openid email profile"


class AuthProvider(Base, TimestampMixin):
    """A configured external OIDC identity provider (social / SSO login).

    Replaces the single hardcoded Authentik config (three columns on
    site_settings): each row is one provider an admin has wired up, surfaced as a
    login button when ``enabled``. The flow is pure OIDC-discovery — the issuer
    resolves every endpoint — so any standards-compliant provider (Google,
    Authentik, Auth0, Keycloak, …) is just a row, no code change.
    """

    __tablename__ = "auth_providers"

    # "oidc" (discovery, the default) or the name of a plain-OAuth2 adapter in
    # auth/oauth2.py, such as "patreon". Validated against that registry in the
    # admin routes rather than by a CHECK, so adding an adapter needs no migration.
    kind: Mapped[str] = mapped_column(Text, nullable=False, default="oidc", server_default="oidc")

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # URL-safe stable key: used in the callback path (/api/auth/oidc/<slug>/...) and
    # written verbatim as user_external_identities.provider — NEVER change it once a
    # user has linked, or their identity row is orphaned. That's why it's not editable.
    slug: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    display_name: Mapped[str] = mapped_column(Text, nullable=False)
    issuer: Mapped[str] = mapped_column(Text, nullable=False)
    client_id: Mapped[str] = mapped_column(Text, nullable=False)
    # Public clients (PKCE-only) may omit the secret; most providers require it.
    client_secret: Mapped[str | None] = mapped_column(Text, nullable=True)
    scopes: Mapped[str] = mapped_column(
        Text, nullable=False, default=DEFAULT_OIDC_SCOPES, server_default=DEFAULT_OIDC_SCOPES
    )
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    # Login-button ordering; lower first.
    sort_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")

    __table_args__ = (UniqueConstraint("slug", name="uq_auth_providers_slug"),)

    @property
    def is_usable(self) -> bool:
        return bool(self.enabled and self.issuer and self.client_id)

    def to_public_dict(self) -> dict:
        # Login-button data for /api/config (unauthenticated): no secrets.
        return {"slug": self.slug, "label": self.display_name}

    def to_admin_dict(self) -> dict:
        # Admin console. The secret is never returned — only whether one is set —
        # so PATCH leaves it unchanged unless a new value is entered.
        return {
            "id": str(self.id),
            "kind": self.kind,
            "slug": self.slug,
            "display_name": self.display_name,
            "issuer": self.issuer,
            "client_id": self.client_id,
            "client_secret_set": bool(self.client_secret),
            "scopes": self.scopes,
            "enabled": self.enabled,
            "sort_index": self.sort_index,
        }
