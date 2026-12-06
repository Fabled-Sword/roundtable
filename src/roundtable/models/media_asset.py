import uuid

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Index, Integer, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from roundtable.models import Base
from roundtable.models.base import CreatedAtMixin


class MediaAsset(Base, CreatedAtMixin):
    """An uploaded image, processed into responsive WebP renditions.

    Created by POST /api/media/upload before it is attached to anything, so the
    composer can upload first and reference the asset when the post is created.
    Unreferenced assets are orphan-collectable later.

    Every asset belongs to its uploader's photo gallery: whatever a member
    uploads, to a profile or into a conversation, lands in one stream on their
    profile. `source` records how it got there and `visibility` who may see it
    there.

    **`visibility` governs the GALLERY, not the message the image was shared
    into.** Marking a photo private removes it from the profile grid; it does
    not retract it from the DM or channel where it already landed. Nothing here
    can un-share something.
    """

    __tablename__ = "media_assets"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(Text, nullable=False, default="image")
    mime: Mapped[str] = mapped_column(Text, nullable=False)  # output mime (image/webp, audio/*, octet-stream)
    # What the uploader called it. Metadata only — never a path, never trusted:
    # it is what a download is offered as and what the clients show. Null for
    # images and clips, which have no name worth keeping.
    filename: Mapped[str | None] = mapped_column(Text, nullable=True)
    byte_size: Mapped[int] = mapped_column(Integer, nullable=False)  # original upload size
    # Null for audio, which has no dimensions. Deliberately nullable rather than
    # zero: a client dividing by height to get an aspect ratio should fail
    # loudly on a clip, not quietly compute nonsense.
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)  # source dimensions
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Null for images. The one thing worth knowing about a clip before playing it.
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Whether the SOURCE had more than one frame. Set synchronously at upload
    # from a header read, never from the transcode — see `transcode_state`.
    animated: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    # How the animated rendition is getting on. NULL for anything static, which
    # is almost everything. Three states, and no picture is shown for two of
    # them — an unlanded animation renders as a placeholder in message bodies
    # and is absent from every gallery, because a still on screen is the report
    # that the upload worked (media/transcode.py):
    #
    #   pending — queued or running; a spinner renders meanwhile
    #   ready   — renditions["animated"] exists and plays, and the still is the
    #             poster it pauses on
    #   failed  — every way this can end badly, with `transcode_error` saying
    #             which. Always retryable: the source is kept for a week, and
    #             the walls a transcode hits (the width ceiling, the pixel
    #             budget, the time budget) are all operator settings, so "ask an
    #             admin, then try again" is a real answer rather than a
    #             consolation.
    #
    # A refusal on size is `failed` too, not a state of its own: the ceiling is
    # a number an admin can change, so a retry can succeed.
    transcode_state: Mapped[str | None] = mapped_column(Text, nullable=True)
    # A finished sentence, shown verbatim to the OWNER and to nobody else
    # (GET /api/media/<id>/transcode). Never rendered into body_html, which one
    # pass builds for every reader in the room.
    transcode_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    # {"320": "2026/06/<hex>_320.webp", "800": ..., "1600": ...} — relative paths
    # under MEDIA_ROOT. Targets larger than the source collapse onto the same file.
    #
    # Audio has exactly one entry, {"source": ...}: a clip is stored as uploaded
    # and there is nothing to resize. Kept in the same column rather than given
    # its own so unlinking, orphan collection and serving stay one code path.
    renditions: Mapped[dict] = mapped_column(JSONB, nullable=False)
    # direct = uploaded straight to the gallery; shared = swept up from a message
    # the uploader sent. Defaults to `shared` because that is how an asset gets
    # here today: /api/media/upload feeds the composer, and only the gallery
    # upload endpoint says otherwise.
    source: Mapped[str] = mapped_column(
        Text, nullable=False, default="shared", server_default="shared"
    )
    # members = anyone who can see the profile; private = the owner alone.
    #
    # Fails CLOSED, and deliberately: an image's real audience is set by where it
    # was shared, and most rooms are narrower than the community — a DM is two
    # people, a group channel is that group. Defaulting to `members` would lift a
    # DM photo onto a community-visible profile with no error and no diff to
    # notice. So collection widens nothing; `members` is written only where it is
    # earned (a main-space standing room) or where the owner asks for it.
    visibility: Mapped[str] = mapped_column(
        Text, nullable=False, default="private", server_default="private"
    )
    # Where this photo was FIRST shared — the bucket it sorts into, on the
    # owner's profile and in that channel's own gallery. NULL means it was
    # uploaded straight to a profile and never sent anywhere.
    #
    # First-wins, so re-sharing an old picture doesn't move it out of the bucket
    # people already found it in. SET NULL rather than CASCADE on purpose: a
    # deleted channel must not take its members' photos with it. The picture is
    # theirs; only the label it sorted under is gone.
    room_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rooms.id", ondelete="SET NULL"), nullable=True
    )

    __table_args__ = (
        CheckConstraint("kind IN ('image', 'audio', 'file')", name="ck_media_kind"),
        CheckConstraint("source IN ('direct', 'shared')", name="ck_media_source"),
        CheckConstraint("visibility IN ('members', 'private')", name="ck_media_visibility"),
        CheckConstraint(
            "transcode_state IS NULL OR transcode_state IN"
            " ('pending', 'ready', 'failed')",
            name="ck_media_transcode_state",
        ),
        Index("ix_media_owner", "owner_id"),
        # The gallery query: one owner's photos, newest first.
        Index("ix_media_gallery", "owner_id", "created_at"),
        # The channel gallery: one room's photos, newest first.
        Index("ix_media_room", "room_id", "created_at"),
    )

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "kind": self.kind,
            "mime": self.mime,
            "filename": self.filename,
            "width": self.width,
            "height": self.height,
            "duration_ms": self.duration_ms,
            "animated": self.animated,
            "transcode_state": self.transcode_state,
            # `transcode_error` is deliberately NOT here. This dict is what a
            # gallery hands every viewer who can see the photo, and the reason a
            # member's upload failed is the member's. It has one reader and one
            # route: GET /api/media/<id>/transcode, owner only.
            "byte_size": self.byte_size,
            # A file has no rendition worth a URL and must never be addressed
            # under /media/ — its only address is the download route, which is
            # what sets the attachment disposition (media/files.py).
            "renditions": (
                {}
                if self.kind == "file"
                else {label: f"/media/{path}" for label, path in self.renditions.items()}
            ),
            "url": f"/api/media/file/{self.id}" if self.kind == "file" else None,
            "source": self.source,
            "visibility": self.visibility,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }

    def gallery_dict(self, origin: dict | None = None) -> dict:
        """`to_dict` plus where the photo came from.

        `origin` is resolved by the caller against the VIEWER, not baked in from
        `room_id` — a room's name is information in its own right, and a photo
        the owner has made visible must not carry the name of the private group
        or the DM it came from. The caller passes None to withhold it.

        `bucket` is the filter key this photo sorts under, and exists because
        `origin: null` alone is ambiguous: it would mean both "never shared
        anywhere" and "shared somewhere you can't be told about". A client
        can't decrement the right filter chip from that. Null bucket means
        withheld; `"uploads"` means there genuinely is no room.
        """
        bucket = "uploads" if self.room_id is None else (origin and str(self.room_id))
        return {**self.to_dict(), "origin": origin, "bucket": bucket or None}
