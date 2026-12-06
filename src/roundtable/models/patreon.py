"""A Patreon campaign connected to this instance, its tiers, and what each tier grants.

Payment stays on Patreon. Roundtable only reads who is entitled to which tier,
and turns that into membership here: each tier can let its patrons into a
space, give them a role, or both (patreon/sync.py).
"""
import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, PrimaryKeyConstraint, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from roundtable.models import Base
from roundtable.models.base import TimestampMixin

GRANT_SPACE = "space"
GRANT_ROLE = "role"


class PatreonCampaign(Base, TimestampMixin):
    """The creator's campaign, connected once by an admin who owns it on Patreon.

    At most one per instance: Roundtable is the home of one community. The
    tokens are the creator's, scoped to reading the campaign and its members,
    and are refreshed before they expire.
    """

    __tablename__ = "patreon_campaigns"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # The Patreon sign-in provider: its client made the connection, and its
    # slug is how a patron's Patreon account is found among linked identities.
    provider_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("auth_providers.id", ondelete="CASCADE"), nullable=False
    )
    campaign_id: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False, default="")
    access_token: Mapped[str] = mapped_column(Text, nullable=False)
    refresh_token: Mapped[str] = mapped_column(Text, nullable=False)
    token_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # How the last sync went, shown on the admin card. A sync that fails
    # changes no membership, so the error is the only sign of it.
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Patrons entitled to any tier at the last sync, and how many of them
    # have signed in here with Patreon.
    patron_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    linked_count: Mapped[int | None] = mapped_column(Integer, nullable=True)


class PatreonTier(Base):
    """One tier of the campaign, and what being entitled to it grants here.

    Refreshed from Patreon on every sync; the space and role are the admin's.
    A space or role deleted here unmaps itself rather than blocking the delete.
    """

    __tablename__ = "patreon_tiers"

    tier_id: Mapped[str] = mapped_column(Text, primary_key=True)
    title: Mapped[str] = mapped_column(Text, nullable=False, default="")
    amount_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    group_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("groups.id", ondelete="SET NULL"), nullable=True
    )
    role_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("roles.id", ondelete="SET NULL"), nullable=True
    )


class PatreonGrant(Base):
    """A space or role the sync gave someone, so it can take it back when the
    pledge ends.

    Only what the sync itself added is recorded. Someone who was already in
    the space, or already held the role, keeps it when their pledge lapses:
    they had it before Patreon had anything to do with it.
    """

    __tablename__ = "patreon_grants"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    # A group or a role id, by kind. No foreign key, since it is one of two
    # tables; a grant whose target was deleted is dropped at the next sync.
    target_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)

    __table_args__ = (
        PrimaryKeyConstraint("user_id", "kind", "target_id", name="pk_patreon_grants"),
        CheckConstraint("kind IN ('space', 'role')", name="ck_patreon_grants_kind"),
    )
