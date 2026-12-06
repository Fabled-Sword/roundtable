import logging
import os

from quart import Quart

from roundtable.config import Config
from roundtable.secret_key import load_or_create_secret_key


def create_app() -> Quart:
    logging.basicConfig(
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        level=getattr(logging, Config.LOG_LEVEL.upper(), logging.INFO),
    )

    # Generate-or-load the app secret from the data volume on boot; it backs both
    # sessions (below) and HMAC email tokens (auth.tokens reads Config.SECRET_KEY).
    Config.SECRET_KEY = load_or_create_secret_key(Config.DATA_DIR)
    os.makedirs(Config.MEDIA_ROOT, exist_ok=True)
    os.makedirs(Config.TRANSCODE_ROOT, exist_ok=True)

    app = Quart("roundtable", static_folder=None)
    app.secret_key = Config.SECRET_KEY
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_SECURE"] = Config.SECURE_COOKIES
    # One number for the cookie and the server-side idle limit (auth/sessions.py).
    from roundtable.auth.sessions import LIFETIME as _SESSION_LIFETIME
    app.config["PERMANENT_SESSION_LIFETIME"] = _SESSION_LIFETIME
    # Reject oversize uploads at the body-parse layer; +1MB headroom for the
    # multipart envelope around the configured image cap.
    app.config["MAX_CONTENT_LENGTH"] = Config.MAX_UPLOAD_BYTES + 1024 * 1024

    from roundtable.health import health_bp
    app.register_blueprint(health_bp)

    from roundtable.auth.native import native_bp
    app.register_blueprint(native_bp)

    from roundtable.auth.oidc import oidc_bp
    app.register_blueprint(oidc_bp)

    from roundtable.client.routes import client_bp
    app.register_blueprint(client_bp)

    from roundtable.users.routes import users_bp
    app.register_blueprint(users_bp)

    from roundtable.media.routes import media_bp
    app.register_blueprint(media_bp)

    from roundtable.links.routes import links_bp
    app.register_blueprint(links_bp)

    from roundtable.posts.routes import posts_bp
    app.register_blueprint(posts_bp)

    from roundtable.posts.reaction_routes import reactions_bp
    app.register_blueprint(reactions_bp)

    from roundtable.posts.search_routes import search_bp
    app.register_blueprint(search_bp)

    from roundtable.blocks.routes import blocks_bp
    app.register_blueprint(blocks_bp)

    from roundtable.mentions.routes import mentions_bp
    app.register_blueprint(mentions_bp)

    from roundtable.badges.routes import badges_bp
    app.register_blueprint(badges_bp)

    from roundtable.content.routes import content_bp
    app.register_blueprint(content_bp)

    from roundtable.content.report_routes import reports_bp
    app.register_blueprint(reports_bp)

    from roundtable.content.rules_routes import rules_bp
    app.register_blueprint(rules_bp)
    from roundtable.content.welcome import welcome_bp
    app.register_blueprint(welcome_bp)

    from roundtable.content.announcement_routes import announcements_bp
    app.register_blueprint(announcements_bp)

    from roundtable.content.appeal_routes import appeal_bp
    app.register_blueprint(appeal_bp)

    from roundtable.chat.routes import chat_bp
    app.register_blueprint(chat_bp)

    from roundtable.chat.ws import chat_ws_bp
    app.register_blueprint(chat_ws_bp)

    from roundtable.voice.routes import voice_bp
    app.register_blueprint(voice_bp)

    from roundtable.soundboard.routes import soundboard_bp
    app.register_blueprint(soundboard_bp)

    from roundtable.presence.routes import presence_bp
    app.register_blueprint(presence_bp)

    from roundtable.groups.routes import groups_bp
    app.register_blueprint(groups_bp)

    from roundtable.polls.routes import polls_bp
    app.register_blueprint(polls_bp)

    from roundtable.promotions.routes import promotions_bp
    app.register_blueprint(promotions_bp)

    from roundtable.bursts.routes import bursts_bp
    app.register_blueprint(bursts_bp)

    from roundtable.highlights.routes import highlights_bp
    app.register_blueprint(highlights_bp)

    from roundtable.events.routes import events_bp
    app.register_blueprint(events_bp)

    from roundtable.tags.routes import tags_bp
    app.register_blueprint(tags_bp)

    from roundtable.emoji.routes import emoji_bp
    app.register_blueprint(emoji_bp)

    from roundtable.roles.routes import roles_bp
    app.register_blueprint(roles_bp)

    from roundtable.notifications.routes import notifications_bp
    app.register_blueprint(notifications_bp)

    from roundtable.notifications.push_routes import push_bp
    app.register_blueprint(push_bp)

    from roundtable.admin.routes import admin_bp
    app.register_blueprint(admin_bp)

    from roundtable.invites.routes import invites_bp
    app.register_blueprint(invites_bp)

    from roundtable.patreon.routes import patreon_bp
    app.register_blueprint(patreon_bp)

    # Registered last: serves the built Vue SPA + assets, with an index.html
    # fallback for client-side routes. API blueprints above own their prefixes.
    from roundtable.security.reports import csp_report_bp
    app.register_blueprint(csp_report_bp)

    from roundtable.frontend import frontend_bp
    app.register_blueprint(frontend_bp)

    # One row per request that failed or was slow (logs/requests.py). Registered
    # before the other per-request hooks so its `before_request` timer starts
    # ahead of any work they do, and its `after_request` runs after theirs —
    # Quart runs after_request handlers in reverse registration order, so this
    # sees the response every other hook has finished with.
    from roundtable.logs.requests import install as _install_request_log
    _install_request_log(app)

    # Registered AFTER the request log, which by the reverse-order rule above
    # means its `after_request` runs BEFORE the log's — so the row the log
    # writes describes the response as it actually goes out, headers included.
    from roundtable.security.headers import install as _install_security_headers
    _install_security_headers(app)

    # Resolves the session cookie to a live server-side session, or to nobody
    # (auth/sessions.py). Registered before every hook that asks who is
    # signed in, which is all of them below.
    from roundtable.auth.sessions import load_session
    app.before_request(load_session)
    app.before_websocket(load_session)

    @app.before_request
    async def _confine_suspended_session():
        # A suspended member holds a REAL session now:
        # they sign in and land on their own profile with the suspension and a
        # way to appeal it. So suspension is enforced here, over the whole API,
        # rather than only at the write boundary: /me answers for a suspended
        # member, so nothing else stops their session reaching the rest.
        #
        # auth.exile owns the policy; this is only the place it is applied. The
        # check is a per-worker cache (see auth.suspension) rather than a
        # session per request: suspension is the rarest state in the system and
        # this runs on every single call.
        from quart import request as req

        path = req.path
        # Cheapest possible exit for the overwhelmingly common case. Everything
        # outside /api/ is the SPA shell and /media/*, which exile_allows would
        # admit anyway — this just avoids touching the session to learn that.
        if not path.startswith("/api/"):
            return None
        from roundtable.auth.sessions import current_user_id
        uid = current_user_id()
        if uid is None:
            return None
        from roundtable.auth.exile import exile_allows
        if exile_allows(path, req.method, uid):
            return None
        from roundtable.auth.suspension import is_blocked
        if await is_blocked(uid):
            from quart import jsonify
            # The clients read this slug to send them back to their own
            # profile, which is the only place an exiled session belongs.
            return jsonify({"error": "account_suspended"}), 403
        return None

    @app.before_serving
    async def _start_chat_realtime() -> None:
        # One LISTEN connection per worker for chat realtime fan-out.
        from roundtable.chat.realtime import start_listener
        await start_listener()

    @app.after_serving
    async def _stop_chat_realtime() -> None:
        from roundtable.chat.realtime import stop_listener
        await stop_listener()

    @app.before_serving
    async def _bootstrap_vapid_keys() -> None:
        # Auto-generate the Web Push VAPID keypair on first boot (no manual setup).
        from roundtable.notifications.push import ensure_keys
        await ensure_keys()

    @app.before_serving
    async def _start_digest() -> None:
        from roundtable.notifications.digest import start_scheduler
        await start_scheduler()

    @app.after_serving
    async def _stop_digest() -> None:
        from roundtable.notifications.digest import stop_scheduler
        await stop_scheduler()

    @app.before_serving
    async def _start_engagement() -> None:
        from roundtable.engagement.jobs import start_scheduler
        await start_scheduler()

    @app.after_serving
    async def _stop_engagement() -> None:
        from roundtable.engagement.jobs import stop_scheduler
        await stop_scheduler()

    @app.before_serving
    async def _start_patreon() -> None:
        from roundtable.patreon.sync import start_scheduler
        await start_scheduler()

    @app.after_serving
    async def _stop_patreon() -> None:
        from roundtable.patreon.sync import stop_scheduler
        await stop_scheduler()

    @app.before_serving
    async def _start_log_writer() -> None:
        # Installed FIRST among the background loops: everything started after
        # it can have its own startup problems recorded, which is exactly the
        # window an operator cannot otherwise see into.
        from roundtable.logs.capture import start_writer
        from roundtable.logs.settings_cache import refresh
        await refresh(force=True)
        await start_writer()

    @app.after_serving
    async def _stop_log_writer() -> None:
        # Last out, and it flushes on the way: the records written while
        # something was going wrong enough to warrant a restart are the ones
        # worth keeping.
        from roundtable.logs.capture import stop_writer
        await stop_writer()

    @app.before_serving
    async def _start_jobs() -> None:
        # Drains the durable job queue (link unfurls, animated transcodes).
        # Every worker runs one; jobs are claimed with SKIP LOCKED, so they share the
        # work rather than duplicating it, and a backlog left by a restart is
        # picked up here.
        from roundtable.jobs.queue import start_worker
        await start_worker()

    @app.after_serving
    async def _stop_jobs() -> None:
        from roundtable.jobs.queue import stop_worker
        await stop_worker()

    return app
