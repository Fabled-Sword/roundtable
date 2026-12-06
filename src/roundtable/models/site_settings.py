import re

from sqlalchemy import Boolean, CheckConstraint, Integer, Text

from roundtable.media.files import parse_extensions
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from roundtable.models import Base
from roundtable.models.base import TimestampMixin

# Registration posture. invite = self-signup needs a valid invite (default, for a
# closed community); open = anyone; closed = nobody (existing users still log in).
REGISTRATION_MODES = ("invite", "open", "closed")
# Whether members may create their own groups, and on what terms.
GROUP_CREATION_MODES = ("off", "open", "approval")

# Public STUN fallback when the operator hasn't configured their own. STUN is a
# free, zero-load hole-punch helper, so defaulting to working ones
# means voice works out of the box; the operator can replace these in Settings.
DEFAULT_STUN_URLS = ["stun:stun.l.google.com:19302", "stun:stun1.l.google.com:19302"]


def _split_urls(text: str | None) -> list[str]:
    """Parse a whitespace/comma/newline-separated URL list from a settings field."""
    if not text:
        return []
    return [u for u in re.split(r"[\s,]+", text.strip()) if u]


def attachment_extensions_list(configured: str | None) -> list[str]:
    """The effective allowlist, sorted — what the clients render as "pdf, zip, …"."""
    return sorted(parse_extensions(configured))


