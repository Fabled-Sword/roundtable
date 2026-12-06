"""Tag discovery endpoints: autocomplete (composer) + trending (rail)."""
from quart import Blueprint, jsonify, request

from roundtable.auth.guards import require_auth
from roundtable.models import async_session
from roundtable.tags.service import autocomplete, trending

tags_bp = Blueprint("tags", __name__, url_prefix="/api/tags")


@tags_bp.route("", methods=["GET"])
@require_auth
async def list_tags():
    """Autocomplete suggestions for the composer's tag field. `q` is the typed
    prefix (empty = most-used overall)."""
    query = request.args.get("q", "")
    async with async_session() as db:
        return jsonify({"items": await autocomplete(db, query)}), 200


@tags_bp.route("/trending", methods=["GET"])
@require_auth
async def trending_tags():
    async with async_session() as db:
        return jsonify({"items": await trending(db)}), 200
