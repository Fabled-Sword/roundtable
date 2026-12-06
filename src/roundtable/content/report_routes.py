"""Member-facing content reporting. A report flags one of the four content types
for moderators, who triage it from the admin Reports queue."""
import uuid

from quart import Blueprint, jsonify, request
from sqlalchemy import select

from roundtable.auth.capabilities import moderator_ids
from roundtable.auth.sessions import current_user_id
from roundtable.auth.guards import require_auth
from roundtable.models import async_session
from roundtable.models.chat import Message
from roundtable.models.community_rule import CommunityRule
from roundtable.notifications.emit import notify_many
from roundtable.models.post import Post
from roundtable.models.report import REPORT_CATEGORIES, Report
from roundtable.notifications.push import schedule_push

reports_bp = Blueprint("reports", __name__, url_prefix="/api/reports")

_TARGET_MODELS = {"post": Post, "message": Message}
NOTE_MAX = 1000


@reports_bp.route("", methods=["POST"])
@require_auth
async def create_report():
    user_id = current_user_id()
    payload = await request.get_json(silent=True) or {}
    model = _TARGET_MODELS.get(payload.get("target_type"))
    if model is None:
        return jsonify({"error": "invalid_target_type"}), 400
    target_type = payload["target_type"]
    try:
        target_id = uuid.UUID(str(payload.get("target_id")))
    except (ValueError, TypeError):
        return jsonify({"error": "invalid_target_id"}), 400
    category = payload.get("category")
    if category not in REPORT_CATEGORIES:
        return jsonify({"error": "invalid_category"}), 400
    note = (payload.get("note") or "").strip() or None
    if note and len(note) > NOTE_MAX:
        return jsonify({"error": "note_too_long"}), 413
    # Optionally cite a community rule the content breaks.
    rule_id = None
    if payload.get("rule_id"):
        try:
            rule_id = uuid.UUID(str(payload["rule_id"]))
        except (ValueError, TypeError):
            return jsonify({"error": "invalid_rule_id"}), 400

    async with async_session() as db:
        target = await db.get(model, target_id)
        if target is None or target.deleted_at is not None:
            return jsonify({"error": "not_found"}), 404
        if str(target.author_id) == str(user_id):
            return jsonify({"error": "cannot_report_own"}), 400
        if rule_id is not None and await db.get(CommunityRule, rule_id) is None:
            return jsonify({"error": "rule_not_found"}), 404
        # One open report per (reporter, target) — re-filing returns the existing one.
        existing = await db.scalar(
            select(Report)
            .where(
                Report.target_type == target_type,
                Report.target_id == target_id,
                Report.reporter_id == user_id,
                Report.status == "open",
            )
            .limit(1)
        )
        if existing is not None:
            return jsonify(existing.to_dict()), 200

        report = Report(
            target_type=target_type,
            target_id=target_id,
            reporter_id=user_id,
            category=category,
            note=note,
            rule_id=rule_id,
        )
        db.add(report)
        await db.flush()
        recipients = [m for m in await moderator_ids(db) if str(m) != str(user_id)]
        await notify_many(db, recipients, kind="report", source_type="report",
                          source_id=report.id, actor_id=user_id)
        await db.commit()
        await db.refresh(report)
        result = report.to_dict()
    schedule_push([str(m) for m in recipients], "Content reported", "", "/admin?tab=reports")
    return jsonify(result), 201


@reports_bp.route("/mine", methods=["GET"])
@require_auth
async def my_report():
    """The open report this member has already filed against one target, if any.

    Asked on demand rather than carried on every serialized message: being the
    reporter of something is a rare state, and paying a join on every transcript
    fetch to render it for almost nobody is the wrong trade. The person menu
    calls this as it opens, which is the only place the answer is needed.

    Scoped to the caller's own reports — one member cannot learn whether another
    reported something.
    """
    target_type = request.args.get("target_type")
    if target_type not in _TARGET_MODELS:
        return jsonify({"error": "invalid_target_type"}), 400
    try:
        target_id = uuid.UUID(str(request.args.get("target_id")))
    except (ValueError, TypeError):
        return jsonify({"error": "invalid_target_id"}), 400
    async with async_session() as db:
        report = await db.scalar(
            select(Report)
            .where(
                Report.target_type == target_type,
                Report.target_id == target_id,
                Report.reporter_id == current_user_id(),
                Report.status == "open",
            )
            .limit(1)
        )
    return jsonify({"report": report.to_dict() if report else None}), 200


@reports_bp.route("/<uuid:report_id>", methods=["DELETE"])
@require_auth
async def withdraw_report(report_id):
    """Take back a report you filed.

    Withdrawal is the reporter's act, so it is gated on being the reporter — not
    on any moderation capability — and only while the report is still open. Once
    a moderator has resolved or dismissed it, the record of that judgment is not
    the reporter's to erase, and 409 says so rather than pretending to comply.
    """
    async with async_session() as db:
        report = await db.get(Report, report_id)
        if report is None or str(report.reporter_id) != str(current_user_id()):
            # Not-yours reads as not-found: whether a report exists is not
            # something a non-reporter gets to learn.
            return jsonify({"error": "not_found"}), 404
        if report.status != "open":
            return jsonify({"error": "already_reviewed"}), 409
        report.status = "withdrawn"
        await db.commit()
        await db.refresh(report)
        return jsonify(report.to_dict()), 200
