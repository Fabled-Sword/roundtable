from quart import Blueprint, jsonify, request
from sqlalchemy import select

from roundtable.auth.guards import require_auth
from roundtable.links.embed import safe_embed_html
from roundtable.links.service import resolve_and_cache
from roundtable.models import async_session
from roundtable.models.link_cache import LinkUnwrapCache

links_bp = Blueprint("links", __name__, url_prefix="/api/links")


def _card(row: LinkUnwrapCache) -> dict:
    if row.embed_html:
        kind = "oembed_video"
    elif row.og_title or row.og_image_url:
        kind = "og_link"
    else:
        kind = "link"
    return {
        "original_url": row.original_url,
        "cleaned_url": row.cleaned_url,
        # Drives the composer's "✓ Tracking parameters removed" pill.
        "tracking_removed": bool(row.cleaned_url and row.cleaned_url != row.original_url),
        "kind": kind,
        "provider": row.oembed_provider,
        "embed_html": row.embed_html,
        "title": row.og_title,
        "description": row.og_description,
        "site_name": row.og_site_name,
        "image_url": row.og_image_url,
        "thumbnail_url": f"/media/{row.thumbnail_path}" if row.thumbnail_path else None,
        "image_width": row.og_image_width,
        "image_height": row.og_image_height,
        "failed": row.failed,
    }


@links_bp.route("/embed", methods=["GET"])
@require_auth
async def embed():
    """Click-to-load: return a sandboxed player for an embeddable cached link.

    The card carries data-card-url; the client calls this only when the member
    clicks an embeddable card, so no third-party iframe loads until then.
    """
    url = (request.args.get("url") or "").strip()
    if not url:
        return jsonify({"error": "missing_url"}), 400
    async with async_session() as db:
        row = (
            await db.execute(select(LinkUnwrapCache).where(LinkUnwrapCache.original_url == url))
        ).scalar_one_or_none()
    html = safe_embed_html(row.embed_html) if row else None
    if not html:
        return jsonify({"error": "no_embed"}), 404
    return jsonify({"html": html, "provider": row.oembed_provider}), 200


@links_bp.route("/resolve", methods=["POST"])
@require_auth
async def resolve():
    """Resolve one link for the composer's live preview.

    The fetch/cache/upsert logic lives in `links/service.py` because the
    server-side unfurl that runs after a write needs exactly the same thing —
    this endpoint is the interactive front door to it, not the only way in.
    """
    payload = await request.get_json(silent=True) or {}
    url = (payload.get("url") or "").strip()
    if not url:
        return jsonify({"error": "missing_url"}), 400

    async with async_session() as db:
        row = await resolve_and_cache(db, url)
    if row is None:  # pragma: no cover - the upsert just wrote it
        return jsonify({"error": "resolve_failed"}), 502
    return jsonify(_card(row)), 200
