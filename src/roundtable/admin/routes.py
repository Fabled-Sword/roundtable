"""Admin / moderation surface.

Capability set (intentionally minimal — a full report/escalation/audit queue is
deferred): manage users (suspend, promote), hard-delete posts/messages,
and manage standing chat rooms. Every route is gated by is_admin via
``_require_admin``. Hard-deletes physically remove rows AND clean up the
polymorphic side-tables (reactions/mentions/notifications) that carry no FK to
the subject and so would otherwise be orphaned.
"""
import asyncio
import re
import shutil
import uuid
from datetime import datetime, timedelta, timezone

from quart import Blueprint, jsonify, request
from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError

from roundtable.auth import suspension
from roundtable.auth.capabilities import require_capability
from roundtable.auth.handles import is_handle_taken, normalize_handle
from roundtable.auth.oauth2 import ADAPTERS as OAUTH2_ADAPTERS, KINDS as OAUTH2_KINDS
from roundtable.auth.sessions import current_user_id
from roundtable.chat.audience import audience_role_ids, reconcile_room, set_audience
from roundtable.chat.membership import add_listed_members
from roundtable.chat.ordering import apply_room_order, next_position, parse_room_ids
from roundtable.config import Config
from roundtable.engagement.config import (
    INT_KEYS as ENG_INT_KEYS,
    EngagementConfig,
    load_engagement_config,
)
from roundtable.chat.realtime import publish_room
from roundtable.invites.service import get_settings
from roundtable.media.transcode import ANIMATED_TIMEOUT_MAX
from roundtable.media.usage import attribute, media_claims, scan
from roundtable.models import async_session
from roundtable.models.auth_provider import DEFAULT_OIDC_SCOPES, AuthProvider
from roundtable.models.announcement import IMPORTANCE, Announcement, AnnouncementDismissal
from roundtable.models.badge import Badge
from roundtable.models.chat import Message, Room, RoomMember
from roundtable.models.chat_burst import ChatBurst
from roundtable.models.member_stats import MemberStats
from roundtable.models.post_promotion import PostPromotion
from roundtable.models.community_rule import CommunityRule
from roundtable.models.handle_change_request import HandleChangeRequest
from roundtable.jobs.sweeps import all_runs, is_overdue
from roundtable.models.job import DEAD, Job
from roundtable.models.scheduled_run import LABELS as SWEEP_LABELS
from roundtable.models.scheduled_run import SWEEPS
from roundtable.models.mention import Mention
from roundtable.models.notification import Notification
from roundtable.notifications.emit import notify
from roundtable.models.post import Post
from roundtable.models.appeal import Appeal
from roundtable.models.reaction import Reaction
from roundtable.posts.gold_stars import PER_WEEK_MAX as GOLD_STARS_PER_WEEK_MAX
from roundtable.posts.gold_stars import PER_WEEK_MIN as GOLD_STARS_PER_WEEK_MIN
from roundtable.content.citation import suspension_citation
from roundtable.models.report import REPORT_STATUSES, Report
from roundtable.models.role import Role
from roundtable.models.site_settings import GROUP_CREATION_MODES, REGISTRATION_MODES
from roundtable.models.user import User
from roundtable.users.loaders import load_users_by_ids
from roundtable.models.user_badge import UserBadge
from roundtable.notifications.push import schedule_push
from roundtable.conversations.service import announce_promotion

# The most an operator can set the per-file cap to. Above the process's own
# body limit the setting would be a promise the request layer refuses to keep —
# the upload would die before any of this code ran, with a 413 nobody can act
# on. Raising it past this means raising ROUNDTABLE_MAX_UPLOAD_BYTES first.
ATTACHMENT_MAX_MB_CEILING = Config.MAX_UPLOAD_BYTES // (1024 * 1024)

# Ceilings on the call caps. Not arbitrary — past these the mesh stops being a
# viable topology on a domestic connection, and an operator who wants more is
# actually asking for a relay (an SFU makes a sender's cost constant), which is
# a different thing to build rather than a bigger number to type.
VIDEO_PARTICIPANT_CEILING = 12
SCREENSHARE_VIEWER_CEILING = 8

admin_bp = Blueprint("admin", __name__, url_prefix="/api/admin")

USER_LIST_CAP = 500

# Brand color = a 6-digit hex; empty clears it (reset to the theme default).
_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

# The community's name has to fit the rail's heading, which sizes itself to the
# column (useFitText) and will happily shrink a paragraph to 12px rather than
# refuse it. The cap is where a NAME stops and a slogan starts.
SITE_NAME_MAX = 60


async def _require_admin(db):
    """Return (user, None) for an admin caller, or (None, (response, status))."""
    uid = current_user_id()
    if uid is None:
        return None, (jsonify({"error": "not_authenticated"}), 401)
    user = await db.get(User, uid)
    if user is None or not user.is_admin:
        return None, (jsonify({"error": "forbidden"}), 403)
    return user, None


# ---------------------------------------------------------------- site settings

@admin_bp.route("/settings", methods=["GET"])
async def get_site_settings():
    async with async_session() as db:
        admin, err = await _require_admin(db)
        if err:
            return err
        settings = await get_settings(db)
        return jsonify(settings.to_admin_dict()), 200


def _text_or_none(payload: dict, key: str):
    return ((payload.get(key) or "").strip()) or None


@admin_bp.route("/settings", methods=["PATCH"])
async def update_site_settings():
    async with async_session() as db:
        admin, err = await _require_admin(db)
        if err:
            return err
        payload = await request.get_json(silent=True) or {}
        settings = await get_settings(db)

        if "registration_mode" in payload:
            mode = payload.get("registration_mode")
            if mode not in REGISTRATION_MODES:
                return jsonify({"error": "invalid_mode"}), 400
            settings.registration_mode = mode
        if "members_can_invite" in payload:
            settings.members_can_invite = bool(payload["members_can_invite"])
        if "group_creation" in payload:
            if payload["group_creation"] not in GROUP_CREATION_MODES:
                return jsonify({"error": "invalid_group_creation"}), 400
            settings.group_creation = payload["group_creation"]
        if "group_max_channels" in payload:
            try:
                # Floor of 1: a space needs somewhere to talk. Ceiling keeps one
                # space from swamping a shared sidebar.
                settings.group_max_channels = max(1, min(50, int(payload["group_max_channels"])))
            except (ValueError, TypeError):
                return jsonify({"error": "invalid_group_max_channels"}), 400
        if "notification_retention_days" in payload:
            try:
                # 0 = keep forever; otherwise clamp to a sane year-scale range.
                days = int(payload["notification_retention_days"])
                settings.notification_retention_days = 0 if days <= 0 else min(3650, days)
            except (ValueError, TypeError):
                return jsonify({"error": "invalid_notification_retention_days"}), 400
        if "trusted_proxy_hops" in payload:
            try:
                # 0 = the app port is hit directly (dev); ceiling of 5 — nobody
                # runs more proxies than that in front of a self-hosted box, and
                # an accidental big number would read deep into the spoofable
                # part of X-Forwarded-For.
                settings.trusted_proxy_hops = max(0, min(5, int(payload["trusted_proxy_hops"])))
            except (ValueError, TypeError):
                return jsonify({"error": "invalid_trusted_proxy_hops"}), 400
        if "storage_warn_percent" in payload:
            try:
                # 0 = never warn, the page's established "off". Otherwise floored
                # at 50: a threshold below half is not a warning, it is a colour
                # the card wears permanently, and an alert that is always on is
                # one nobody reads. Ceiling 99, because 100 would only ever fire
                # on a disk that has already stopped accepting writes.
                pct = int(payload["storage_warn_percent"])
                settings.storage_warn_percent = 0 if pct <= 0 else min(99, max(50, pct))
            except (ValueError, TypeError):
                return jsonify({"error": "invalid_storage_warn_percent"}), 400
        if "media_orphan_days" in payload:
            try:
                # 0 = never delete, the same "off" this page already means by 0
                # on read-notification retention. Unlike the animation ceilings
                # below, zero is a legitimate answer here: it turns a delete OFF
                # rather than turning a feature off, and an operator who does not
                # trust a reaper should be able to say so without editing code.
                #
                # Floor of 1 for anything positive: a same-day sweep would race
                # the write-then-commit window the grace exists to cover.
                days = int(payload["media_orphan_days"])
                settings.media_orphan_days = 0 if days <= 0 else min(365, max(1, days))
            except (ValueError, TypeError):
                return jsonify({"error": "invalid_media_orphan_days"}), 400
        if "animated_max_width" in payload:
            try:
                # Floor of 64 rather than a 400 on zero: the failure this guards
                # is an operator typing 0 and silently turning animation off for
                # the whole instance, and a floor cannot be got round the way a
                # rejected value can be retried with 1. Ceiling of 1920 because
                # the pipeline never upscales, so anything above a source's own
                # width is the source's width — a bigger number here just stops
                # meaning anything.
                settings.animated_max_width = max(64, min(1920, int(payload["animated_max_width"])))
            except (ValueError, TypeError):
                return jsonify({"error": "invalid_animated_max_width"}), 400
        if "animated_budget_mp" in payload:
            try:
                # Same floor reasoning. 1 MP is about two seconds of postage
                # stamp — useless but not OFF, which is the distinction that
                # matters. 2000 is far past any sane phone and exists only so a
                # fat-fingered extra digit cannot ask the server to decode a
                # gigapixel.
                settings.animated_budget_mp = max(1, min(2000, int(payload["animated_budget_mp"])))
            except (ValueError, TypeError):
                return jsonify({"error": "invalid_animated_budget_mp"}), 400
        if "animated_timeout_seconds" in payload:
            try:
                # Floor of 5 for the same reason as the two above: 0 would kill
                # every transcode instantly, which looks like the feature being
                # broken rather than a setting being wrong.
                settings.animated_timeout_seconds = max(
                    5, min(ANIMATED_TIMEOUT_MAX, int(payload["animated_timeout_seconds"]))
                )
            except (ValueError, TypeError):
                return jsonify({"error": "invalid_animated_timeout_seconds"}), 400
        if "log_retention_days" in payload:
            try:
                # 0 is a real answer here, unlike the animated ceilings: it
                # means "keep nothing on a schedule", and an operator who wants
                # that should be able to say it. The 365 ceiling is not about
                # disk — the row cap handles disk — it is that a log holding
                # addresses for more than a year has stopped being a
                # troubleshooting tool and become a record of who connected.
                days = int(payload["log_retention_days"])
                settings.log_retention_days = 0 if days <= 0 else min(365, days)
            except (ValueError, TypeError):
                return jsonify({"error": "invalid_log_retention_days"}), 400
        if "log_max_rows" in payload:
            try:
                # Floored rather than allowed to reach zero: a cap of 0 would
                # empty the table on the next sweep, which reads as the feature
                # being broken rather than as a setting doing what it says.
                rows = int(payload["log_max_rows"])
                settings.log_max_rows = max(1000, min(5_000_000, rows))
            except (ValueError, TypeError):
                return jsonify({"error": "invalid_log_max_rows"}), 400
        if "log_capture_all_requests" in payload:
            settings.log_capture_all_requests = bool(payload["log_capture_all_requests"])
        if "csp_enforce" in payload:
            settings.csp_enforce = bool(payload["csp_enforce"])
        if "hsts_enabled" in payload:
            settings.hsts_enabled = bool(payload["hsts_enabled"])
        if "welcome_intro" in payload:
            # Free text, and the ONLY part of the welcome page an operator
            # writes. Everything below it on that page describes what the code
            # does, so it is not editable from here — a settings row holding a
            # privacy claim is a claim that can drift away from the code that
            # was supposed to be making it true.
            settings.welcome_intro = _text_or_none(payload, "welcome_intro")
        if "attachment_extensions" in payload:
            settings.attachment_extensions = _text_or_none(payload, "attachment_extensions")
        if "attachment_max_mb" in payload:
            try:
                mb = int(payload["attachment_max_mb"])
            except (ValueError, TypeError):
                return jsonify({"error": "invalid_attachment_max_mb"}), 400
            # A cap of zero would disable attachments by accident rather than by
            # decision; an operator who wants that empties the extension list.
            if not 1 <= mb <= ATTACHMENT_MAX_MB_CEILING:
                return jsonify({"error": "invalid_attachment_max_mb"}), 400
            settings.attachment_max_mb = mb
        if "gold_stars_enabled" in payload:
            settings.gold_stars_enabled = bool(payload["gold_stars_enabled"])
        if "gold_stars_per_week" in payload:
            # Clamped like the call caps: an operator who types 100 wants
            # "plenty", and the useful answer is the most a star can be
            # before it stops being scarce.
            try:
                settings.gold_stars_per_week = max(
                    GOLD_STARS_PER_WEEK_MIN, min(GOLD_STARS_PER_WEEK_MAX, int(payload["gold_stars_per_week"]))
                )
            except (TypeError, ValueError):
                return jsonify({"error": "invalid_gold_stars_per_week"}), 400
        if "voice_enabled" in payload:
            settings.voice_enabled = bool(payload["voice_enabled"])
        if "video_enabled" in payload:
            settings.video_enabled = bool(payload["video_enabled"])
        if "screenshare_enabled" in payload:
            settings.screenshare_enabled = bool(payload["screenshare_enabled"])
        # Both caps are clamped rather than validated-and-refused. They exist to
        # keep a presenter's uplink survivable, and an operator who types 200 has
        # misunderstood what the number does — the useful response is the highest
        # value the arithmetic supports, not an error.
        if "video_max_participants" in payload:
            try:
                settings.video_max_participants = max(
                    2, min(VIDEO_PARTICIPANT_CEILING, int(payload["video_max_participants"]))
                )
            except (TypeError, ValueError):
                return jsonify({"error": "invalid_video_max_participants"}), 400
        if "screenshare_max_viewers" in payload:
            try:
                settings.screenshare_max_viewers = max(
                    1, min(SCREENSHARE_VIEWER_CEILING, int(payload["screenshare_max_viewers"]))
                )
            except (TypeError, ValueError):
                return jsonify({"error": "invalid_screenshare_max_viewers"}), 400
        if "voice_stun_urls" in payload:
            settings.voice_stun_urls = _text_or_none(payload, "voice_stun_urls")
        if "voice_turn_url" in payload:
            settings.voice_turn_url = _text_or_none(payload, "voice_turn_url")
        if "voice_turn_realm" in payload:
            settings.voice_turn_realm = _text_or_none(payload, "voice_turn_realm")
        # Secret follows the SMTP-password rule: only overwritten when a non-empty
        # value is sent, so the masked UI needn't re-enter it to change a sibling
        # field. An empty TURN url disables the relay regardless.
        if payload.get("voice_turn_secret"):
            settings.voice_turn_secret = payload["voice_turn_secret"]

        # Email / SMTP. Text fields may be cleared (empty → disable); the password
        # is only updated when a non-empty value is sent, so the masked UI never
        # has to re-enter it just to change another field.
        if "smtp_host" in payload:
            settings.smtp_host = _text_or_none(payload, "smtp_host")
        if "smtp_port" in payload:
            try:
                settings.smtp_port = int(payload["smtp_port"])
            except (ValueError, TypeError):
                return jsonify({"error": "invalid_smtp_port"}), 400
        if "smtp_username" in payload:
            settings.smtp_username = _text_or_none(payload, "smtp_username")
        if "smtp_from" in payload:
            settings.smtp_from = _text_or_none(payload, "smtp_from")
        if "smtp_use_tls" in payload:
            settings.smtp_use_tls = bool(payload["smtp_use_tls"])
        if payload.get("smtp_password"):
            settings.smtp_password = payload["smtp_password"]

        # The community's name. Unlike the colours below, blank is not "reset to
        # default" — it is a community with no name, which no surface can render.
        # An operator who clears the field is told, rather than silently handed
        # back the shipped name as though they had typed it.
        if "site_name" in payload:
            name = (payload.get("site_name") or "").strip()
            if not name:
                return jsonify({"error": "site_name_required"}), 400
            if len(name) > SITE_NAME_MAX:
                return jsonify({"error": "site_name_too_long"}), 400
            settings.site_name = name

        # Brand colors: valid hex sets it, empty clears it (reset to default).
        for key in ("brand_accent", "brand_secondary"):
            if key in payload:
                raw = (payload.get(key) or "").strip()
                if raw == "":
                    setattr(settings, key, None)
                elif _HEX_COLOR_RE.match(raw):
                    setattr(settings, key, raw.lower())
                else:
                    return jsonify({"error": f"invalid_{key}"}), 400

        await db.commit()
        await db.refresh(settings)
        # The header switches and the log settings are read from a per-worker
        # cache on every response; reload it here so the admin who just flipped
        # one sees it on their next request rather than up to 30s later.
        from roundtable.logs import settings_cache

        await settings_cache.refresh(force=True)
        # Voice (P2P mesh) is purely client-side + signaling; toggling it needs
        # no server-side process to start/stop. The persisted flag gates the
        # signaling relay and the huddle UI on next read.
        return jsonify(settings.to_admin_dict()), 200


