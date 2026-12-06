import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Computed,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    PrimaryKeyConstraint,
    Text,
    text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR, UUID
from sqlalchemy.orm import Mapped, mapped_column

from roundtable.models import Base
from roundtable.models.base import CreatedAtMixin, TimestampMixin

# Same stripped-HTML tsvector approach as posts/comments (see post.BODY_SEARCH_EXPR)
# so chat is searchable through the shared FTS path.
BODY_SEARCH_EXPR = "to_tsvector('english', regexp_replace(coalesce(body_html, ''), '<[^>]+>', ' ', 'g'))"


class Room(Base, TimestampMixin):
    __tablename__ = "rooms"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # dm = 1:1 direct message (membership defines participants); standing =
    # admin-managed named community room.
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str | None] = mapped_column(Text, nullable=True)  # standing rooms; DMs derive from members
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    # This room's membership is DERIVED, not hand-managed: its members are
    # exactly the people who qualify, recomputed whenever anything that decides
    # that changes. `room_auto_roles` narrows WHO — no rows means everyone.
    #
    # A room is one kind or the other and never both. Hand-editing the members
    # of a derived room is refused rather than merged, because a mixed mode
    # would mean the answer to "who is in here" is the audience plus or minus
    # an invisible set nobody can see. Membership is mandatory either way: mute,
    # don't leave.
    #
    # Standing rooms only.
    auto_join: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # The space this channel belongs to. NULL = the MAIN space: an admin-managed
    # standing room, or a DM. A group's channels all carry its id, which is also
    # how a promotion learns which audience its post belongs to.
    group_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("groups.id", ondelete="CASCADE"), nullable=True
    )
    # Where this channel sits in the sidebar, FOR EVERYBODY. Not a preference:
    # an admin arranges the community's rooms and every member sees that
    # arrangement, because the point of a fixed order is that people can point
    # at a channel without reading the list first.
    #
    # Ordering is WITHIN a space — `group_id` already partitions the rooms, so
    # one column serves a space's channels and the main space's alike. DMs are
    # not places and have no position (they stay at 0 and sort by recency); see
    # chat.ordering for the one place that assigns it.
    position: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"), default=0)

    __table_args__ = (
        CheckConstraint("kind IN ('dm', 'standing')", name="ck_rooms_kind"),
        Index("ix_rooms_group", "group_id"),
        # The sidebar's read path: every client asks for "this space's channels
        # in order" on every load.
        Index("ix_rooms_group_position", "group_id", "position"),
    )


class RoomAutoRole(Base):
    """One role that qualifies somebody for an audience room.

    `rooms.auto_join` says a room's membership is DERIVED rather than
    hand-managed. These rows narrow who from: no rows means everyone, and any
    row means "holds at least one of these".

    ANY rather than all. A member wears several titles, and a room needing every
    one of two roles is a room almost nobody can reach — which is not what an
    operator picking two roles is asking for.
    """

    __tablename__ = "room_auto_roles"

    room_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rooms.id", ondelete="CASCADE"), nullable=False
    )
    role_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("roles.id", ondelete="CASCADE"), nullable=False
    )

    __table_args__ = (
        PrimaryKeyConstraint("room_id", "role_id", name="pk_room_auto_roles"),
        # Indexed from the role side because that is the direction the dangerous
        # question runs: "which rooms does deleting this role change?"
        #
        # CASCADE alone would answer it destructively. A room scoped to one role
        # would lose its only row and — by this table's own rule, no rows means
        # everyone — silently become readable by the whole community. That is
        # the exact failure a private room exists to prevent, arriving through a
        # deletion nobody connected to it. So `delete_role` turns any room it
        # would empty into a hand-managed one first (chat.audience.orphan_rooms):
        # the room stops growing and keeps precisely the members it had.
        Index("ix_room_auto_roles_role", "role_id"),
    )