class SiteSettings(Base, TimestampMixin):
    """Singleton row (id=1) holding admin-tunable, restart-free site config —
    including the SMTP settings, so an operator configures them in the UI instead
    of redeploying. (External OIDC login providers live in
    their own auth_providers table, not here.)"""

    __tablename__ = "site_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    registration_mode: Mapped[str] = mapped_column(Text, nullable=False, default="invite")
    # Forward-facing: when true, any member can mint invites for friends; when
    # false, only admins can. Admin-toggleable in the Settings UI.
    members_can_invite: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    # Whether members may create their own groups: off | open | approval.
    # `approval` sends new groups to a review queue whose purpose is comparative
    # — catching near-duplicates before a community fragments across six
    # overlapping spaces for one interest. Default (see 0054).
    group_creation: Mapped[str] = mapped_column(
        Text, nullable=False, default="approval", server_default="approval"
    )
    # Ceiling on channels per space. Not stinginess — a space with fifty
    # channels is one nobody finds anything in, and the sidebar is shared with
    # every other space a person belongs to.
    group_max_channels: Mapped[int] = mapped_column(
        Integer, nullable=False, default=10, server_default="10"
    )

    # Voice (optional, default OFF). When true, the WebRTC mesh signaling relay
    # accepts join requests and the huddle UI appears; off = no voice UI, no
    # signaling, zero footprint. Admin-toggleable, live.
    voice_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    # The gold star (posts/gold_stars.py): a scarce 🌟 reaction meaning "this
    # was really good". Default OFF — it changes what reacting means for a whole
    # community, so the owner opts in rather than finding it switched on. The
    # allowance is per member, per rolling seven days.
    gold_stars_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    gold_stars_per_week: Mapped[int] = mapped_column(
        Integer, nullable=False, default=3, server_default="3"
    )
    # The two response headers that can lock people out when set wrong
    # (security/headers.py). Off by default: the content policy is reported
    # until enforced, and HSTS is remembered by browsers for a year.
    csp_enforce: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    hsts_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    # ICE configuration for the P2P mesh, admin-tunable. All optional:
    # empty STUN falls back to DEFAULT_STUN_URLS; empty TURN url = STUN-only (no
    # relay). The TURN shared secret is SERVER-ONLY — it mints short-lived
    # ephemeral credentials and is never sent to a client.
    voice_stun_urls: Mapped[str | None] = mapped_column(Text, nullable=True)
    voice_turn_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    voice_turn_realm: Mapped[str | None] = mapped_column(Text, nullable=True)
    voice_turn_secret: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Video and screen share, both default OFF and both gated by voice_enabled —
    # they are tracks on the same mesh call, not separate features.
    #
    # **The caps are the honest part.** In a mesh every sender uploads once PER
    # VIEWER, so a presenter's cost grows with the audience: speech is ~32 kbps
    # and invisible, 720p30 gameplay is 1.5-3 Mbps each and five viewers is most
    # home upstream gone. The numbers below are what a domestic connection
    # actually supports, and the UI states them rather than letting a member
    # discover the ceiling as a stutter and conclude the app is broken.
    video_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    screenshare_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    video_max_participants: Mapped[int] = mapped_column(
        Integer, nullable=False, default=6, server_default="6"
    )
    screenshare_max_viewers: Mapped[int] = mapped_column(
        Integer, nullable=False, default=3, server_default="3"
    )

    # Email / SMTP. Empty smtp_host = email disabled (verify/reset links are
    # logged instead). Configured in the admin Settings UI.
    smtp_host: Mapped[str | None] = mapped_column(Text, nullable=True)
    smtp_port: Mapped[int] = mapped_column(Integer, nullable=False, default=587)
    smtp_username: Mapped[str | None] = mapped_column(Text, nullable=True)
    smtp_password: Mapped[str | None] = mapped_column(Text, nullable=True)
    smtp_from: Mapped[str | None] = mapped_column(Text, nullable=True)
    smtp_use_tls: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    # What this community calls itself. Heads the rail, and names the group its
    # own channels sit under.
    #
    # NOT nullable and not blank-able: every instance of this product was called
    # "Roundtable" because the name was a literal in the sidebar's template, and
    # a community with no name at all is not an improvement on that. The default
    # keeps a vanilla install correct with nobody touching it.
    site_name: Mapped[str] = mapped_column(
        Text, nullable=False, default="Roundtable", server_default="Roundtable"
    )

    # Optional per-instance brand colors (hex, e.g. "#4a6b5c"). Override the
    # default --fs-accent / --fs-secondary tokens across the whole UI; NULL = use
    # the shipped theme default. Public (no secret) — surfaced via /api/config.
    brand_accent: Mapped[str | None] = mapped_column(Text, nullable=True)
    brand_secondary: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Bumped on every community-rule create/update/delete/reorder; drives the
    # per-user on-change resurface banner (compared to users.rules_ack_version).
    rules_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    # The operator's own words at the top of the welcome disclosure — the only
    # part of that page they can write. Everything below it describes what the
    # code does and is therefore the code's to state: an editable copy of a
    # privacy claim is a claim that can drift away from the thing it describes,
    # and this is the one page where that would be a lie rather than a typo.
    welcome_intro: Mapped[str | None] = mapped_column(Text, nullable=True)

    # The internal log (models/log_record.py), bounded TWICE on purpose.
    #
    # `log_retention_days` is the policy an operator reasons about — how far
    # back troubleshooting can reach, and how long an IP address is kept. A
    # window in days does NOT bound a burst, though: a crash loop can write more
    # in an hour than a quiet month, so `log_max_rows` is the ceiling that keeps
    # a bad night off the disk. This whole surface exists because a table with
    # neither grew without limit (rate_limit_events), so it gets both.
    log_retention_days: Mapped[int] = mapped_column(
        Integer, nullable=False, default=14, server_default="14"
    )
    log_max_rows: Mapped[int] = mapped_column(
        Integer, nullable=False, default=200000, server_default="200000"
    )
    # Off by default: only failed and slow requests are recorded. On, every
    # request is — the switch to flip while actively reproducing something, and
    # to turn off afterwards.
    log_capture_all_requests: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )

    # Admin-tunable engagement-engine knobs (engagement/config.py). NULL = defaults.
    engagement_config: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    # How long READ notifications are kept before the nightly sweep deletes them
    # (retention.py). Unread rows are never swept — the row is the durable copy.
    # 0 = keep forever. 90 days default: long enough to scroll back through a
    # season, short enough that the table stops growing without bound.
    notification_retention_days: Mapped[int] = mapped_column(
        Integer, nullable=False, default=90, server_default="90"
    )

    # How full the disk holding the media root has to be before the storage card
    # stops reporting and starts warning. 0 = never warn.
    #
    # A setting rather than a constant because that card measures the whole
    # FILESYSTEM, so the right number is a property of the box: 80% of 15 TB is
    # three terabytes of headroom, 80% of a 32 GB VPS is six gigabytes.
    storage_warn_percent: Mapped[int] = mapped_column(
        Integer, nullable=False, default=80, server_default="80"
    )

    # How long a file under MEDIA_ROOT that NOTHING in the database points at is
    # kept before the nightly sweep deletes it (retention.py). 0 = never delete.
    #
    # The grace is the correctness guard, not politeness: renditions are written
    # to disk before the row that claims them commits, so a sweep with no grace
    # could take a file in the window between the write and the insert. Age is
    # the only thing separating "orphaned" from "one second old".
    media_orphan_days: Mapped[int] = mapped_column(
        Integer, nullable=False, default=7, server_default="7"
    )

    # The ceiling on an animated upload, as two knobs the operator can move
    # (media/images.py holds the same numbers as the defaults these replace).
    #
    # Width, because it is the cheapest lever on both the bytes a phone
    # downloads and the work it does decoding every frame — motion masks detail,
    # so 480 buys back a lot for very little.
    #
    # The budget is total OUTPUT pixels (frames x width x height), stored in
    # MEGApixels: an operator reads and types 40, not 40000000, and the pipeline
    # multiplies it back up at its one use. Budgeted on pixels rather than a
    # frame count because a frame count is a stand-in for a memory bound that
    # only works if a dimension is silently assumed — 60 frames is nothing at
    # 128px and a lot at 480px.
    animated_max_width: Mapped[int] = mapped_column(
        Integer, nullable=False, default=480, server_default="480"
    )
    animated_budget_mp: Mapped[int] = mapped_column(
        Integer, nullable=False, default=40, server_default="40"
    )
    # How long one animation may take to convert before it is killed.
    #
    # The ceilings above bound the OUTPUT; this bounds the work. They are not
    # the same thing and only one of them was enforced: a decompression bomb is
    # a small file whose frames are enormous, and you cannot measure that until
    # the decode is already underway. With BATCH = 1 an unbounded decode did not
    # just take a long time, it held the transcode lane against every other
    # member for as long as it liked (media/sandbox.py).
    #
    # 60s is far past any honest animation at a 480px ceiling and short enough
    # that a stuck one costs a minute of one core rather than an outage.
    animated_timeout_seconds: Mapped[int] = mapped_column(
        Integer, nullable=False, default=60, server_default="60"
    )

    # How many reverse proxies sit between the client and this app — the number
    # of rightmost X-Forwarded-For entries that were appended by infrastructure
    # the operator controls (clientip.py). 1 = the required TLS proxy alone
    # (docs/reverse-proxy.md); 2 = something like Cloudflare's DNS proxy in
    # front of it. Set too HIGH, resolution reads into the client-supplied part
    # of the header (spoofable); too LOW, every client resolves to the outer
    # proxy's address (rate limits lump everyone together).
    trusted_proxy_hops: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )

    # What a member may attach to a message, beyond pictures. Operator-tunable
    # because "what belongs in our space" is a community decision, not ours: a
    # modding group wants archives and save files, a book club wants documents
    # and neither wants the other's list. Blank = the shipped default
    # (media/files.py); the executable denylist there holds regardless.
    attachment_extensions: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Megabytes, per file. Separate from the env-level upload cap, which bounds
    # what the process will read at all: this is the one an operator changes
    # when a member complains that their save file won't go.
    attachment_max_mb: Mapped[int] = mapped_column(
        Integer, nullable=False, default=25, server_default="25"
    )

    __table_args__ = (
        CheckConstraint("id = 1", name="ck_site_settings_singleton"),
        CheckConstraint(
            "registration_mode IN ('invite', 'open', 'closed')",
            name="ck_site_settings_registration_mode",
        ),
    )

    @property
    def turn_configured(self) -> bool:
        # A usable TURN relay needs both a URL and a secret to mint creds against.
        return bool(self.voice_turn_url and self.voice_turn_secret)

    def turn_urls(self) -> list[str]:
        """The configured TURN relay URL(s) (one field may list several)."""
        return _split_urls(self.voice_turn_url)

    def public_ice_servers(self) -> list[dict]:
        """ICE servers safe to hand an unauthenticated client: STUN only.

        STUN needs no credentials, so it ships in /api/config directly. TURN is
        omitted here because it needs per-user short-lived credentials — the
        client fetches those (and the TURN entry) from the mint endpoint;
        the shared secret never leaves the server.
        """
        return [{"urls": _split_urls(self.voice_stun_urls) or DEFAULT_STUN_URLS}]

    def to_public_dict(self) -> dict:
        # Safe for /api/config (unauthenticated): feature toggles only, no secrets.
        return {
            "registration_mode": self.registration_mode,
            "members_can_invite": self.members_can_invite,
            # Public so the client can hide the "New group" affordance entirely
            # rather than offer a button that 403s.
            "group_creation": self.group_creation,
            "voice_enabled": self.voice_enabled,
            "ice_servers": self.public_ice_servers(),
            # Lets the client know a relay exists so it can fetch ephemeral TURN
            # creds; the secret itself stays server-side.
            "voice_turn_available": self.turn_configured,
            # Video rides the voice call, so it is only ever on when voice is —
            # the client should never offer a camera button on a call that
            # cannot happen.
            "video_enabled": self.voice_enabled and self.video_enabled,
            "screenshare_enabled": self.voice_enabled and self.screenshare_enabled,
            "video_max_participants": self.video_max_participants,
            "screenshare_max_viewers": self.screenshare_max_viewers,
            # The community's own name. Public and unauthenticated on purpose —
            # the login screen is the first place it should appear, and that is
            # the one page nobody is signed in for.
            "site_name": self.site_name,
            # Per-instance brand colors (nullable) applied to the --fs-* tokens.
            "brand_accent": self.brand_accent,
            "brand_secondary": self.brand_secondary,
            # The composer needs both to refuse a file BEFORE uploading it —
            # a member watching a 40MB upload finish and then fail has been
            # told the rule at the worst possible moment.
            "attachment_extensions": attachment_extensions_list(self.attachment_extensions),
            "attachment_max_mb": self.attachment_max_mb,
            # Clients hide the star button, the 🌟 chip and the star tracks
            # when this is off; the allowance size lets the button say "3 a
            # week" before anyone has spent one.
            "gold_stars_enabled": self.gold_stars_enabled,
            "gold_stars_per_week": self.gold_stars_per_week,
        }

    def to_admin_dict(self) -> dict:
        # Admin Settings view. Secrets are never returned — only whether they're
        # set — so they can't leak; PATCH leaves them unchanged unless re-entered.
        return {
            "registration_mode": self.registration_mode,
            "members_can_invite": self.members_can_invite,
            "group_creation": self.group_creation,
            "group_max_channels": self.group_max_channels,
            "notification_retention_days": self.notification_retention_days,
            "attachment_extensions": self.attachment_extensions,
            "attachment_max_mb": self.attachment_max_mb,
            "trusted_proxy_hops": self.trusted_proxy_hops,
            "media_orphan_days": self.media_orphan_days,
            "storage_warn_percent": self.storage_warn_percent,
            "animated_max_width": self.animated_max_width,
            "animated_budget_mp": self.animated_budget_mp,
            "animated_timeout_seconds": self.animated_timeout_seconds,
            "welcome_intro": self.welcome_intro,
            "log_retention_days": self.log_retention_days,
            "log_max_rows": self.log_max_rows,
            "log_capture_all_requests": self.log_capture_all_requests,
            "csp_enforce": self.csp_enforce,
            "hsts_enabled": self.hsts_enabled,
            "gold_stars_enabled": self.gold_stars_enabled,
            "gold_stars_per_week": self.gold_stars_per_week,
            "voice_enabled": self.voice_enabled,
            # Admin reads the RAW toggles, not the voice-gated ones: an operator
            # setting up video before enabling voice must see what they set.
            "video_enabled": self.video_enabled,
            "screenshare_enabled": self.screenshare_enabled,
            "video_max_participants": self.video_max_participants,
            "screenshare_max_viewers": self.screenshare_max_viewers,
            "voice_stun_urls": self.voice_stun_urls or "",
            "voice_turn_url": self.voice_turn_url or "",
            "voice_turn_realm": self.voice_turn_realm or "",
            "voice_turn_secret_set": bool(self.voice_turn_secret),
            "smtp_host": self.smtp_host or "",
            "smtp_port": self.smtp_port,
            "smtp_username": self.smtp_username or "",
            "smtp_from": self.smtp_from or "",
            "smtp_use_tls": self.smtp_use_tls,
            "smtp_password_set": bool(self.smtp_password),
            "site_name": self.site_name,
            "brand_accent": self.brand_accent or "",
            "brand_secondary": self.brand_secondary or "",
        }