@admin_bp.route("/settings/test-email", methods=["POST"])
async def test_email():
    async with async_session() as db:
        admin, err = await _require_admin(db)
        if err:
            return err
        payload = await request.get_json(silent=True) or {}
        to = (payload.get("to") or "").strip() or admin.email
    # Uses the saved SMTP settings — save before testing. Reports the real error.
    from roundtable.email.client import SmtpNotConfigured, send_test_email
    try:
        await send_test_email(to)
    except SmtpNotConfigured as exc:
        return jsonify({"error": "smtp_not_configured", "detail": str(exc)}), 400
    except Exception as exc:
        return jsonify({"error": "send_failed", "detail": str(exc)}), 400
    return jsonify({"status": "sent", "to": to}), 200


# ------------------------------------------------------- auth providers (OIDC SSO)
# Multi-provider social/SSO login registry (configured in the admin UI, not the environment). Each row is one
# OIDC provider an admin wires up; enabled rows surface as login buttons via
# /api/config. Replaces the single hardcoded Authentik config.

# slug is URL-safe (goes in the callback path) and stable (written as the
# external-identity provider value) — lowercase alnum + dashes, not editable later.
_PROVIDER_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,30}$")


def _clear_discovery_cache() -> None:
    # A changed issuer/secret must not keep serving the stale cached discovery doc.
    from roundtable.auth.oidc import DISCOVERY_CACHE
    DISCOVERY_CACHE.clear()


@admin_bp.route("/auth-providers", methods=["GET"])
async def list_auth_providers():
    async with async_session() as db:
        admin, err = await _require_admin(db)
        if err:
            return err
        rows = (
            await db.execute(
                select(AuthProvider).order_by(AuthProvider.sort_index, AuthProvider.display_name)
            )
        ).scalars().all()
        return jsonify({"items": [p.to_admin_dict() for p in rows]}), 200


@admin_bp.route("/auth-providers", methods=["POST"])
async def create_auth_provider():
    async with async_session() as db:
        admin, err = await _require_admin(db)
        if err:
            return err
        payload = await request.get_json(silent=True) or {}
        slug = (payload.get("slug") or "").strip().lower()
        if not _PROVIDER_SLUG_RE.match(slug):
            return jsonify({"error": "invalid_slug"}), 400
        display_name = (payload.get("display_name") or "").strip()
        kind = (payload.get("kind") or "oidc").strip().lower()
        if kind not in OAUTH2_KINDS:
            return jsonify({"error": "invalid_kind"}), 400
        adapter = OAUTH2_ADAPTERS.get(kind)
        # An adapter's endpoints are fixed in code (auth/oauth2.py); only an
        # OIDC provider needs an issuer to discover them from.
        issuer = adapter.issuer if adapter else (payload.get("issuer") or "").strip().rstrip("/")
        client_id = (payload.get("client_id") or "").strip()
        if not display_name or not issuer or not client_id:
            return jsonify({"error": "missing_fields"}), 400
        try:
            sort_index = int(payload.get("sort_index") or 0)
        except (ValueError, TypeError):
            return jsonify({"error": "invalid_sort_index"}), 400
        provider = AuthProvider(
            slug=slug,
            kind=kind,
            display_name=display_name,
            issuer=issuer,
            client_id=client_id,
            client_secret=(payload.get("client_secret") or "").strip() or None,
            scopes=(payload.get("scopes") or "").strip() or (adapter.scopes if adapter else DEFAULT_OIDC_SCOPES),
            enabled=bool(payload.get("enabled", True)),
            sort_index=sort_index,
        )
        db.add(provider)
        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
            return jsonify({"error": "slug_taken"}), 409
        await db.refresh(provider)
        _clear_discovery_cache()
        return jsonify(provider.to_admin_dict()), 201


@admin_bp.route("/auth-providers/<uuid:pid>", methods=["PATCH"])
async def update_auth_provider(pid):
    async with async_session() as db:
        admin, err = await _require_admin(db)
        if err:
            return err
        provider = await db.get(AuthProvider, pid)
        if provider is None:
            return jsonify({"error": "not_found"}), 404
        payload = await request.get_json(silent=True) or {}
        # slug is intentionally immutable (identity key for linked accounts).
        if "display_name" in payload:
            dn = (payload.get("display_name") or "").strip()
            if not dn:
                return jsonify({"error": "missing_fields"}), 400
            provider.display_name = dn
        # An adapter's issuer is fixed in code, so it is not editable.
        if "issuer" in payload and provider.kind == "oidc":
            iss = (payload.get("issuer") or "").strip().rstrip("/")
            if not iss:
                return jsonify({"error": "missing_fields"}), 400
            provider.issuer = iss
        if "client_id" in payload:
            cid = (payload.get("client_id") or "").strip()
            if not cid:
                return jsonify({"error": "missing_fields"}), 400
            provider.client_id = cid
        # Secret follows the SMTP-password rule: only overwritten when a non-empty
        # value is sent, so the masked UI needn't re-enter it to change a sibling field.
        if payload.get("client_secret"):
            provider.client_secret = payload["client_secret"].strip()
        if "scopes" in payload:
            adapter = OAUTH2_ADAPTERS.get(provider.kind)
            default = adapter.scopes if adapter else DEFAULT_OIDC_SCOPES
            provider.scopes = (payload.get("scopes") or "").strip() or default
        if "enabled" in payload:
            provider.enabled = bool(payload["enabled"])
        if "sort_index" in payload:
            try:
                provider.sort_index = int(payload["sort_index"])
            except (ValueError, TypeError):
                return jsonify({"error": "invalid_sort_index"}), 400
        await db.commit()
        await db.refresh(provider)
        _clear_discovery_cache()
        return jsonify(provider.to_admin_dict()), 200


