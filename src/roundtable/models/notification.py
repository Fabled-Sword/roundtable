import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from roundtable.models import Base
from roundtable.models.base import CreatedAtMixin

# Kinds gated by a CHECK whitelist — adding a kind later needs a same-change
# DROP/ADD CONSTRAINT migration.
NOTIFICATION_KINDS = (
    "mention",
    # Nothing sends this kind; it stays valid for rows that already carry it,
    # as `group_added` below does.
    "comment_on_post",
    # Never sent, by design. Replying notifies nobody: a reply is how a
    # conversation threads, so notifying per reply
    # turns a busy exchange into a notification per message. Promotion is the
    # verb for reaching somebody who is not watching. Whitelisted anyway, so
    # reversing that is a change at the emitter and nowhere else.
    "reply",
    "report", "appeal", "achievement",
    # Handle-change request lifecycle: request → admins; approved/rejected → member.
    "handle_request", "handle_approved", "handle_rejected",
    # Added to a group (source points at the group). HISTORICAL — no code path
    # emits this since 0053 replaced direct adds with invitations. Kept so rows
    # written before that change stay valid.
    "group_added",
    # Joining a group, from both ends: an owner asks you (group_invite), you ask
    # an owner (group_join_request), the owner says yes (group_join_approved).
    # A decline notifies nobody — a silent no is kinder than a notified one.
    "group_invite", "group_join_request", "group_join_approved",
    # Group review, added by 0054. These were missing here for three migrations
    # while the database had them — which is how 0064 rebuilt the CHECK from
    # this list and silently dropped them (fixed by 0065). The database was
    # right; this file was the stale copy that looked authoritative.
    "group_submitted", "group_approved", "group_rejected",
    # Someone said you're in a photo (source points at the media asset). No
    # counterpart for the removal: being taken out of a photo is nobody's news
    # but yours, and notifying the person who added you would make removing
    # yourself feel like an accusation.
    "photo_tag",
    # Somebody lifted a stretch of conversation you took part in into the
    # stream. Points at the promoted POST, so following it lands on the thread
    # your words are now part of.
    "promoted",
    # Somebody reacted to something you wrote (source points at the message or
    # the post). Written already-READ when the recipient had it in view as it
    # landed — see chat/viewing.py. Only the react, never the un-react: taking
    # an emoji back is not an event anybody needs announced.
    "reaction",
    # Gaining or losing a title, and — nested inside the one notification — the
    # channels it opens or closes. One per CAUSE, never one per room: a role
    # that opens four channels would otherwise arrive as four notifications,
    # none of which says why.
    "role_granted", "role_revoked",
    # Somebody named you into a hand-managed room: an admin adding you, or a
    # member starting a group conversation with you in it. There is no
    # counterpart for a room arriving through an AUDIENCE — that is
    # everyone-style membership, and being in the community's channels because
    # you are in the community is not news.
    "room_added",
    # A space changed hands. Two kinds rather than one because the two ends are
    # different news: `granted` reaches the person who now owns it, `revoked`
    # only ever reaches somebody whose space was moved by an INSTANCE ADMIN —
    # an owner who hands their own space over already knows. Deliberately not
    # spelled `role_*`: that pair is about community-wide titles, and a space's
    # ownership is a different scope with the same English word.
    "group_owner_granted", "group_owner_revoked",
    # You reached a new level. Actorless and a whole sentence, like
    # `achievement`; source points at the member themselves (source_type
    # "level"), and there is one per recompute however many levels were
    # crossed — the push names the number.
    "level_up",
    # Somebody gave you a gold star (posts/gold_stars.py) — the scarce 🌟
    # reaction. Its own kind rather than a `reaction` because it is rarer and
    # louder: a member gets a few a month at most, and "reacted to what you
    # wrote" would bury the one thing that was meant to stand out. Source
    # points at the message or post, like `reaction`.
    "gold_star",
    # A Patreon pledge let you into a space or gave you a role, or its end took
    # one away (patreon/sync.py). Actorless and whole sentences: nobody did it,
    # the pledge did. Source points at the space ("group") or the role.
    "pledge_granted", "pledge_lapsed",
)


class Notification(Base, CreatedAtMixin):
    __tablename__ = "notifications"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # Recipient.
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    # Who triggered it (commenter / mentioner) — needed to render "X commented".
    # CASCADE: if the actor is deleted the notification loses meaning.
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    # Polymorphic source that the notification points at (post | comment).
    source_type: Mapped[str] = mapped_column(Text, nullable=False)
    source_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "kind IN ('mention', 'comment_on_post', 'reply', 'report', 'appeal', "
            "'achievement', 'handle_request', 'handle_approved', 'handle_rejected', "
            "'group_added', 'group_invite', 'group_join_request', "
            "'group_join_approved', 'group_submitted', 'group_approved', "
            "'group_rejected', 'photo_tag', 'promoted', 'reaction', "
            "'role_granted', 'role_revoked', 'room_added', "
            "'group_owner_granted', 'group_owner_revoked', 'level_up', 'gold_star', "
            "'pledge_granted', 'pledge_lapsed')",
            name="ck_notifications_kind",
        ),
        # Unread-inbox load: filter by user + read_at, newest first.
        Index("ix_notifications_inbox", "user_id", "read_at", "created_at"),
    )
