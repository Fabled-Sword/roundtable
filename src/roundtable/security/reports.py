"""Where browsers report what the content policy blocked, or would have.

The policy is sent report-only until an operator enforces it, and this is the
measurement that decision rests on: each report becomes a WARNING on the
`roundtable.csp` logger, which the log capture writes to the admin Logs. The
operator flips enforcement on once that logger has run quiet across ordinary
use.

Unauthenticated, as it has to be: browsers send these on their own, and a report
from a signed-out page is as useful as any. That makes it an endpoint anyone can
post to, so it is built to be cheap and to be impossible to flood the log with:

* one log line per distinct (directive, blocked source, page) per worker, and
* at most `_MAX_DISTINCT` distinct ones per worker per process lifetime,
  after which reports are accepted and dropped,
* with every field truncated before it is logged.
"""
from __future__ import annotations

import json
import logging

from quart import Blueprint, request

from roundtable.security.headers import REPORT_PATH

logger = logging.getLogger("roundtable.csp")

csp_report_bp = Blueprint("csp_report", __name__)

_MAX_DISTINCT = 500
_FIELD_CHARS = 200
_seen: set[tuple[str, str, str]] = set()


def _field(report: dict, *names: str) -> str:
    for name in names:
        value = report.get(name)
        if isinstance(value, str) and value:
            return value[:_FIELD_CHARS]
    return "?"


def record(report: dict) -> bool:
    """Log one violation report unless it is a repeat. Returns whether it logged."""
    # Two shapes in the wild: the `report-uri` one (kebab-case, under
    # "csp-report") and the Reporting API one (camelCase, under "body").
    directive = _field(report, "effective-directive", "effectiveDirective", "violated-directive")
    blocked = _field(report, "blocked-uri", "blockedURL")
    page = _field(report, "document-uri", "documentURL")
    key = (directive, blocked, page)
    if key in _seen or len(_seen) >= _MAX_DISTINCT:
        return False
    _seen.add(key)
    disposition = _field(report, "disposition")
    logger.warning("content policy %s: %s blocked %s on %s", disposition, directive, blocked, page)
    return True


@csp_report_bp.route(REPORT_PATH, methods=["POST"])
async def csp_report():
    # Browsers send `application/csp-report` or `application/reports+json`,
    # neither of which get_json() accepts by default.
    raw = await request.get_data(as_text=True)
    try:
        payload = json.loads(raw)
    except ValueError:
        return "", 204
    reports = payload if isinstance(payload, list) else [payload]
    for item in reports:
        if not isinstance(item, dict):
            continue
        body = item.get("csp-report") or item.get("body") or {}
        if isinstance(body, dict):
            record(body)
    return "", 204