@admin_bp.route("/auth-providers/<uuid:pid>", methods=["DELETE"])
async def delete_auth_provider(pid):
    async with async_session() as db:
        admin, err = await _require_admin(db)
        if err:
            return err
        provider = await db.get(AuthProvider, pid)
        if provider is None:
            return jsonify({"error": "not_found"}), 404
        # Existing linked identities (user_external_identities rows with this slug)
        # are left intact but dead — those members fall back to password login.
        await db.delete(provider)
        await db.commit()
        _clear_discovery_cache()
        return jsonify({"status": "deleted"}), 200


# ---------------------------------------------------------------- users

@admin_bp.route("/users", methods=["GET"])
async def list_users():
    async with async_session() as db:
        admin, err = await _require_admin(db)
        if err:
            return err
        q = (request.args.get("q") or "").strip()
        stmt = select(User)
        if q:
            safe = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            pattern = f"%{safe}%"
            stmt = stmt.where(
                or_(
                    User.display_name.ilike(pattern, escape="\\"),
                    User.email.ilike(pattern, escape="\\"),
                    User.handle.ilike(pattern, escape="\\"),
                )
            )
        stmt = stmt.order_by(User.created_at.desc()).limit(USER_LIST_CAP)
        rows = (await db.execute(stmt)).scalars().all()
        return jsonify({"items": [u.to_admin_dict() for u in rows]}), 200


@admin_bp.route("/users/<uuid:uid>/moderation", methods=["GET"])
async def user_moderation_state(uid):
    """Whether this member is suspended, for somebody who may act on it.

    Narrow on purpose. Suspending and unsuspending are gated on the
    `moderate_users` CAPABILITY, but the only other route that reveals
    suspension state — `GET /api/admin/users` — is admin-only and answers with
    `to_admin_dict`, which carries every member's EMAIL. So a delegated
    moderator could suspend somebody and then had no way to see they already
    had, or to find them again to lift it.

    Widening the list route would have handed delegated moderators the whole
    directory's email addresses to fix a suspension button, and privacy is the
    default here. This returns the three
    fields the decision actually needs and nothing else.
    """
    async with async_session() as db:
        admin, err = await require_capability(db, "moderate_users")
        if err:
            return err
        target = await db.get(User, uid)
        if target is None:
            return jsonify({"error": "not_found"}), 404
        return jsonify({
            "suspended_at": target.suspended_at.isoformat() if target.suspended_at else None,
            "suspended_until": (
                target.suspended_until.isoformat() if target.suspended_until else None
            ),
            "suspension_reason": target.suspension_reason,
            # What the suspension answers, or null when it answers nothing. The
            # null is the point: a moderator reviewing another moderator's work
            # is exactly who needs to see that no report was cited.
            "cited": await suspension_citation(db, target),
        }), 200


async def _cited_report(db, report_id, target):
    """Resolve the report a suspension says it answers.

    Returns (report | None, error_response | None). No report id is a valid
    answer — see the column comment on `User.suspension_report_id`: an uncited
    suspension is allowed and made visible rather than refused.

    What is NOT allowed is citing a report about somebody else. A citation that
    does not point at this member's own words would make the whole record worse
    than no citation, because it would read as an explanation while explaining
    nothing.
    """
    if not report_id:
        return None, None
    try:
        rid = uuid.UUID(str(report_id))
    except (ValueError, TypeError):
        return None, (jsonify({"error": "invalid_report_id"}), 400)
    report = await db.get(Report, rid)
    if report is None:
        return None, (jsonify({"error": "report_not_found"}), 404)
    if not await _report_is_about(db, report, target):
        return None, (jsonify({"error": "report_not_about_user"}), 400)
    return report, None


async def _report_is_about(db, report, target) -> bool:
    """Whether [report] points at something [target] wrote.

    A hard-deleted target is trusted rather than rejected: a moderator may well
    remove the offending message before suspending its author, and refusing the
    citation then would punish exactly the order of operations we want.
    """
    model = _REPORT_TARGET_MODELS.get(report.target_type)
    obj = await db.get(model, report.target_id) if model else None
    return obj is None or str(obj.author_id) == str(target.id)


@admin_bp.route("/users/<uuid:uid>/suspend", methods=["POST"])
async def suspend_user(uid):
    async with async_session() as db:
        admin, err = await require_capability(db, "moderate_users")
        if err:
            return err
        if str(uid) == str(admin.id):
            return jsonify({"error": "cannot_suspend_self"}), 400
        target = await db.get(User, uid)
        if target is None:
            return jsonify({"error": "not_found"}), 404
        if target.is_admin:
            # Guard against suspending an admin into a lockout; demote first.
            return jsonify({"error": "cannot_suspend_admin"}), 400
        payload = await request.get_json(silent=True) or {}
        reason = (payload.get("reason") or "").strip()
        if not reason:
            return jsonify({"error": "reason_required"}), 400
        cited, cite_err = await _cited_report(db, payload.get("report_id"), target)
        if cite_err:
            return cite_err
        days = payload.get("days")
        until = None
        if days is not None:
            try:
                n = int(days)
            except (ValueError, TypeError):
                return jsonify({"error": "invalid_days"}), 400
            if n > 0:
                until = datetime.now(timezone.utc) + timedelta(days=n)
        target.suspended_at = datetime.now(timezone.utc)
        target.suspended_until = until
        target.suspension_reason = reason
        target.suspended_by_id = admin.id
        target.suspension_report_id = cited.id if cited else None
        if cited is not None:
            # A report that has been acted on should not sit in the open queue
            # waiting for somebody to notice it was already answered — the same
            # instinct as unsuspend_user closing this member's open appeals.
            cited.status = "resolved"
            cited.resolved_by_id = admin.id
            cited.resolved_at = datetime.now(timezone.utc)
        await db.commit()
        # This worker's write gate enforces immediately; others pick it up
        # within the cache TTL (see auth.suspension).
        suspension.mark_suspended(target.id, target.suspended_at, target.suspended_until)
        await db.refresh(target)
        return jsonify(target.to_admin_dict()), 200


@admin_bp.route("/users/<uuid:uid>/unsuspend", methods=["POST"])
async def unsuspend_user(uid):
    async with async_session() as db:
        admin, err = await require_capability(db, "moderate_users")
        if err:
            return err
        target = await db.get(User, uid)
        if target is None:
            return jsonify({"error": "not_found"}), 404
        target.suspended_at = None
        target.suspended_until = None
        target.suspension_reason = None
        target.suspended_by_id = None
        target.suspension_report_id = None
        # Reinstating closes any open appeals from this user.
        await db.execute(
            update(Appeal)
            .where(Appeal.user_id == uid, Appeal.status == "open")
            .values(status="resolved", resolved_by_id=admin.id, resolved_at=datetime.now(timezone.utc))
        )
        await db.commit()
        suspension.mark_lifted(target.id)
        await db.refresh(target)
        return jsonify(target.to_admin_dict()), 200


@admin_bp.route("/users/<uuid:uid>/promote", methods=["POST"])
async def promote_user(uid):
    async with async_session() as db:
        admin, err = await _require_admin(db)
        if err:
            return err
        target = await db.get(User, uid)
        if target is None:
            return jsonify({"error": "not_found"}), 404
        target.is_admin = True
        await db.commit()
        await db.refresh(target)
        return jsonify(target.to_admin_dict()), 200


@admin_bp.route("/users/<uuid:uid>/demote", methods=["POST"])
async def demote_user(uid):
    async with async_session() as db:
        admin, err = await _require_admin(db)
        if err:
            return err
        if str(uid) == str(admin.id):
            # Refuse to drop your own admin — avoids accidentally locking the last
            # moderator out of the console.
            return jsonify({"error": "cannot_demote_self"}), 400
        target = await db.get(User, uid)
        if target is None:
            return jsonify({"error": "not_found"}), 404
        target.is_admin = False
        await db.commit()
        await db.refresh(target)
        return jsonify(target.to_admin_dict()), 200


# ---------------------------------------------------------------- handle requests
# Members file handle-change requests (users/routes.py); an admin approves
# (applies the new handle) or rejects. The handle is a unique public ID, so this
# approval is the abuse gate — there is no self-service rename.


@admin_bp.route("/handle-requests", methods=["GET"])
async def list_handle_requests():
    status = request.args.get("status", "pending")
    async with async_session() as db:
        admin, err = await _require_admin(db)
        if err:
            return err
        rows = (
            await db.execute(
                select(HandleChangeRequest)
                .where(HandleChangeRequest.status == status)
                .order_by(HandleChangeRequest.created_at.desc())
            )
        ).scalars().all()
        users = await load_users_by_ids(db, [r.user_id for r in rows])
        items = [
            r.to_dict(requester=users[r.user_id].to_public_dict() if r.user_id in users else None)
            for r in rows
        ]
    return jsonify({"items": items}), 200


@admin_bp.route("/handle-requests/<uuid:rid>/approve", methods=["POST"])
async def approve_handle_request(rid):
    async with async_session() as db:
        admin, err = await _require_admin(db)
        if err:
            return err
        req = await db.get(HandleChangeRequest, rid)
        if req is None:
            return jsonify({"error": "not_found"}), 404
        if req.status != "pending":
            return jsonify({"error": "not_pending"}), 409

        handle = normalize_handle(req.requested_handle)
        if handle is None:
            # Shouldn't happen (validated at request time), but guard the apply.
            return jsonify({"error": "invalid_handle"}), 400
        target = await db.get(User, req.user_id)
        if target is None:
            return jsonify({"error": "not_found"}), 404
        # Re-check availability — another member may have taken it since the request.
        if handle != target.handle and await is_handle_taken(db, handle):
            return jsonify({"error": "handle_taken", "handle": handle}), 409

        target.handle = handle
        req.status = "approved"
        req.decided_by_id = admin.id
        req.decided_at = datetime.now(timezone.utc)
        await notify(db, target.id, kind="handle_approved",
                     source_type="handle_request", source_id=req.id, actor_id=admin.id)
        try:
            await db.commit()
        except IntegrityError:
            # Lost the race on the unique handle constraint.
            await db.rollback()
            return jsonify({"error": "handle_taken", "handle": handle}), 409
        await db.refresh(req)
        out = req.to_dict(requester=target.to_public_dict())
    schedule_push([str(target.id)], "Handle approved", f"You're now @{handle}", "/settings")
    return jsonify(out), 200


@admin_bp.route("/handle-requests/<uuid:rid>/reject", methods=["POST"])
async def reject_handle_request(rid):
    payload = await request.get_json(silent=True) or {}
    note = (payload.get("note") or "").strip() or None
    async with async_session() as db:
        admin, err = await _require_admin(db)
        if err:
            return err
        req = await db.get(HandleChangeRequest, rid)
        if req is None:
            return jsonify({"error": "not_found"}), 404
        if req.status != "pending":
            return jsonify({"error": "not_pending"}), 409
        req.status = "rejected"
        req.decision_note = note
        req.decided_by_id = admin.id
        req.decided_at = datetime.now(timezone.utc)
        await notify(db, req.user_id, kind="handle_rejected",
                     source_type="handle_request", source_id=req.id, actor_id=admin.id)
        await db.commit()
        await db.refresh(req)
        out = req.to_dict()
        uid = req.user_id
    schedule_push([str(uid)], "Handle change declined", note or "Your handle request was declined.", "/settings")
    return jsonify(out), 200


# ---------------------------------------------------------------- content hard-delete

