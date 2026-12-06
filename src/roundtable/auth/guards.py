"""Route guards.

`require_auth` replaces the `if current_user_id() is None: return 401` preamble
that opened nearly every authenticated handler. Decorated handlers may still call
`current_user_id()` to read the (now guaranteed non-None) caller id. Stacks under
the blueprint route decorator:

    @posts_bp.route("", methods=["GET"])
    @require_auth
    async def feed():
        user_id = current_user_id()
        ...
"""
import functools

from quart import jsonify

from roundtable.auth.sessions import current_user_id


def require_auth(fn):
    """401 unless a session user is present, else run the handler unchanged."""
    @functools.wraps(fn)
    async def wrapper(*args, **kwargs):
        if current_user_id() is None:
            return jsonify({"error": "not_authenticated"}), 401
        return await fn(*args, **kwargs)

    return wrapper
