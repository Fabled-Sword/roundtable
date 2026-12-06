"""Serve the built Vue SPA.

The Dockerfile builds the frontend and copies its dist/ into ``static/`` here.
This blueprint serves those assets and, for any unmatched non-API path, falls
back to index.html so client-side routes (/chat, /admin, deep links on refresh)
resolve. Registered last; API/media/oidc blueprints own their prefixes and match
first, so this only ever handles real static files and SPA routes.
"""
import os

from quart import Blueprint, abort, send_file, send_from_directory

frontend_bp = Blueprint("frontend", __name__)

STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")
_INDEX = os.path.join(STATIC_DIR, "index.html")

# Prefixes owned by the API/asset layer — never fall back to the SPA for these,
# so a bad /api path still returns a real 404 instead of masking it with HTML.
#
# `oidc` and `.well-known` are listed though nothing here serves them: a client
# asking for `/.well-known/openid-configuration` should get a 404, not 200 and
# a page of HTML where it expected JSON.
_RESERVED = ("api/", "health", "media/", "oidc", ".well-known")


@frontend_bp.route("/")
async def index():
    if not os.path.isfile(_INDEX):
        # Backend running without a built frontend (e.g. local API-only dev).
        return {"error": "frontend_not_built"}, 404
    return await send_file(_INDEX)


@frontend_bp.route("/<path:path>")
async def spa(path):
    if path.startswith(_RESERVED):
        abort(404)
    # Serve a real built asset (JS/CSS/sw.js/favicon) when it exists…
    candidate = os.path.normpath(os.path.join(STATIC_DIR, path))
    if candidate.startswith(STATIC_DIR) and os.path.isfile(candidate):
        return await send_from_directory(STATIC_DIR, path)
    # …otherwise hand back the SPA shell for client-side routing.
    if not os.path.isfile(_INDEX):
        return {"error": "frontend_not_built"}, 404
    return await send_file(_INDEX)