@admin_bp.route("/posts/<uuid:pid>", methods=["DELETE"])
async def delete_post(pid):
    async with async_session() as db:
        admin, err = await require_capability(db, "moderate_content")
        if err:
            return err
        post = await db.get(Post, pid)
        if post is None:
            return jsonify({"error": "not_found"}), 404
        # Reactions/mentions/notifications are polymorphic (no FK), so they need
        # cleaning for the post explicitly rather than cascading.
        await db.execute(
            delete(Reaction).where(
                (Reaction.target_type == "post") & (Reaction.target_id == pid)
            )
        )
        await db.execute(
            delete(Mention).where(
                (Mention.source_type == "post") & (Mention.source_id == pid)
            )
        )
        await db.execute(delete(Notification).where(Notification.source_id == pid))
        await announce_promotion(db, pid, live=False)
        await db.delete(post)
        await db.commit()
        return jsonify({"status": "deleted"}), 200


@admin_bp.route("/messages/<uuid:mid>", methods=["DELETE"])
async def delete_message(mid):
    async with async_session() as db:
        admin, err = await require_capability(db, "moderate_content")
        if err:
            return err
        message = await db.get(Message, mid)
        if message is None:
            return jsonify({"error": "not_found"}), 404
        room_id = message.room_id
        await db.execute(
            delete(Reaction).where(Reaction.target_type == "message", Reaction.target_id == mid)
        )
        await db.execute(
            delete(Mention).where(Mention.source_type == "message", Mention.source_id == mid)
        )
        await db.execute(delete(Notification).where(Notification.source_id == mid))
        await db.delete(message)
        await db.commit()
        # Tell live clients to drop it — same event the author-delete path emits.
        await publish_room(
            db, room_id,
            {"type": "message_deleted", "room_id": str(room_id), "message_id": str(mid)},
        )
        await db.commit()
        return jsonify({"status": "deleted"}), 200


# ---------------------------------------------------------------- standing rooms

def _uuid_set(raw) -> tuple[set, bool]:
    """A list of id strings as a set, plus whether anything in it was junk.

    Junk is reported rather than skipped: a caller sending one malformed id in a
    list of five is asking for five roles, and quietly storing four would set an
    audience nobody chose — on the one setting that decides who can read a room.
    """
    if raw is None:
        return set(), False
    if not isinstance(raw, list):
        return set(), True
    out = set()
    for item in raw:
        try:
            out.add(uuid.UUID(str(item)))
        except (ValueError, AttributeError, TypeError):
            return set(), True
    return out, False


def _community_room(room) -> bool:
    """Whether this tab is allowed to touch that room at all.

    Standing, and in the MAIN space. `group_id IS NULL` is the second half and
    the one this route spent a long time without: the list was flat, so a
    private space's `#general` sat among the community's rooms wearing the same
    row and carrying no sign of which space it came from. Renaming the wrong one
    was a slip; Delete removes every message in it. So space channels are filtered out here.

    It is also a capability question. `manage_rooms` is delegatable and
    deliberately separate from `approve_groups` — capabilities.py argues that
    approving a SPACE is a different judgment — so reaching into a private
    space's channels from a room-management screen is a reach nobody granted.

    A space's channels are managed from the space. Until [[2926]] lands that is
    a gap, and a real one.
    """
    return room is not None and room.kind == "standing" and room.group_id is None


def _derived_membership(room):
    """Refuse hand-editing an audience room's members, or None to go ahead.

    The structural end of a live, destructive bug rather than a new rule. The
    member-facing route has always refused to let somebody LEAVE an auto-join
    room (chat/routes.leave_room), but the admin route beside this one never
    refused to remove them from one — so the × next to a name on a room the UI
    calls mandatory took somebody out permanently, and nothing in the app would
    ever put them back.

    Guarding the delete would have closed that. Deriving the membership means
    there is nothing to guard: the only way in or out of an audience room is to
    qualify or stop qualifying, and both of those already recompute. Step 2925
    removes the control that calls this.
    """
    if not room.auto_join:
        return None
    return jsonify({
        "error": "derived_membership",
        "detail": "This room's members are whoever fits its audience. Change the audience instead.",
    }), 409


async def _roles_exist(db, role_ids: set) -> bool:
    found = await db.scalar(select(func.count()).select_from(Role).where(Role.id.in_(role_ids)))
    return (found or 0) == len(role_ids)


async def _serialize_room_admin(db, room) -> dict:
    members = (
        await db.execute(
            select(User)
            .join(RoomMember, RoomMember.user_id == User.id)
            .where(RoomMember.room_id == room.id)
            .order_by(User.display_name)
        )
    ).scalars().all()
    return {
        "id": str(room.id),
        "name": room.name,
        # Whether this room's membership is derived. `auto_role_ids` narrows it:
        # empty means the whole community, which is what an "everyone" room
        # already was.
        "auto_join": room.auto_join,
        "auto_role_ids": [str(r) for r in sorted(await audience_role_ids(db, room.id), key=str)],
        # Rides alongside `members` because an audience room's list is derived
        # and can be the whole community — the tab wants to say "Moderator · 6
        # members" without rendering six hundred chips to count them.
        "member_count": len(members),
        "created_at": room.created_at.isoformat(),
        # The order this tab manages — the same number every member's sidebar
        # sorts by, which is the point of managing it here.
        "position": room.position,
        "members": [u.to_public_dict() for u in members],
    }


@admin_bp.route("/rooms", methods=["GET"])
async def list_rooms():
    async with async_session() as db:
        admin, err = await require_capability(db, "manage_rooms")
        if err:
            return err
        rooms = (
            await db.execute(
                # In the order being managed, not newest-first: this list is the
                # sidebar's arrangement, and an admin dragging a row has to be
                # looking at what members see.
                #
                # Main space only — see _community_room. A space's channels used
                # to appear here indistinguishable from the community's.
                select(Room)
                .where(Room.kind == "standing", Room.group_id.is_(None))
                .order_by(Room.position, Room.created_at)
            )
        ).scalars().all()
        items = [await _serialize_room_admin(db, r) for r in rooms]
        return jsonify({"items": items}), 200


@admin_bp.route("/rooms/order", methods=["PATCH"])
async def reorder_rooms():
    """Rewrite the main space's channel order.

    Takes the whole list — see chat.ordering.apply_room_order for why an index
    per room is the wrong shape. Main-space rooms only: a space's channels are
    ordered from inside the space, and accepting one here would let this tab
    silently rearrange a private group's sidebar.
    """
    async with async_session() as db:
        admin, err = await require_capability(db, "manage_rooms")
        if err:
            return err
        room_ids, bad = parse_room_ids(await request.get_json(silent=True) or {})
        if bad:
            return jsonify({"error": bad}), 400
        # An id that is not a main-space channel is refused rather than skipped.
        # Silently dropping it would answer 200 with an order the caller did not
        # ask for, and the caller cannot tell those apart.
        known = set(
            (
                await db.execute(
                    select(Room.id).where(
                        Room.id.in_(room_ids), Room.kind == "standing", Room.group_id.is_(None)
                    )
                )
            ).scalars().all()
        )
        if len(known) != len(set(room_ids)):
            return jsonify({"error": "unknown_room"}), 404
        rooms = await apply_room_order(db, None, room_ids)
        # Serialized before the commit: `commit()` expires every loaded
        # attribute, and reading one back asynchronously outside a greenlet is
        # the MissingGreenlet the other routes here dodge with an explicit
        # refresh. The member queries below autoflush the new positions anyway.
        items = [await _serialize_room_admin(db, r) for r in rooms]
        await db.commit()
        return jsonify({"items": items}), 200


@admin_bp.route("/rooms", methods=["POST"])
async def create_room():
    async with async_session() as db:
        admin, err = await require_capability(db, "manage_rooms")
        if err:
            return err
        payload = await request.get_json(silent=True) or {}
        name = (payload.get("name") or "").strip()
        if not name:
            return jsonify({"error": "name_required"}), 400
        # Defaults to an audience room for everyone — a flip of the old unchecked
        # box. The old default made every new room hand-managed and empty, so the
        # common case (a channel for the community) took the most work and the
        # restricted case took the least. Both halves of the audience are settled
        # HERE rather than in a follow-up PATCH, and that is the load-bearing
        # part: create-then-restrict leaves a window, however short, where a room
        # meant for three people sits in everyone's rail and may already have
        # notified them.
        auto_join = bool(payload.get("auto_join", True))
        role_ids, bad = _uuid_set(payload.get("auto_role_ids"))
        if bad:
            return jsonify({"error": "invalid_role_id"}), 400
        if role_ids and not auto_join:
            # Roles on a hand-managed room would be an audience nothing applies.
            return jsonify({"error": "roles_need_audience"}), 400
        room = Room(
            kind="standing",
            name=name,
            created_by=admin.id,
            auto_join=auto_join,
            position=await next_position(db, None),
        )
        db.add(room)
        await db.flush()
        if auto_join:
            if role_ids and not await _roles_exist(db, role_ids):
                return jsonify({"error": "role_not_found"}), 404
            await set_audience(db, room.id, role_ids)
            # Derived from its first moment: the room never holds anybody the
            # audience does not name, not even the admin who made it. That reads
            # oddly for a moment — you can create a Moderator room you are not in
            # — but it is the rule, and the alternative is a membership that the
            # next reconcile would delete anyway.
            await reconcile_room(db, room)
        else:
            # Hand-managed: the creator runs it, listed members join as members.
            db.add(RoomMember(room_id=room.id, user_id=admin.id, role="admin"))
            await add_listed_members(db, room, admin.id, payload.get("member_ids") or [])
        await db.commit()
        await db.refresh(room)
        return jsonify(await _serialize_room_admin(db, room)), 201


@admin_bp.route("/rooms/<uuid:rid>", methods=["PATCH"])
async def rename_room(rid):
    async with async_session() as db:
        admin, err = await require_capability(db, "manage_rooms")
        if err:
            return err
        room = await db.get(Room, rid)
        if not _community_room(room):
            return jsonify({"error": "not_found"}), 404
        payload = await request.get_json(silent=True) or {}
        if "name" in payload:
            name = (payload.get("name") or "").strip()
            if not name:
                return jsonify({"error": "name_required"}), 400
            room.name = name
        if "auto_join" in payload:
            room.auto_join = bool(payload["auto_join"])
            if not room.auto_join:
                # Dropping to hand-managed clears the audience rather than
                # parking it. A remembered audience would come back the moment
                # somebody re-ticked the box — restoring a rule they had turned
                # off, on the setting that decides who can read the room.
                await set_audience(db, room.id, set())
        if "auto_role_ids" in payload:
            role_ids, bad = _uuid_set(payload.get("auto_role_ids"))
            if bad:
                return jsonify({"error": "invalid_role_id"}), 400
            if role_ids and not room.auto_join:
                return jsonify({"error": "roles_need_audience"}), 400
            if role_ids and not await _roles_exist(db, role_ids):
                return jsonify({"error": "role_not_found"}), 404
            await set_audience(db, room.id, role_ids)
        # Whatever changed above, the room settles to its rule immediately —
        # membership is not a thing that catches up later. Turning the audience
        # OFF is the one case that changes nothing: a hand-managed room keeps the
        # members it has, because the alternative is emptying somebody's room as
        # a side effect of a checkbox.
        await reconcile_room(db, room)
        await db.commit()
        await db.refresh(room)
        return jsonify(await _serialize_room_admin(db, room)), 200