class RoomMember(Base, CreatedAtMixin):
    __tablename__ = "room_members"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    room_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rooms.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[str] = mapped_column(Text, nullable=False, default="member")  # member | admin
    # "Read up to" marker — drives unread counts and read receipts without a row
    # per message.
    last_read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Per-user rail prefs. pin_order NULL = unpinned; else the user's sort index
    # among their pinned rooms (drag-reorder rewrites it).
    pin_order: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # How much this room is allowed to interrupt you:
    #   all      — every message reaches you
    #   mentions — only a message that names you (the default, and what the
    #              whole app did before this column existed)
    #   none     — nothing, and the room stops appearing in catch-up
    # It replaced a `muted` boolean, which offered the choice between drowning
    # and going deaf and nothing in between. Read it through
    # notifications.levels.should_notify — the meaning lives there, once.
    notify_level: Mapped[str] = mapped_column(Text, nullable=False, default="mentions")

    __table_args__ = (
        CheckConstraint("role IN ('member', 'admin')", name="ck_room_member_role"),
        CheckConstraint(
            "notify_level IN ('all', 'mentions', 'none')", name="ck_room_member_notify_level"
        ),
        UniqueConstraint("room_id", "user_id", name="uq_room_member"),
        Index("ix_room_members_user", "user_id"),
        Index("ix_room_members_room", "room_id"),
    )


class Message(Base, TimestampMixin):
    __tablename__ = "messages"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    room_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rooms.id", ondelete="CASCADE"), nullable=False
    )
    author_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    # Quote-reply target (self-FK). SET NULL so deleting the original keeps the reply.
    reply_to_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("messages.id", ondelete="SET NULL"), nullable=True
    )
    # Set when this message is a reply to a promoted post rather than part of
    # the channel. It keeps its room, so membership, reactions, edits,
    # moderation and live updates all work as for any message; the channel's
    # own reads leave it out with `in_channel()`, and the post shows it.
    # CASCADE: a reply has no home once its post is gone, and setting it NULL
    # would drop it into the channel's history out of nowhere.
    thread_post_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("posts.id", ondelete="CASCADE"), nullable=True
    )
    # The sender's own id for this message, minted before the request goes out.
    #
    # It exists so a message can be identified BEFORE the server has seen it,
    # which is what lets a client hold an unsent message on disk and later match
    # it against the real one — arriving both as this call's response and over
    # the realtime socket — without showing it twice.
    #
    # It also makes sending idempotent, which fixes a bug that predates any of
    # that: a request that times out after the server committed leaves the
    # sender to press the button again and post the same thing twice.
    #
    # Nullable because the web client doesn't send one and doesn't need to; a
    # tab that is gone has no outbox to reconcile.
    client_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    body_json: Mapped[dict] = mapped_column(JSONB, nullable=False)
    body_html: Mapped[str] = mapped_column(Text, nullable=False)
    body_search: Mapped[str | None] = mapped_column(
        TSVECTOR, Computed(BODY_SEARCH_EXPR, persisted=True), nullable=True
    )
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # Room-admin / site-admin pin. pinned_by keeps who pinned (SET NULL on user delete).
    pinned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    pinned_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # Optional active window for the pin (NULL start = active now, NULL expiry =
    # never lapses) so pins can be scheduled ahead and don't sit forever.
    pin_starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    pin_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("ix_messages_room", "room_id", "created_at"),
        # Scoped to the author, not global: a client id is only unique because
        # the client made it that way, and one member's collision — accidental
        # or not — must not be able to hide another member's message. Partial,
        # because the web sends none and NULLs would otherwise dominate it.
        Index(
            "uq_messages_client_id",
            "author_id",
            "client_id",
            unique=True,
            postgresql_where=text("client_id IS NOT NULL"),
        ),
        # The DOWNWARD reply edge: given a message, find what answers it.
        # Partial because most messages aren't replies, and the query only ever
        # wants the ones that are.
        Index(
            "ix_messages_reply_to",
            "reply_to_id",
            postgresql_where=text("reply_to_id IS NOT NULL"),
        ),
        # A post's replies, oldest first. Partial: almost every message is in
        # a channel rather than on a post.
        Index(
            "ix_messages_thread_post",
            "thread_post_id",
            "created_at",
            postgresql_where=text("thread_post_id IS NOT NULL"),
        ),
    )


def in_channel():
    """The condition every read of a channel's own messages carries: a reply to
    a promoted post lives in the same room but belongs to the post, so the
    timeline, unread counts, mentions on the rail, the room's preview line,
    burst detection and search all leave it out."""
    return Message.thread_post_id.is_(None)
