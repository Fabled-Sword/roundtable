import uuid

from sqlalchemy import Boolean, ForeignKey, Integer, PrimaryKeyConstraint, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from roundtable.models import Base
from roundtable.models.base import TimestampMixin


class Role(Base, TimestampMixin):
    """A grantable "title": a named, colored badge that carries a set of
    capabilities. Users may hold several (capabilities are the union)."""

    __tablename__ = "roles"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    color: Mapped[str] = mapped_column(Text, nullable=False, default="#4A5D7E")
    # Higher position wins when picking a user's primary (displayed) badge.
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Whether `@name` reaches this role's members. The switch that keeps role
    # mentions from becoming the `@everyone` the product leaves out: a role every
    # member holds would otherwise be exactly that (migration 0075).
    mentionable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    def to_badge(self) -> dict:
        """What a badge needs. Deliberately without `mentionable` — a badge is
        drawn next to a name, and whether the role can be pinged is not part of
        wearing it."""
        return {"id": str(self.id), "name": self.name, "color": self.color, "position": self.position}

    def to_dict(self) -> dict:
        """The admin view: the badge plus what an operator can tune."""
        return {**self.to_badge(), "mentionable": self.mentionable}


class RoleCapability(Base):
    __tablename__ = "role_capabilities"

    role_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("roles.id", ondelete="CASCADE"), nullable=False
    )
    capability: Mapped[str] = mapped_column(Text, nullable=False)

    __table_args__ = (PrimaryKeyConstraint("role_id", "capability", name="pk_role_capabilities"),)


class UserRole(Base):
    __tablename__ = "user_roles"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    role_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("roles.id", ondelete="CASCADE"), nullable=False
    )

    __table_args__ = (PrimaryKeyConstraint("user_id", "role_id", name="pk_user_roles"),)