@admin_bp.route("/rooms/<uuid:rid>", methods=["DELETE"])
async def delete_room(rid):
    async with async_session() as db:
        admin, err = await require_capability(db, "manage_rooms")
        if err:
            return err
        room = await db.get(Room, rid)
        if not _community_room(room):
            return jsonify({"error": "not_found"}), 404
        # Members + messages cascade via FK. Message reactions/mentions/notifications
        # are polymorphic — clean them for every message in the room first, via
        # subqueries so the ids never leave the database: asyncpg caps a statement
        # at 32,767 bind parameters, which a long-lived channel's messages exceed.
        msg_scope = select(Message.id).where(Message.room_id == rid)
        await db.execute(
            delete(Reaction).where(
                Reaction.target_type == "message", Reaction.target_id.in_(msg_scope)
            )
        )
        await db.execute(
            delete(Mention).where(
                Mention.source_type == "message", Mention.source_id.in_(msg_scope)
            )
        )
        await db.execute(delete(Notification).where(Notification.source_id.in_(msg_scope)))
        await db.delete(room)
        await db.commit()
        return jsonify({"status": "deleted"}), 200


@admin_bp.route("/rooms/<uuid:rid>/members", methods=["POST"])
async def add_member(rid):
    async with async_session() as db:
        admin, err = await require_capability(db, "manage_rooms")
        if err:
            return err
        room = await db.get(Room, rid)
        if not _community_room(room):
            return jsonify({"error": "not_found"}), 404
        if (refusal := _derived_membership(room)) is not None:
            return refusal
        payload = await request.get_json(silent=True) or {}
        try:
            mid = uuid.UUID(str(payload.get("user_id")))
        except (ValueError, AttributeError, TypeError):
            return jsonify({"error": "invalid_user_id"}), 400
        if await db.get(User, mid) is None:
            return jsonify({"error": "user_not_found"}), 404
        existing = await db.scalar(
            select(RoomMember.id).where(RoomMember.room_id == rid, RoomMember.user_id == mid)
        )
        if existing is None:
            db.add(RoomMember(room_id=rid, user_id=mid))
            # Somebody named them into this room, so somebody tells them. Only on
            # a real add — re-adding an existing member is a no-op and a
            # notification for it would be an alert about nothing happening.
            await notify(
                db, mid, kind="room_added", source_type="room", source_id=rid, actor_id=admin.id
            )
            await db.commit()
        return jsonify(await _serialize_room_admin(db, room)), 200


@admin_bp.route("/rooms/<uuid:rid>/members/<uuid:uid>", methods=["DELETE"])
async def remove_member(rid, uid):
    async with async_session() as db:
        admin, err = await require_capability(db, "manage_rooms")
        if err:
            return err
        room = await db.get(Room, rid)
        if not _community_room(room):
            return jsonify({"error": "not_found"}), 404
        if (refusal := _derived_membership(room)) is not None:
            return refusal
        await db.execute(
            delete(RoomMember).where(RoomMember.room_id == rid, RoomMember.user_id == uid)
        )
        await db.commit()
        return jsonify(await _serialize_room_admin(db, room)), 200


# ---------------------------------------------------------------- reports queue

_REPORT_TARGET_MODELS = {
    "post": Post, "message": Message,
}


@admin_bp.route("/reports", methods=["GET"])
async def list_reports():
    async with async_session() as db:
        admin, err = await require_capability(db, "moderate_content")
        if err:
            return err
        status = request.args.get("status", "open")
        # "withdrawn" is readable here but never settable below: a reporter taking
        # their own report back is visible to moderators, but is not a verdict a
        # moderator can issue on their behalf.
        stmt = select(Report)
        if status in REPORT_STATUSES:
            stmt = stmt.where(Report.status == status)
        stmt = stmt.order_by(Report.created_at.desc()).limit(200)
        reports = (await db.execute(stmt)).scalars().all()

        uids = {r.reporter_id for r in reports} | {r.resolved_by_id for r in reports if r.resolved_by_id}
        users = await load_users_by_ids(db, uids)
        # Resolve cited-rule titles for the queue.
        rule_ids = {r.rule_id for r in reports if r.rule_id}
        rules = {}
        if rule_ids:
            rules = {
                ru.id: ru
                for ru in (
                    await db.execute(select(CommunityRule).where(CommunityRule.id.in_(rule_ids)))
                ).scalars().all()
            }

        items = []
        for r in reports:
            model = _REPORT_TARGET_MODELS.get(r.target_type)
            obj = await db.get(model, r.target_id) if model else None
            target = None
            if obj is not None:
                t_author = await db.get(User, obj.author_id)
                target = {
                    "author": t_author.to_public_dict() if t_author else None,
                    "body_html": obj.body_html,
                    "removed": obj.deleted_at is not None,
                }
            reporter = users.get(r.reporter_id)
            resolver = users.get(r.resolved_by_id) if r.resolved_by_id else None
            cited = rules.get(r.rule_id) if r.rule_id else None
            items.append({
                **r.to_dict(),
                "reporter": reporter.to_public_dict() if reporter else None,
                "resolved_by": resolver.to_public_dict() if resolver else None,
                "target": target,
                "rule": {"id": str(cited.id), "title": cited.title} if cited else None,
            })
        return jsonify({"items": items}), 200


@admin_bp.route("/reports/<uuid:report_id>", methods=["PATCH"])
async def update_report(report_id):
    async with async_session() as db:
        admin, err = await require_capability(db, "moderate_content")
        if err:
            return err
        report = await db.get(Report, report_id)
        if report is None:
            return jsonify({"error": "not_found"}), 404
        status = (await request.get_json(silent=True) or {}).get("status")
        if status not in ("open", "resolved", "dismissed"):
            return jsonify({"error": "invalid_status"}), 400
        report.status = status
        if status == "open":
            report.resolved_by_id = None
            report.resolved_at = None
        else:
            report.resolved_by_id = admin.id
            report.resolved_at = datetime.now(timezone.utc)
        await db.commit()
        await db.refresh(report)
        return jsonify(report.to_dict()), 200


# ---------------------------------------------------------------- appeals queue

@admin_bp.route("/appeals", methods=["GET"])
async def list_appeals():
    async with async_session() as db:
        admin, err = await require_capability(db, "moderate_users")
        if err:
            return err
        status = request.args.get("status", "open")
        stmt = select(Appeal)
        if status in ("open", "resolved"):
            stmt = stmt.where(Appeal.status == status)
        stmt = stmt.order_by(Appeal.created_at.desc()).limit(200)
        appeals = (await db.execute(stmt)).scalars().all()
        uids = {a.user_id for a in appeals}
        users = await load_users_by_ids(db, uids)
        items = []
        for a in appeals:
            u = users.get(a.user_id)
            items.append({
                **a.to_dict(),
                "user": u.to_public_dict() if u else None,
                "still_suspended": bool(u and u.suspended_at is not None),
                # Reviewing an appeal means weighing it against what was
                # actually done and why, so both halves arrive together rather
                # than sending the reviewer off to find the other one.
                "suspension_reason": u.suspension_reason if u else None,
                "cited": await suspension_citation(db, u),
            })
        return jsonify({"items": items}), 200


@admin_bp.route("/appeals/<uuid:appeal_id>", methods=["PATCH"])
async def resolve_appeal(appeal_id):
    async with async_session() as db:
        admin, err = await require_capability(db, "moderate_users")
        if err:
            return err
        appeal = await db.get(Appeal, appeal_id)
        if appeal is None:
            return jsonify({"error": "not_found"}), 404
        appeal.status = "resolved"
        appeal.resolved_by_id = admin.id
        appeal.resolved_at = datetime.now(timezone.utc)
        await db.commit()
        await db.refresh(appeal)
        return jsonify(appeal.to_dict()), 200


# ---------------------------------------------------------------- community rules

async def _bump_rules_version(db) -> None:
    """Every rule mutation advances the site version so members get re-prompted
    (banner) the next time they load."""
    settings = await get_settings(db)
    settings.rules_version = (settings.rules_version or 0) + 1


@admin_bp.route("/rules", methods=["GET"])
async def list_rules():
    async with async_session() as db:
        admin, err = await require_capability(db, "manage_rules")
        if err:
            return err
        rules = (
            await db.execute(
                select(CommunityRule).order_by(CommunityRule.position, CommunityRule.created_at)
            )
        ).scalars().all()
        return jsonify({"items": [r.to_dict() for r in rules]}), 200


@admin_bp.route("/rules", methods=["POST"])
async def create_rule():
    async with async_session() as db:
        admin, err = await require_capability(db, "manage_rules")
        if err:
            return err
        payload = await request.get_json(silent=True) or {}
        title = (payload.get("title") or "").strip()
        if not title:
            return jsonify({"error": "title_required"}), 400
        top = await db.scalar(select(func.max(CommunityRule.position)))
        rule = CommunityRule(
            title=title,
            body=(payload.get("body") or "").strip(),
            highlighted=bool(payload.get("highlighted")),
            position=(top or 0) + 1,
        )
        db.add(rule)
        await _bump_rules_version(db)
        await db.commit()
        await db.refresh(rule)
        return jsonify(rule.to_dict()), 201


@admin_bp.route("/rules/<uuid:rid>", methods=["PATCH"])
async def update_rule(rid):
    async with async_session() as db:
        admin, err = await require_capability(db, "manage_rules")
        if err:
            return err
        rule = await db.get(CommunityRule, rid)
        if rule is None:
            return jsonify({"error": "not_found"}), 404
        payload = await request.get_json(silent=True) or {}
        if "title" in payload:
            title = (payload.get("title") or "").strip()
            if not title:
                return jsonify({"error": "title_required"}), 400
            rule.title = title
        if "body" in payload:
            rule.body = (payload.get("body") or "").strip()
        if "highlighted" in payload:
            rule.highlighted = bool(payload["highlighted"])
        if "position" in payload:
            try:
                rule.position = int(payload["position"])
            except (ValueError, TypeError):
                return jsonify({"error": "invalid_position"}), 400
        await _bump_rules_version(db)
        await db.commit()
        await db.refresh(rule)
        return jsonify(rule.to_dict()), 200


@admin_bp.route("/rules/<uuid:rid>", methods=["DELETE"])
async def delete_rule(rid):
    async with async_session() as db:
        admin, err = await require_capability(db, "manage_rules")
        if err:
            return err
        rule = await db.get(CommunityRule, rid)
        if rule is None:
            return jsonify({"error": "not_found"}), 404
        # reports.rule_id is ON DELETE SET NULL, so cited reports survive.
        await db.delete(rule)
        await _bump_rules_version(db)
        await db.commit()
        return jsonify({"status": "deleted"}), 200


# --------------------------------------------------------------- announcements
# The operator's own voice, for a window of time. Gated on `manage_rules` rather
# than on a new capability: both are the community being addressed by whoever
# runs it, and minting a capability for one tab makes the roles screen longer
# without making anything more delegable.

def _when(payload, key):
    """One ISO timestamp from the wire, or (None, error).

    Accepts the trailing `Z` the browser's own `toISOString()` produces, which
    `fromisoformat` refused before 3.11 and which is the single most likely
    thing to arrive here.
    """
    raw = payload.get(key)
    if not raw:
        return None, jsonify({"error": f"{key}_required"}), 400
    try:
        when = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None, jsonify({"error": f"invalid_{key}"}), 400
    # A naive timestamp is somebody's local clock with the offset lost. Reading
    # it as UTC is the only defensible guess, and the admin form always sends an
    # offset, so this is a floor rather than a path.
    return (when if when.tzinfo else when.replace(tzinfo=timezone.utc)), None, None


