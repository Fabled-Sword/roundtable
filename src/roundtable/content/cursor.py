"""Opaque keyset-pagination cursor shared by the feed and other lists.

Both paginate on a `(timestamp, id)` key in DESC order, encoding the boundary row
as a base64'd JSON blob. Cursors are ephemeral (never stored), so the two callers
can share one encoding — they differ only in which timestamp column they key on,
which they pass in.
"""
import base64
import json
import uuid
from datetime import datetime


def encode_cursor(ts: datetime, row_id) -> str:
    """Encode a `(timestamp, id)` boundary into an opaque cursor string."""
    raw = json.dumps({"ts": ts.isoformat(), "id": str(row_id)})
    return base64.urlsafe_b64encode(raw.encode()).decode()


def decode_cursor(raw: str) -> tuple[datetime, uuid.UUID] | None:
    """Decode a cursor back into `(timestamp, id)`, or None if it's malformed
    (a bad cursor just restarts pagination from the top)."""
    try:
        data = json.loads(base64.urlsafe_b64decode(raw.encode()))
        return datetime.fromisoformat(data["ts"]), uuid.UUID(data["id"])
    except Exception:
        return None
