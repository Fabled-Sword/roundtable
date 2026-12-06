import os
from dataclasses import dataclass


@dataclass
class Config:
    """Bootstrap-only configuration (env). Everything an operator tunes at runtime
    — SMTP, SSO, registration — lives in the DB (site_settings) and is edited in
    the admin UI, not here. The app secret is auto-generated into DATA_DIR on
    first boot (see secret_key.load_or_create_secret_key); SECRET_KEY below is
    populated from that file at startup, never from the environment."""

    SECRET_KEY: str = ""  # set at boot from DATA_DIR/secret_key
    DATABASE_URL: str = os.environ.get("ROUNDTABLE_DATABASE_URL", "postgresql+asyncpg://roundtable:roundtable@localhost:5432/roundtable")
    # Defaults ON, and the default is the point: an operator who never sets this
    # is running over TLS in front of a reverse proxy, and the failure mode of
    # getting it wrong should be visible. Defaulted off, a hand-rolled deployment
    # that missed the variable served session cookies without Secure over https
    # and nothing said so. Defaulted on, the same mistake breaks sign-in over
    # plain http, loudly, on the first try. Local development sets it to false
    # explicitly (.env.example) because that is a deliberate act.
    SECURE_COOKIES: bool = os.environ.get("ROUNDTABLE_SECURE_COOKIES", "true").lower() == "true"
    LOG_LEVEL: str = os.environ.get("ROUNDTABLE_LOG_LEVEL", "INFO")

    # Which build this is, and which lane published it. Baked in by the image
    # build (Dockerfile ARG -> ENV), not set by an operator — the two names have
    # no ROUNDTABLE_ prefix because they describe the ARTIFACT rather than this
    # instance's configuration of it.
    #
    # Blank is a real answer and means "this build cannot say": a hand-run
    # `docker build`, or anything predating the derivation. /api/config omits
    # the field entirely rather than publishing a blank, so a reader never has
    # to tell "unknown" apart from "known to be empty".
    #
    # There is deliberately no ordering key here. Nothing ever compares two
    # server versions — no updater, no install gate — so a second value would be
    # a number with no question to answer.
    APP_VERSION: str = os.environ.get("APP_VERSION", "").strip()
    APP_CHANNEL: str = os.environ.get("APP_CHANNEL", "").strip()
    PUBLIC_BASE_URL: str = os.environ.get("ROUNDTABLE_PUBLIC_BASE_URL", "http://localhost:5000")

    # Persistent data volume: holds the generated secret key, uploaded media, and
    # future per-instance state. One bootstrap path, not tunable config.
    DATA_DIR: str = os.environ.get("ROUNDTABLE_DATA_DIR", "/var/roundtable/data")
    # Media lives under the data dir so a single volume carries everything.
    MEDIA_ROOT: str = os.path.join(DATA_DIR, "media")
    # Where an animated upload's ORIGINAL bytes wait for the transcode worker.
    #
    # Deliberately NOT under MEDIA_ROOT: `/media/<path>` serves anything below
    # that directory, and these are the one thing in the system that has not
    # been decoded and re-encoded yet. Putting them there would hand out
    # un-sanitised member uploads verbatim — precisely the property the image
    # pipeline exists to guarantee. Nothing serves out of DATA_DIR itself.
    TRANSCODE_ROOT: str = os.path.join(DATA_DIR, "transcode")
    MAX_UPLOAD_BYTES: int = int(os.environ.get("ROUNDTABLE_MAX_UPLOAD_BYTES", str(25 * 1024 * 1024)))

    # Hour (server-local, 0-23) the daily email digest sends.
    DIGEST_HOUR: int = int(os.environ.get("ROUNDTABLE_DIGEST_HOUR", "8"))

    # Voice (optional, default-off — toggled in site_settings) is a browser-to-
    # browser WebRTC mesh: media never touches the server, signaling rides the
    # existing realtime WebSocket, and STUN/TURN are admin-configured at runtime
    # (site_settings), not here. No bootstrap voice knobs.