@admin_bp.route("/announcements", methods=["GET"])
async def list_announcements():
    """Everything, past and future — not just what is live.

    An operator who cannot see a scheduled or finished announcement has no way
    to answer "why can nobody see mine", which is the one question this screen
    exists to prevent. Newest window first.
    """
    async with async_session() as db:
        admin, err = await require_capability(db, "manage_rules")
        if err:
            return err
        rows = (
            await db.execute(select(Announcement).order_by(Announcement.starts_at.desc()))
        ).scalars().all()
        return jsonify({"items": [a.to_dict() for a in rows]}), 200


@admin_bp.route("/announcements", methods=["POST"])
async def create_announcement():
    async with async_session() as db:
        admin, err = await require_capability(db, "manage_rules")
        if err:
            return err
        payload = await request.get_json(silent=True) or {}
        heading = (payload.get("heading") or "").strip()
        if not heading:
            return jsonify({"error": "heading_required"}), 400
        importance = payload.get("importance") or "info"
        if importance not in IMPORTANCE:
            return jsonify({"error": "invalid_importance"}), 400
        starts_at, body, status = _when(payload, "starts_at")
        if body is not None:
            return body, status
        ends_at, body, status = _when(payload, "ends_at")
        if body is not None:
            return body, status
        if ends_at <= starts_at:
            # Caught here as well as by the CHECK so the operator gets a sentence
            # instead of a 500 — an inverted window is a typo, not an attack.
            return jsonify({"error": "window_inverted"}), 400
        row = Announcement(
            heading=heading,
            body=(payload.get("body") or "").strip(),
            importance=importance,
            starts_at=starts_at,
            ends_at=ends_at,
            created_by=admin.id,
        )
        db.add(row)
        await db.commit()
        await db.refresh(row)
        return jsonify(row.to_dict()), 201


@admin_bp.route("/announcements/<uuid:aid>", methods=["PATCH"])
async def update_announcement(aid):
    async with async_session() as db:
        admin, err = await require_capability(db, "manage_rules")
        if err:
            return err
        row = await db.get(Announcement, aid)
        if row is None:
            return jsonify({"error": "not_found"}), 404
        payload = await request.get_json(silent=True) or {}
        if "heading" in payload:
            heading = (payload.get("heading") or "").strip()
            if not heading:
                return jsonify({"error": "heading_required"}), 400
            row.heading = heading
        if "body" in payload:
            row.body = (payload.get("body") or "").strip()
        if "importance" in payload:
            if payload["importance"] not in IMPORTANCE:
                return jsonify({"error": "invalid_importance"}), 400
            row.importance = payload["importance"]
        for key in ("starts_at", "ends_at"):
            if key in payload:
                when, body, status = _when(payload, key)
                if body is not None:
                    return body, status
                setattr(row, key, when)
        if row.ends_at <= row.starts_at:
            return jsonify({"error": "window_inverted"}), 400
        # An edited announcement comes BACK for everyone who put it away.
        # Correcting a wrong date otherwise reaches only the people who had not
        # read it yet — precisely the half that did not need the correction.
        await db.execute(
            delete(AnnouncementDismissal).where(AnnouncementDismissal.announcement_id == aid)
        )
        await db.commit()
        await db.refresh(row)
        return jsonify(row.to_dict()), 200


@admin_bp.route("/announcements/<uuid:aid>", methods=["DELETE"])
async def delete_announcement(aid):
    async with async_session() as db:
        admin, err = await require_capability(db, "manage_rules")
        if err:
            return err
        row = await db.get(Announcement, aid)
        if row is None:
            return jsonify({"error": "not_found"}), 404
        # Dismissals cascade via FK.
        await db.delete(row)
        await db.commit()
        return jsonify({"status": "deleted"}), 200


# ----------------------------------------------------------------------- badges
# The badge catalog (built-in auto badges + admin-created custom ones) and manual
# awards. Gated by is_admin (a console-management surface, like rooms/boards).
def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug or "badge"


async def _unique_key(db, base: str) -> str:
    key, n = base, 1
    while (await db.execute(select(Badge.id).where(Badge.key == key))).first() is not None:
        n += 1
        key = f"{base}-{n}"
    return key


@admin_bp.route("/badges", methods=["GET"])
async def list_badges():
    async with async_session() as db:
        admin, err = await _require_admin(db)
        if err:
            return err
        badges = (
            await db.execute(select(Badge).order_by(Badge.is_auto.desc(), Badge.category, Badge.name))
        ).scalars().all()
        counts = dict(
            (await db.execute(select(UserBadge.badge_id, func.count()).group_by(UserBadge.badge_id))).all()
        )
        holders = {
            bid: [str(uid) for uid in uids]
            for bid, uids in _group_holders(
                (await db.execute(select(UserBadge.badge_id, UserBadge.user_id))).all()
            ).items()
        }
    return jsonify(
        {
            "items": [
                {**b.to_dict(), "awarded_count": int(counts.get(b.id, 0)), "holder_ids": holders.get(b.id, [])}
                for b in badges
            ]
        }
    ), 200


def _group_holders(rows) -> dict:
    out: dict = {}
    for bid, uid in rows:
        out.setdefault(bid, []).append(uid)
    return out


@admin_bp.route("/badges", methods=["POST"])
async def create_badge():
    async with async_session() as db:
        admin, err = await _require_admin(db)
        if err:
            return err
        payload = await request.get_json(silent=True) or {}
        name = (payload.get("name") or "").strip()
        if not name:
            return jsonify({"error": "name_required"}), 400
        badge = Badge(
            key=await _unique_key(db, _slugify(name)),
            name=name[:80],
            description=(payload.get("description") or "").strip()[:280],
            icon=((payload.get("icon") or "").strip() or "🏅")[:16],
            color=(payload.get("color") or "#4A5D7E").strip()[:9],
            category="custom",
            is_auto=False,
        )
        db.add(badge)
        await db.commit()
        await db.refresh(badge)
    return jsonify(badge.to_dict()), 201


@admin_bp.route("/badges/<uuid:bid>", methods=["PATCH"])
async def update_badge(bid):
    async with async_session() as db:
        admin, err = await _require_admin(db)
        if err:
            return err
        badge = await db.get(Badge, bid)
        if badge is None:
            return jsonify({"error": "not_found"}), 404
        payload = await request.get_json(silent=True) or {}
        # Only display fields are editable — never `key` or `is_auto`, which the
        # auto-award rules depend on.
        if "name" in payload and (payload.get("name") or "").strip():
            badge.name = payload["name"].strip()[:80]
        if "description" in payload:
            badge.description = (payload.get("description") or "").strip()[:280]
        if "icon" in payload:
            badge.icon = ((payload.get("icon") or "").strip() or "🏅")[:16]
        if "color" in payload:
            badge.color = (payload.get("color") or "#4A5D7E").strip()[:9]
        await db.commit()
        await db.refresh(badge)
    return jsonify(badge.to_dict()), 200


@admin_bp.route("/badges/<uuid:bid>", methods=["DELETE"])
async def delete_badge(bid):
    async with async_session() as db:
        admin, err = await _require_admin(db)
        if err:
            return err
        badge = await db.get(Badge, bid)
        if badge is None:
            return jsonify({"error": "not_found"}), 404
        if badge.is_auto:
            # Built-ins are referenced by the auto-award rules — don't orphan them.
            return jsonify({"error": "cannot_delete_builtin"}), 400
        await db.delete(badge)  # user_badges cascade
        await db.commit()
    return jsonify({"status": "deleted"}), 200


@admin_bp.route("/badges/<uuid:bid>/award", methods=["POST"])
async def award_badge(bid):
    async with async_session() as db:
        admin, err = await _require_admin(db)
        if err:
            return err
        badge = await db.get(Badge, bid)
        if badge is None:
            return jsonify({"error": "not_found"}), 404
        payload = await request.get_json(silent=True) or {}
        try:
            target_id = uuid.UUID(str(payload.get("user_id")))
        except (ValueError, TypeError):
            return jsonify({"error": "invalid_user"}), 400
        target = await db.get(User, target_id)
        if target is None:
            return jsonify({"error": "user_not_found"}), 404
        exists = (
            await db.execute(
                select(UserBadge.id).where(UserBadge.user_id == target_id, UserBadge.badge_id == bid)
            )
        ).first()
        if exists is None:
            db.add(UserBadge(user_id=target_id, badge_id=bid, awarded_by_id=admin.id))
            await notify(db, target_id, kind="achievement", source_type="badge",
                         source_id=bid, actor_id=admin.id)
            await db.commit()
            schedule_push([target_id], "Badge earned", f"You earned the {badge.name} badge.", "/profile")
    return jsonify({"status": "awarded"}), 200


@admin_bp.route("/badges/<uuid:bid>/award/<uuid:uid>", methods=["DELETE"])
async def revoke_badge(bid, uid):
    async with async_session() as db:
        admin, err = await _require_admin(db)
        if err:
            return err
        await db.execute(
            delete(UserBadge).where(UserBadge.user_id == uid, UserBadge.badge_id == bid)
        )
        await db.commit()
    return jsonify({"status": "revoked"}), 200


# ------------------------------------------------------------------- engagement
# Tunable engine knobs. key -> (min, max) clamp; int keys are rounded.
_ENG_BOUNDS = {
    "hot_halflife_days": (1, 365),
    "member_halflife_days": (1, 365),
    "weight_reaction": (0, 100),
    "weight_reply": (0, 100),
    "poll_results_window_hours": (0, 720),
    "given_credit": (0, 10),
    "engager_factor_min": (0, 100),
    "engager_factor_max": (0, 100),
    "hot_taste_min": (0, 100000),
    "early_engager_limit": (1, 50),
    "taste_threshold": (1, 100000),
    # 1 = the last listed threshold is the top level; the ceiling of 5 keeps a
    # typo from making every level past the list unreachable.
    "level_growth": (1, 5),
    "chat_chars_per_point": (1, 100000),
    "recompute_interval_minutes": (5, 1440),
    # Chat bursts. The half-life is in HOURS because that is the scale chat
    # actually decays on; the floor of 1h stops an operator from configuring
    # the catch-up view into permanent emptiness.
    "burst_halflife_hours": (1, 720),
    "burst_min_liveliness": (0, 100000),
    "burst_window_days": (1, 90),
    "nominate_min_liveliness": (0, 100000),
    # Session windowing — shared by promotion ranges and burst detection.
    "session_min_gap_minutes": (1, 1440),
    "session_max_gap_hours": (1, 168),
    "session_gap_tempo_multiple": (1, 100),
    "anchor_weight_reply": (0, 100),
    "anchor_weight_distinct_replier": (0, 100),
    "anchor_weight_reaction": (0, 100),
    "session_weight_participant": (0, 100),
    "session_weight_reply_link": (0, 100),
    "session_weight_reaction": (0, 100),
    "session_weight_message": (0, 100),
    # "What you missed" ranking. missed_floor is a multiplier, so it is capped
    # at 1 — above that, being present would BOOST a burst.
    "missed_floor": (0, 1),
    "rank_weight_hot": (0, 100),
    "rank_weight_liveliness": (0, 100),
    "rank_weight_room_affinity": (0, 100),
    "rank_weight_tag_affinity": (0, 100),
    # Stream ordering. A 0 cap makes the stream purely chronological; the
    # ceiling stops resonance from freezing the top of the feed for a week.
    "feed_boost_hours_per_point": (0, 168),
    "feed_boost_max_hours": (0, 168),
    # Highlights. The 1-day floor stops a highlight from lapsing before the
    # people it was meant for have opened the app; the cap's ceiling keeps the
    # review surface a short list someone can finish rather than a second feed.
    "highlight_lifetime_days": (1, 90),
    "highlight_max_active": (1, 50),
}


