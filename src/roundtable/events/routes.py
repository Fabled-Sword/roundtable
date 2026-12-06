"""Calendar events + RSVPs (Phase 4a). Group-scopable, same audience model as
posts/polls. Recurrence + CalDAV are later slices."""
import uuid
from datetime import datetime, timedelta, timezone

from quart import Blueprint, jsonify, request
from sqlalchemy import func, select

from roundtable.auth.guards import require_auth
from roundtable.auth.sessions import current_user_id
from roundtable.events.recurrence import add_exdate, build_recurrence, expand
from roundtable.models import async_session
from roundtable.models.event import Event, EventRsvp
from roundtable.models.group import Group, GroupMember
from roundtable.users.loaders import load_users_by_ids

events_bp = Blueprint("events", __name__, url_prefix="/api/events")

TITLE_MAX = 140
LIST_LIMIT = 250
# When no upper bound is given, how far ahead to expand recurring series.
DEFAULT_HORIZON = timedelta(days=365)


def _recurrence_from_payload(payload) -> str | None:
    """Build a stored recurrence string from the compose UI's repeat_* fields."""
    until = _parse_dt(payload.get("repeat_until"))
    if until is False:
        until = None
    return build_recurrence(
        payload.get("repeat_freq"),
        payload.get("repeat_interval") or 1,
        until,
        payload.get("repeat_count"),
    )


def _occurrence_dict(event: Event, occ_start: datetime, counts, my_response) -> dict:
    """Serialize one (possibly virtual) occurrence of an event. For a recurring
    series the start/end are shifted to ``occ_start`` and ``occurrence_start`` is
    set so the client can key + link to the specific date."""
    d = event.to_dict(rsvp_counts=counts, my_response=my_response)
    if event.recurrence:
        duration = (event.ends_at - event.starts_at) if event.ends_at else None
        d["starts_at"] = occ_start.isoformat()
        d["ends_at"] = (occ_start + duration).isoformat() if duration else None
        d["occurrence_start"] = occ_start.isoformat()
    return d


