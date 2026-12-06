"""Minimal RFC-5545-ish recurrence for calendar events.

A constrained RRULE subset plus EXDATE, with a dependency-free occurrence
expander. The value lives in ``events.recurrence`` as iCal-style lines::

    RRULE:FREQ=WEEKLY;INTERVAL=1;UNTIL=20260901T000000Z
    EXDATE:20260708T180000Z,20260715T180000Z

Supported FREQ: DAILY, WEEKLY, MONTHLY, YEARLY. Supported parts: INTERVAL,
and at most one of UNTIL / COUNT. No BYDAY/BYMONTH yet — a WEEKLY rule recurs
on dtstart's weekday, MONTHLY on its day-of-month (months without that day are
skipped), YEARLY on its month+day (Feb 29 skips non-leap years). Deliberately
small so it round-trips cleanly to CalDAV later.
"""
import calendar
from datetime import datetime, timezone

FREQUENCIES = ("DAILY", "WEEKLY", "MONTHLY", "YEARLY")

# Safety rails for the expander so a malformed/unbounded rule can never loop away.
_MAX_CANDIDATES = 1000  # hard ceiling on rule iterations
_DEFAULT_SERIES_CAP = 100  # occurrences returned per series when unbounded


def _fmt_utc(dt: datetime) -> str:
    """Compact iCal UTC stamp: 20260901T000000Z."""
    return dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _parse_utc(stamp: str) -> datetime | None:
    try:
        return datetime.strptime(stamp.strip(), "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
    except (ValueError, AttributeError):
        return None


def build_recurrence(
    freq: str | None,
    interval: int = 1,
    until: datetime | None = None,
    count: int | None = None,
) -> str | None:
    """Build the stored recurrence string, or None for a one-off event.

    Returns None when ``freq`` is falsy/unsupported. ``until`` and ``count`` are
    mutually exclusive; ``until`` wins if both are given.
    """
    if not freq:
        return None
    freq = str(freq).upper()
    if freq not in FREQUENCIES:
        return None
    interval = max(1, int(interval or 1))
    parts = [f"FREQ={freq}", f"INTERVAL={interval}"]
    if until is not None:
        parts.append(f"UNTIL={_fmt_utc(until)}")
    elif count is not None and int(count) > 0:
        parts.append(f"COUNT={int(count)}")
    return "RRULE:" + ";".join(parts)


def parse_recurrence(text: str | None) -> dict | None:
    """Parse a stored recurrence string into a dict, or None if absent/invalid.

    Returns ``{freq, interval, until, count, exdates}`` where ``until`` is an
    aware datetime or None, ``count`` an int or None, and ``exdates`` a set of
    aware datetimes.
    """
    if not text:
        return None
    rule: dict | None = None
    exdates: set[datetime] = set()
    for line in str(text).splitlines():
        line = line.strip()
        if not line:
            continue
        name, _, value = line.partition(":")
        name = name.upper()
        if name == "RRULE":
            fields: dict[str, str] = {}
            for part in value.split(";"):
                k, _, v = part.partition("=")
                if k:
                    fields[k.strip().upper()] = v.strip()
            freq = fields.get("FREQ", "").upper()
            if freq not in FREQUENCIES:
                return None
            try:
                interval = max(1, int(fields.get("INTERVAL", "1")))
            except ValueError:
                interval = 1
            until = _parse_utc(fields["UNTIL"]) if "UNTIL" in fields else None
            count = None
            if "COUNT" in fields:
                try:
                    count = max(1, int(fields["COUNT"]))
                except ValueError:
                    count = None
            rule = {"freq": freq, "interval": interval, "until": until, "count": count}
        elif name == "EXDATE":
            for stamp in value.split(","):
                dt = _parse_utc(stamp)
                if dt is not None:
                    exdates.add(dt)
    if rule is None:
        return None
    rule["exdates"] = exdates
    return rule


def add_exdate(text: str, occurrence: datetime) -> str:
    """Return the recurrence string with ``occurrence`` added to its EXDATE set."""
    rule = parse_recurrence(text)
    exdates = set(rule["exdates"]) if rule else set()
    exdates.add(occurrence.astimezone(timezone.utc))
    rrule = build_recurrence(
        rule["freq"] if rule else None,
        rule["interval"] if rule else 1,
        rule["until"] if rule else None,
        rule["count"] if rule else None,
    )
    lines = [rrule] if rrule else []
    if exdates:
        lines.append("EXDATE:" + ",".join(_fmt_utc(d) for d in sorted(exdates)))
    return "\n".join(lines)


def _add_months(dt: datetime, months: int) -> datetime | None:
    """dt shifted by N months, preserving day-of-month; None if the day is out of
    range for the target month (e.g. Jan 31 + 1 month)."""
    base = dt.month - 1 + months
    year = dt.year + base // 12
    month = base % 12 + 1
    if dt.day > calendar.monthrange(year, month)[1]:
        return None
    return dt.replace(year=year, month=month)


def _nth(dtstart: datetime, freq: str, interval: int, k: int) -> datetime | None:
    """The k-th (0-based) candidate of the rule, or None if it lands on a date
    that doesn't exist (skipped, not clamped)."""
    if k == 0:
        return dtstart
    step = interval * k
    if freq == "DAILY":
        return dtstart + _delta(days=step)
    if freq == "WEEKLY":
        return dtstart + _delta(days=7 * step)
    if freq == "MONTHLY":
        return _add_months(dtstart, step)
    if freq == "YEARLY":
        return _add_months(dtstart, 12 * step)
    return None


def _delta(days: int):
    from datetime import timedelta

    return timedelta(days=days)


def expand(
    dtstart: datetime,
    text: str | None,
    window_start: datetime,
    window_end: datetime,
    cap: int = _DEFAULT_SERIES_CAP,
) -> list[datetime]:
    """Occurrence start times of a (possibly recurring) event within
    ``[window_start, window_end]``, inclusive.

    A non-recurring event yields ``[dtstart]`` if it falls in the window.
    EXDATE-excluded dates are removed *after* generation but still count toward
    COUNT (per RFC 5545). Bounded by ``cap`` and an internal iteration ceiling.
    """
    rule = parse_recurrence(text)
    if rule is None:
        return [dtstart] if window_start <= dtstart <= window_end else []

    freq, interval = rule["freq"], rule["interval"]
    until, count, exdates = rule["until"], rule["count"], rule["exdates"]

    out: list[datetime] = []
    emitted = 0  # generated candidates (counts toward COUNT, pre-EXDATE)
    for k in range(_MAX_CANDIDATES):
        if count is not None and emitted >= count:
            break
        candidate = _nth(dtstart, freq, interval, k)
        if candidate is None:
            continue  # skipped date (e.g. Feb 30) — does not count
        if until is not None and candidate > until:
            break
        if candidate > window_end:
            break
        emitted += 1
        if candidate >= window_start and candidate not in exdates:
            out.append(candidate)
            if len(out) >= cap:
                break
    return out


def summarize(text: str | None) -> str | None:
    """Short human label for a recurrence, e.g. 'Repeats every 2 weeks'."""
    rule = parse_recurrence(text)
    if rule is None:
        return None
    unit = {"DAILY": "day", "WEEKLY": "week", "MONTHLY": "month", "YEARLY": "year"}[rule["freq"]]
    n = rule["interval"]
    base = f"Repeats every {unit}" if n == 1 else f"Repeats every {n} {unit}s"
    if rule["until"] is not None:
        base += " until " + rule["until"].date().isoformat()
    elif rule["count"] is not None:
        base += f", {rule['count']} times"
    return base