@admin_bp.route("/engagement", methods=["GET"])
async def get_engagement():
    async with async_session() as db:
        admin, err = await _require_admin(db)
        if err:
            return err
        cfg = await load_engagement_config(db)
    return jsonify(cfg.to_dict()), 200


@admin_bp.route("/engagement", methods=["PATCH"])
async def update_engagement():
    async with async_session() as db:
        admin, err = await _require_admin(db)
        if err:
            return err
        payload = await request.get_json(silent=True) or {}
        data = (await load_engagement_config(db)).to_dict()  # current effective values

        for key, (lo, hi) in _ENG_BOUNDS.items():
            if key in payload:
                try:
                    val = float(payload[key])
                except (ValueError, TypeError):
                    return jsonify({"error": f"invalid_{key}"}), 400
                val = max(lo, min(hi, val))
                data[key] = int(round(val)) if key in ENG_INT_KEYS else val

        if "level_thresholds" in payload:
            raw = payload["level_thresholds"]
            if not isinstance(raw, list) or not raw:
                return jsonify({"error": "invalid_level_thresholds"}), 400
            try:
                thresholds = sorted({int(x) for x in raw})
            except (ValueError, TypeError):
                return jsonify({"error": "invalid_level_thresholds"}), 400
            if thresholds[0] < 0 or len(thresholds) > 50:
                return jsonify({"error": "invalid_level_thresholds"}), 400
            data["level_thresholds"] = thresholds

        if data["engager_factor_min"] > data["engager_factor_max"]:
            return jsonify({"error": "engager_min_gt_max"}), 400

        settings = await get_settings(db)
        settings.engagement_config = data  # whole-object assignment marks JSONB dirty
        await db.commit()
        cfg = EngagementConfig.from_dict(data)
    return jsonify(cfg.to_dict()), 200


# ------------------------------------------------------------------- storage

# A walk over the media root is IO-bound and its answer changes slowly, so it is
# cached rather than repeated on every page load. Five minutes is long enough
# that opening the tab twice costs one walk, short enough that somebody deleting
# a gallery sees the effect while they still remember doing it.
_STORAGE_TTL_S = 300
_storage_cache: dict = {}


async def _measure_storage() -> dict:
    """Walk the media root and attribute it to assets. Off the event loop."""
    root = Config.MEDIA_ROOT
    sizes = await asyncio.get_event_loop().run_in_executor(None, scan, root)
    async with async_session() as db:
        # Shared with the retention sweep that DELETES what nothing claims. The
        # two must never disagree about what "claimed" means — see media_claims.
        assets, extras = await media_claims(db)
    report = attribute(sizes, assets, extras)
    # The disk, not just us. "4.2 GB of media" says nothing on its own; the
    # question an operator is actually asking is how close the cliff is, and
    # that depends on the filesystem the media root sits on.
    try:
        usage = shutil.disk_usage(root)
        report["disk"] = {"total_bytes": usage.total, "free_bytes": usage.free}
    except OSError:
        # A media root that cannot be stat'd is worth reporting as absent
        # rather than failing the whole page — the per-kind figures are still
        # true and still useful.
        report["disk"] = None
    report["media_root"] = root
    report["measured_at"] = datetime.now(timezone.utc).isoformat()
    return report


# -------------------------------------------------------------- dead jobs

# Enough to see a pattern without paging. If an instance ever has more failed
# background jobs than this waiting to be read, the count tells the operator so
# and the answer is to fix the handler, not to scroll.
_DEAD_JOB_LIMIT = 50


@admin_bp.route("/jobs/dead", methods=["GET"])
async def dead_jobs():
    """Background work that gave up, and why.

    A job that exhausts its attempts is kept, with its last error, so that a
    permanently broken handler can be told apart from an idle one. This is
    where it is read.
    """
    async with async_session() as db:
        _admin, err = await _require_admin(db)
        if err:
            return err
        rows = (
            await db.execute(
                select(Job)
                .where(Job.state == DEAD)
                .order_by(Job.died_at.desc())
                .limit(_DEAD_JOB_LIMIT)
            )
        ).scalars().all()
        # The count is separate from the list because it is the number that
        # matters: "showing 50 of 3,140" is the finding, not the fifty rows.
        total = await db.scalar(select(func.count()).select_from(Job).where(Job.state == DEAD))
    return jsonify({"items": [j.to_dict() for j in rows], "total": total or 0}), 200


# --------------------------------------------------------- scheduled sweeps


@admin_bp.route("/sweeps", methods=["GET"])
async def scheduled_sweeps():
    """Whether the recurring background work is actually happening.

    The other half of the dead-job surface above. A queued failure leaves a
    job row; a recurring sweep records each run's outcome, so "the nightly
    cleanup has not run for a week" is read here rather than inferred from a
    filling disk or a digest nobody received.

    Reports every sweep the code defines, not just the ones with a row, so a
    sweep that has NEVER run is visible as itself rather than as an absence. A
    missing row is the loudest version of this failure and the one an
    only-what-we-have query would hide.
    """
    async with async_session() as db:
        _admin, err = await _require_admin(db)
        if err:
            return err
        rows = {r.name: r for r in await all_runs(db)}

    items = []
    for name in SWEEPS:
        row = rows.get(name)
        items.append(
            {
                "name": name,
                "label": SWEEP_LABELS.get(name, name),
                "last_run_at": row.last_run_at.isoformat() if row else None,
                "ok": row.ok if row else None,
                "last_error": row.last_error if row else None,
                "last_ok_at": row.last_ok_at.isoformat() if row and row.last_ok_at else None,
                # Computed here rather than in the client: it is a judgement
                # about the sweep's own promised cadence, and the row is what
                # carries that promise.
                "overdue": is_overdue(row),
            }
        )
    # `healthy` is what the card switches on, so the empty state stays empty.
    # A sweep with no row yet is NOT unhealthy — a fresh instance has simply not
    # reached its first wake, and shouting on day one teaches an operator to
    # scroll past this card before it ever says something true.
    unhealthy = [i for i in items if i["ok"] is False or i["overdue"]]
    return jsonify({"items": items, "healthy": not unhealthy}), 200


# ------------------------------------------------------------------ insights

# Three aggregate scans, none of them cheap enough to run on every page load and
# none of them urgent enough to need to be. Sixty seconds is deliberately
# shorter than storage's five minutes: an owner who posts a message and reloads
# to see whether it registered should see it, or the screen teaches them not to
# trust it.
_INSIGHTS_TTL_S = 60
_insights_cache: dict = {}

# The windows the tab offers. An allowlist rather than a bounded integer so the
# cache has a fixed, tiny key space — an open `?days=` lets anyone with the
# admin cookie mint unlimited cache entries, each holding a full scan.
_INSIGHT_WINDOWS = (7, 30, 90)
# Thirty, not seven: these are small communities, and a week of a four-person
# instance is mostly zeroes. A first view that reads as empty is worse than one
# that reads as slow.
_INSIGHT_DEFAULT_DAYS = 30


async def _count_since(db, model, column, since, until=None):
    """How many `model` rows have `column` inside a half-open window.

    The model is passed rather than inferred from the column: a bare
    `select(count()).where(...)` leaves the FROM to be deduced, which is fine
    until a predicate mentions two tables and the deduction quietly widens into
    a cross join. Naming it costs one argument and cannot drift.
    """
    stmt = select(func.count()).select_from(model).where(column >= since)
    if until is not None:
        stmt = stmt.where(column < until)
    return int((await db.execute(stmt)).scalar() or 0)


# How many names the drift list will show. A page an owner cannot finish is one
# they stop opening, and the point of this panel is that each row is somebody to
# actually message. Past twenty the answer is not a list, it is that the
# community has a problem no dashboard fixes.
_DRIFT_CAP = 20


async def _drifting_members(db, cfg, today) -> list[dict]:
    """Members who have stopped showing up, and how long ago they stopped.

    ABSENCE ONLY. This deliberately does not rank anyone by what they
    contribute: `pulse_score` is documented as never being shown as a number,
    and an owner screen that sorts people by output is a scoreboard nobody asked
    to be on. Who is missing is actionable — you message someone you miss.

    Two ways onto the list, because they are different facts:

    * gone longer than the quiet window — the plain reading of "drifted";
    * a MEANINGFUL streak that has just ended — someone who came every day for a
      fortnight and stopped three days ago has not been gone long, but something
      changed, and that is worth knowing before the three days become a month.

    `current_streak` never decays: `touch_active_day` only writes on a visit, so
    a member who vanishes keeps the streak they had. That is why a broken streak
    is derived from `last_active_on` here rather than read off the row — the
    stored number is the streak they LOST, not one they still hold.
    """
    quiet_cutoff = today - timedelta(days=cfg.quiet_after_days)
    # Yesterday is still an unbroken streak — they may simply not have opened it
    # yet today. Two days is the first point at which the run is definitely over.
    streak_cutoff = today - timedelta(days=2)

    rows = (
        await db.execute(
            select(User, MemberStats)
            .join(MemberStats, MemberStats.user_id == User.id)
            .where(
                MemberStats.last_active_on.is_not(None),
                or_(
                    MemberStats.last_active_on <= quiet_cutoff,
                    and_(
                        MemberStats.current_streak >= cfg.streak_worth_noting,
                        MemberStats.last_active_on <= streak_cutoff,
                    ),
                ),
            )
            .order_by(MemberStats.last_active_on)
            .limit(_DRIFT_CAP)
        )
    ).all()

    out = []
    for user, stats in rows:
        away = (today - stats.last_active_on).days
        out.append(
            {
                "id": str(user.id),
                "display_name": user.display_name,
                "handle": user.handle,
                "avatar_path": user.avatar_path,
                "last_active_on": stats.last_active_on.isoformat(),
                "days_away": away,
                # The streak they were on when they stopped, reported only when
                # it was long enough to mean something. Null is "they were not
                # a regular", which is a different conversation from "they were,
                # and they are not now".
                "streak_lost": stats.current_streak if stats.current_streak >= cfg.streak_worth_noting else None,
                "quiet": away >= cfg.quiet_after_days,
            }
        )
    return out


async def _never_seen(db, cfg, now) -> int:
    """Accounts that were made and never used.

    Counted, not named: this is almost always an invite that did not land, and a
    list of people who never arrived is a different (and much less actionable)
    thing than a list of people who left. Bounded by the same quiet window so
    somebody who registered an hour ago is not on it.
    """
    cutoff = now - timedelta(days=cfg.quiet_after_days)
    return int(
        (
            await db.execute(
                select(func.count())
                .select_from(User)
                .join(MemberStats, MemberStats.user_id == User.id, isouter=True)
                .where(MemberStats.last_active_on.is_(None), User.created_at < cutoff)
            )
        ).scalar()
        or 0
    )