def _parse_dt(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return False  # sentinel: present but invalid


def _utc_date_floor(dt: datetime) -> datetime:
    """Midnight UTC of dt's UTC date.

    All-day events denote a timezone-free calendar date, so we pin them to UTC
    midnight regardless of what time the client sent. Read back as a UTC date
    they render on the intended day in any viewer's timezone (a naive datetime is
    assumed already-UTC rather than shifted through the server's local zone)."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)


async def _membership(db, group_id, user_id):
    return await db.scalar(
        select(GroupMember).where(GroupMember.group_id == group_id, GroupMember.user_id == user_id)
    )


async def _can_view(db, event: Event, user_id) -> bool:
    if event.group_id is None:
        return True
    group = await db.get(Group, event.group_id)
    if group is None:
        return False
    if group.visibility == "public":
        return True
    return await _membership(db, event.group_id, user_id) is not None


async def _can_participate(db, event: Event, user_id) -> bool:
    if event.group_id is None:
        return True
    return await _membership(db, event.group_id, user_id) is not None


async def _can_manage(db, event: Event, user_id) -> bool:
    if str(event.created_by) == str(user_id):
        return True
    if event.group_id is not None:
        m = await _membership(db, event.group_id, user_id)
        return m is not None and m.role == "owner"
    return False


async def _rsvp_counts(db, event_ids) -> dict:
    """{event_id: {going, maybe, declined}}."""
    out = {eid: {"going": 0, "maybe": 0, "declined": 0} for eid in event_ids}
    if not event_ids:
        return out
    rows = await db.execute(
        select(EventRsvp.event_id, EventRsvp.response, func.count(EventRsvp.id))
        .where(EventRsvp.event_id.in_(event_ids))
        .group_by(EventRsvp.event_id, EventRsvp.response)
    )
    for eid, response, n in rows.all():
        out[eid][response] = n
    return out


@events_bp.route("", methods=["POST"])
@require_auth
async def create_event():
    user_id = current_user_id()
    payload = await request.get_json(silent=True) or {}
    title = (payload.get("title") or "").strip()
    if not title or len(title) > TITLE_MAX:
        return jsonify({"error": "invalid_title"}), 400
    starts_at = _parse_dt(payload.get("starts_at"))
    if not starts_at:
        return jsonify({"error": "invalid_start"}), 400
    ends_at = _parse_dt(payload.get("ends_at"))
    if ends_at is False:
        return jsonify({"error": "invalid_end"}), 400
    all_day = bool(payload.get("all_day"))
    if all_day:
        # Pin to the UTC date so the day can't drift across timezones.
        starts_at = _utc_date_floor(starts_at)
        ends_at = _utc_date_floor(ends_at) if ends_at else None
    group_id = None
    if payload.get("group_id"):
        try:
            group_id = uuid.UUID(str(payload["group_id"]))
        except (ValueError, TypeError):
            return jsonify({"error": "invalid_group"}), 400

    async with async_session() as db:
        if group_id is not None and await _membership(db, group_id, user_id) is None:
            return jsonify({"error": "not_a_group_member"}), 403
        event = Event(
            title=title,
            description=(payload.get("description") or "").strip() or None,
            location=(payload.get("location") or "").strip() or None,
            starts_at=starts_at,
            ends_at=ends_at or None,
            all_day=all_day,
            recurrence=_recurrence_from_payload(payload),
            group_id=group_id,
            created_by=user_id,
        )
        db.add(event)
        await db.commit()
        await db.refresh(event)
        out = event.to_dict()
    return jsonify(out), 201


@events_bp.route("", methods=["GET"])
@require_auth
async def list_events():
    """Upcoming events — community (default) or a group's (?group=<id>), within an
    optional [from, to] window (defaults to now → unbounded)."""
    user_id = current_user_id()
    group_param = request.args.get("group")
    frm = _parse_dt(request.args.get("from")) or datetime.now(timezone.utc)
    to = _parse_dt(request.args.get("to")) or None
    horizon = to or (frm + DEFAULT_HORIZON)

    async with async_session() as db:
        if group_param:
            try:
                gid = uuid.UUID(group_param)
            except (ValueError, TypeError):
                return jsonify({"error": "invalid_group"}), 400
            group = await db.get(Group, gid)
            if group is None:
                return jsonify({"error": "not_found"}), 404
            if group.visibility != "public" and await _membership(db, gid, user_id) is None:
                return jsonify({"error": "forbidden"}), 403
            scope = Event.group_id == gid
        else:
            scope = Event.group_id.is_(None)

        # One-off events inside the window…
        one_off = select(Event).where(scope, Event.recurrence.is_(None), Event.starts_at >= frm)
        if to:
            one_off = one_off.where(Event.starts_at <= to)
        one_off_rows = (
            await db.execute(one_off.order_by(Event.starts_at.asc()).limit(LIST_LIMIT))
        ).scalars().all()
        # …plus recurring series whose first instance is on/before the horizon
        # (their later occurrences may still land in the window).
        rec_rows = (
            await db.execute(
                select(Event)
                .where(scope, Event.recurrence.isnot(None), Event.starts_at <= horizon)
                .limit(LIST_LIMIT)
            )
        ).scalars().all()

        parent_ids = [e.id for e in one_off_rows] + [e.id for e in rec_rows]
        counts = await _rsvp_counts(db, parent_ids)
        mine = {
            eid: resp
            for eid, resp in (
                await db.execute(
                    select(EventRsvp.event_id, EventRsvp.response).where(
                        EventRsvp.event_id.in_(parent_ids), EventRsvp.user_id == user_id
                    )
                )
            ).all()
        } if parent_ids else {}

        items = [
            _occurrence_dict(e, e.starts_at, counts.get(e.id), mine.get(e.id)) for e in one_off_rows
        ]
        for e in rec_rows:
            for occ in expand(e.starts_at, e.recurrence, frm, horizon):
                items.append(_occurrence_dict(e, occ, counts.get(e.id), mine.get(e.id)))
        items.sort(key=lambda d: d["starts_at"])
        items = items[:LIST_LIMIT]
    return jsonify({"items": items}), 200


@events_bp.route("/<uuid:event_id>", methods=["GET"])
@require_auth
async def get_event(event_id):
    user_id = current_user_id()
    async with async_session() as db:
        event = await db.get(Event, event_id)
        if event is None:
            return jsonify({"error": "not_found"}), 404
        if not await _can_view(db, event, user_id):
            return jsonify({"error": "forbidden"}), 403
        rows = (
            await db.execute(select(EventRsvp).where(EventRsvp.event_id == event_id))
        ).scalars().all()
        users = await load_users_by_ids(db, [r.user_id for r in rows])
        buckets: dict = {"going": [], "maybe": [], "declined": []}
        counts = {"going": 0, "maybe": 0, "declined": 0}
        my_response = None
        for r in rows:
            counts[r.response] += 1
            if r.user_id in users:
                buckets[r.response].append(users[r.user_id].to_public_dict())
            if str(r.user_id) == str(user_id):
                my_response = r.response
        out = event.to_dict(rsvp_counts=counts, my_response=my_response)
        out["attendees"] = buckets
        out["can_manage"] = await _can_manage(db, event, user_id)
        out["can_participate"] = await _can_participate(db, event, user_id)
    return jsonify(out), 200


@events_bp.route("/<uuid:event_id>", methods=["PATCH"])
@require_auth
async def update_event(event_id):
    user_id = current_user_id()
    payload = await request.get_json(silent=True) or {}
    async with async_session() as db:
        event = await db.get(Event, event_id)
        if event is None:
            return jsonify({"error": "not_found"}), 404
        if not await _can_manage(db, event, user_id):
            return jsonify({"error": "forbidden"}), 403
        if "title" in payload:
            title = (payload.get("title") or "").strip()
            if not title or len(title) > TITLE_MAX:
                return jsonify({"error": "invalid_title"}), 400
            event.title = title
        if "description" in payload:
            event.description = (payload.get("description") or "").strip() or None
        if "location" in payload:
            event.location = (payload.get("location") or "").strip() or None
        if "starts_at" in payload:
            s = _parse_dt(payload.get("starts_at"))
            if not s:
                return jsonify({"error": "invalid_start"}), 400
            event.starts_at = s
        if "ends_at" in payload:
            e = _parse_dt(payload.get("ends_at"))
            if e is False:
                return jsonify({"error": "invalid_end"}), 400
            event.ends_at = e or None
        if "all_day" in payload:
            event.all_day = bool(payload["all_day"])
        # Whatever combination of all_day / starts_at / ends_at was provided, an
        # all-day event's bounds are pinned to their UTC date.
        if event.all_day:
            event.starts_at = _utc_date_floor(event.starts_at)
            event.ends_at = _utc_date_floor(event.ends_at) if event.ends_at else None
        # Editing the repeat rule rebuilds it fresh (dropping any prior EXDATEs).
        # A falsy repeat_freq clears recurrence, making the event one-off.
        if "repeat_freq" in payload:
            event.recurrence = _recurrence_from_payload(payload)
        await db.commit()
        await db.refresh(event)
        counts = await _rsvp_counts(db, [event.id])
        out = event.to_dict(rsvp_counts=counts.get(event.id))
    return jsonify(out), 200


@events_bp.route("/<uuid:event_id>/skip", methods=["POST"])
@require_auth
async def skip_occurrence(event_id):
    """Cancel a single occurrence of a recurring series (append an EXDATE)."""
    user_id = current_user_id()
    payload = await request.get_json(silent=True) or {}
    occ = _parse_dt(payload.get("occurrence_start"))
    if not occ:
        return jsonify({"error": "invalid_occurrence"}), 400
    async with async_session() as db:
        event = await db.get(Event, event_id)
        if event is None:
            return jsonify({"error": "not_found"}), 404
        if not event.recurrence:
            return jsonify({"error": "not_recurring"}), 400
        if not await _can_manage(db, event, user_id):
            return jsonify({"error": "forbidden"}), 403
        event.recurrence = add_exdate(event.recurrence, occ)
        await db.commit()
    return jsonify({"status": "skipped"}), 200


@events_bp.route("/<uuid:event_id>", methods=["DELETE"])
@require_auth
async def delete_event(event_id):
    user_id = current_user_id()
    async with async_session() as db:
        event = await db.get(Event, event_id)
        if event is None:
            return jsonify({"error": "not_found"}), 404
        if not await _can_manage(db, event, user_id):
            return jsonify({"error": "forbidden"}), 403
        await db.delete(event)
        await db.commit()
    return jsonify({"status": "deleted"}), 200


@events_bp.route("/<uuid:event_id>/rsvp", methods=["PUT"])
@require_auth
async def set_rsvp(event_id):
    user_id = current_user_id()
    payload = await request.get_json(silent=True) or {}
    response = payload.get("response")
    if response not in ("going", "maybe", "declined"):
        return jsonify({"error": "invalid_response"}), 400
    async with async_session() as db:
        event = await db.get(Event, event_id)
        if event is None:
            return jsonify({"error": "not_found"}), 404
        if not await _can_participate(db, event, user_id):
            return jsonify({"error": "forbidden"}), 403
        existing = await db.scalar(
            select(EventRsvp).where(EventRsvp.event_id == event_id, EventRsvp.user_id == user_id)
        )
        if existing is None:
            db.add(EventRsvp(event_id=event_id, user_id=user_id, response=response))
        else:
            existing.response = response
        await db.commit()
    return jsonify({"response": response}), 200


@events_bp.route("/<uuid:event_id>/rsvp", methods=["DELETE"])
@require_auth
async def clear_rsvp(event_id):
    user_id = current_user_id()
    async with async_session() as db:
        existing = await db.scalar(
            select(EventRsvp).where(EventRsvp.event_id == event_id, EventRsvp.user_id == user_id)
        )
        if existing is not None:
            await db.delete(existing)
            await db.commit()
    return jsonify({"status": "cleared"}), 200
