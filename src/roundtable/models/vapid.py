import uuid

from sqlalchemy import Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from roundtable.models import Base
from roundtable.models.base import CreatedAtMixin


class VapidKey(Base, CreatedAtMixin):
    """Singleton VAPID keypair for Web Push (one row)."""

    __tablename__ = "vapid_keys"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    application_server_key: Mapped[str] = mapped_column(Text, nullable=False)  # base64url public key
    private_pem: Mapped[str] = mapped_column(Text, nullable=False)