async def _unread_rooms(db, cfg, now) -> list[dict]:
    """Community rooms nobody is keeping up with.

    A room going unread is a different problem from a member drifting off, and
    it has a different fix — one is a nudge, the other is admitting a channel
    never found its people.

    Main space only (`kind == "standing"`, no group), the same scoping the admin
    Rooms tab had to learn: a private space's channels are not the community's
    to report on, and an audience the owner cannot see is not theirs to count.
    """
    rooms = (
        await db.execute(
            select(Room).where(Room.kind == "standing", Room.group_id.is_(None)).order_by(Room.position)
        )
    ).scalars().all()

    out = []
    for room in rooms:
        newest = (
            await db.execute(select(func.max(Message.created_at)).where(Message.room_id == room.id))
        ).scalar()
        members = int(
            (
                await db.execute(
                    select(func.count()).select_from(RoomMember).where(RoomMember.room_id == room.id)
                )
            ).scalar()
            or 0
        )
        if newest is None:
            behind = 0
        else:
            # Never-read counts as behind: a member who has never opened a room
            # is further behind than one who read it last week, and a NULL that
            # silently dropped out of the comparison would report the emptiest
            # rooms as the best kept up with.
            behind = int(
                (
                    await db.execute(
                        select(func.count())
                        .select_from(RoomMember)
                        .where(
                            RoomMember.room_id == room.id,
                            or_(RoomMember.last_read_at.is_(None), RoomMember.last_read_at < newest),
                        )
                    )
                ).scalar()
                or 0
            )
        silent_days = None if newest is None else (now - newest).days
        # Worth a row only if something is actually wrong: people are behind, or
        # the room has gone quiet for longer than a member would have to.
        if behind or silent_days is None or silent_days >= cfg.quiet_after_days:
            out.append(
                {
                    "id": str(room.id),
                    "name": room.name,
                    "members": members,
                    "behind": behind,
                    "last_message_at": newest.isoformat() if newest else None,
                    "silent_days": silent_days,
                }
            )
    out.sort(key=lambda r: (-r["behind"], -(r["silent_days"] or 0)))
    return out[:_DRIFT_CAP]


async def _measure_insights(days: int, now: datetime) -> dict:
    """Vitals and the promotion funnel, this window against the one before it.

    Every figure carries its predecessor so the client can render a direction.
    A bare count answers "how many"; an owner is asking "is this going up".
    """
    since = now - timedelta(days=days)
    prior = since - timedelta(days=days)
    # `last_active_on` is a DATE, so the cutoffs it is compared against must be
    # too — comparing it to a timestamp would be an implicit cast per row.
    since_day, prior_day = since.date(), since.date() - timedelta(days=days)

    async with async_session() as db:
        members_total = int((await db.execute(select(func.count()).select_from(User))).scalar() or 0)
        # Presence, not output. `touch_active_day` writes this on a VISIT
        # (streaks count showing up, not posting), so this
        # counts who showed up — which is why the tab says "showed up" and not
        # "took part". The looser reading would be the flattering one.
        active = await _count_since(db, MemberStats, MemberStats.last_active_on, since_day)
        active_prior = await _count_since(db, MemberStats, MemberStats.last_active_on, prior_day, since_day)

        joined = await _count_since(db, User, User.created_at, since)
        joined_prior = await _count_since(db, User, User.created_at, prior, since)

        # A sequential scan, knowingly. `ix_messages_room` leads with room_id, so
        # it cannot serve a community-wide count by date, and the index that
        # could serve it would exist solely for this screen. On the communities
        # this product is for that scan is milliseconds, and the TTL above means
        # it runs at most once a minute. If an instance ever outgrows that, the
        # fix is one index — not a counter to keep in step.
        messages = await _count_since(db, Message, Message.created_at, since)
        messages_prior = await _count_since(db, Message, Message.created_at, prior, since)

        # The funnel. `chat_bursts` is what the engine thought was worth keeping;
        # `post_promotions` is what a person actually kept. Both describe a slice
        # of a room and carry the same shape on purpose, which is what makes the
        # two comparable at all.
        bursts = await _count_since(db, ChatBurst, ChatBurst.started_at, since)
        promoted = await _count_since(db, PostPromotion, PostPromotion.created_at, since)

        # Who is slipping away. Not scoped to the window: drifting is a fact
        # about NOW, and a member who has been gone four months belongs on the
        # list whichever window the owner happens to be looking at.
        cfg = await load_engagement_config(db)
        drifting = await _drifting_members(db, cfg, now.date())
        never_seen = await _never_seen(db, cfg, now)
        unread_rooms = await _unread_rooms(db, cfg, now)

    return {
        "window_days": days,
        "generated_at": now.isoformat(),
        "members": {"total": members_total, "active": active, "active_prior": active_prior,
                    "joined": joined, "joined_prior": joined_prior},
        "messages": {"count": messages, "count_prior": messages_prior},
        # No rate is computed here. Nothing sensible divides by zero bursts, and
        # a server that answers 0.0 hands the client a number that reads as "you
        # promote nothing" when the truth is "the engine has not found anything
        # yet" — a distinction only the raw pair preserves.
        "promotions": {"bursts": bursts, "promoted": promoted},
        # Absence, never a ranking — see _drifting_members. `quiet_after_days`
        # travels with the answer so the UI can say what "quiet" currently means
        # rather than hardcoding a number the operator may have changed.
        "drifting": {
            "quiet_after_days": cfg.quiet_after_days,
            "streak_worth_noting": cfg.streak_worth_noting,
            "members": drifting,
            "never_seen": never_seen,
            "rooms": unread_rooms,
        },
    }


@admin_bp.route("/insights", methods=["GET"])
async def community_insights():
    """Whether the community is alive, and whether the idea is being used.

    Two questions an owner cannot otherwise answer without a psql prompt: is
    anyone here besides me, and are conversations actually being kept. The
    second is the one no other product can report, because promotion is the only
    way into the stream — so a busy community that promotes nothing is failing
    in a way message volume alone would never show.
    """
    async with async_session() as db:
        _admin, err = await _require_admin(db)
        if err:
            return err
    days = _parse_int(request.args.get("days")) or _INSIGHT_DEFAULT_DAYS
    if days not in _INSIGHT_WINDOWS:
        days = _INSIGHT_DEFAULT_DAYS
    now = datetime.now(timezone.utc)
    cached = _insights_cache.get(days)
    if cached and now.timestamp() - cached.get("at", 0) < _INSIGHTS_TTL_S:
        return jsonify(cached["report"]), 200
    report = await _measure_insights(days, now)
    _insights_cache[days] = {"report": report, "at": now.timestamp()}
    return jsonify(report), 200


@admin_bp.route("/storage", methods=["GET"])
async def storage_usage():
    """What the media directory is holding, and how much room is left.

    Nothing reaps images (retention.py sweeps audio only), so this only ever
    grows — and because files are served by path out of dated subdirectories,
    nothing gets slower as it does. The failure mode is a full disk, arriving
    without warning. This is the warning.
    """
    async with async_session() as db:
        _admin, err = await _require_admin(db)
        if err:
            return err
    now = datetime.now(timezone.utc).timestamp()
    cached = _storage_cache.get("report")
    if cached and now - _storage_cache.get("at", 0) < _STORAGE_TTL_S:
        return jsonify(cached), 200
    report = await _measure_storage()
    _storage_cache["report"] = report
    _storage_cache["at"] = now
    return jsonify(report), 200


# ------------------------------------------------------------------- the log


def _parse_when(raw: str | None):
    """An ISO timestamp from a query string, or None.

    Malformed is treated as absent rather than as a 400: these come from a date
    picker, and an operator halfway through typing a date should see an
    unfiltered list rather than an error. Which is only safe because the caller
    REPORTS what it ignored — see `read_logs`.

    Repairs one mangled shape before giving up. `+` is how a query string spells
    a space, so an unencoded `2026-08-30T11:00:00+00:00` arrives as
    `...11:00:00 00:00` and will not parse; without the repair, a `since` filter
    from a copied URL silently matches everything. The substitution is anchored
    to a trailing `HH:MM` so the legitimate space-separated form
    (`2026-08-30 11:00:00`) is left alone.
    """
    if not raw:
        return None
    parsed = None
    for candidate in (raw, re.sub(r" (\d{2}:\d{2})$", r"+\1", raw)):
        try:
            parsed = datetime.fromisoformat(candidate)
            break
        except ValueError:
            continue
    if parsed is None:
        return None
    # A naive value from a picker means "in UTC", which is what the column
    # stores and what the whole surface displays. Comparing naive against an
    # aware column raises rather than comparing wrongly, so this cannot be left
    # to chance.
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _parse_int(raw: str | None):
    try:
        return int(raw) if raw else None
    except (TypeError, ValueError):
        return None


def _parse_uuid(raw: str | None):
    try:
        return uuid.UUID(raw) if raw else None
    except (TypeError, ValueError):
        return None


@admin_bp.route("/logs", methods=["GET"])
async def read_logs():
    """The internal log, filtered.

    This is the surface the whole thing was built for: a self-hosted operator's
    logs otherwise live in `docker logs`, so "why did this member get a 403 last
    night" costs a shell and a scroll — assuming the container has not been
    restarted since.

    Every filter composes, because a real investigation narrows on two or three
    at once. `level` is a FLOOR: asking for warnings shows warnings, errors and
    criticals, because a filter that hides the worse thing you were looking for
    is worse than no filter.

    `counts` deliberately ignores the level floor — they are the level buttons'
    badges, and "3 errors in what you are looking at" is what tells somebody
    where to go next. Applying the floor to them would show zero beside every
    level except the one already chosen.

    `ignored` names any filter that was asked for and could not be parsed. The
    leniency above is right — a half-typed date should not replace the log with
    an error — but being SILENT about it is not: a `since` that quietly matched
    everything is indistinguishable from one that worked, which is how the first
    version of this shipped.

    `dropped` and `queued` are the writer's own health. A full queue drops
    records, and an operator reading a suspiciously quiet log has to be able to
    tell "nothing happened" from "nothing is being written down" — that
    distinction is the reason the counter exists at all.

    This route is never itself recorded (logs/requests.py), or watching the log
    would fill it.
    """
    from roundtable.content.cursor import decode_cursor, encode_cursor
    from roundtable.logs import capture, query as logq

    async with async_session() as db:
        _admin, err = await _require_admin(db)
        if err:
            return err

        args = request.args
        parsed = {
            "status": _parse_int(args.get("status")),
            "user": _parse_uuid(args.get("user")),
            "since": _parse_when(args.get("since")),
            "until": _parse_when(args.get("until")),
        }
        level = (args.get("level") or "").strip().lower() or None
        floor = logq.level_term(level)
        # A filter that was ASKED for and could not be understood is reported
        # rather than dropped in silence. Being lenient about a half-typed date
        # is right; being quiet about it is how a `since` that matched
        # everything shipped and looked exactly like a working filter.
        ignored = [name for name, value in parsed.items() if args.get(name) and value is None]
        if level and floor is None:
            ignored.append("level")

        base = logq.build_filters(
            logger=(args.get("logger") or "").strip() or None,
            q=(args.get("q") or "").strip() or None,
            path=(args.get("path") or "").strip() or None,
            status=parsed["status"],
            user_id=parsed["user"],
            since=parsed["since"],
            until=parsed["until"],
        )
        raw_cursor = args.get("cursor")
        rows, next_key = await logq.search(
            db,
            filters=base + ([floor] if floor is not None else []),
            cursor=decode_cursor(raw_cursor) if raw_cursor else None,
            limit=_parse_int(args.get("limit")) or logq.PAGE_SIZE,
        )
        # Counted over the unfiltered-by-level set, and only on the first page:
        # paging is a scroll, and re-running an aggregate over the whole matching
        # set for every screenful is the one way this surface could get slow.
        counts = None if raw_cursor else await logq.level_counts(db, base)

    return jsonify(
        {
            "items": [r.to_dict() for r in rows],
            "next_cursor": encode_cursor(*next_key) if next_key else None,
            "counts": counts,
            "ignored": ignored,
            "dropped": capture.dropped(),
            "queued": capture.queued(),
        }
    ), 200
