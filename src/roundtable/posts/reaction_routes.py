import uuid
from datetime import datetime, timezone

from quart import Blueprint, jsonify, request
from sqlalchemy import select

from roundtable.auth.sessions import current_user_id
from roundtable.auth.guards import require_auth
from roundtable.blocks.service import blocked_ids
from roundtable.chat.realtime import frame_or_refresh, publish, publish_room
from roundtable.chat import viewing
from roundtable.invites.service import get_settings
from roundtable.models import async_session
from roundtable.models.chat import Message, RoomMember
from roundtable.models.group import GroupMember
from roundtable.models.post import Post
from roundtable.models.reaction import Reaction
from roundtable.models.user import User
from roundtable.notifications.emit import notify
from roundtable.notifications.levels import should_notify
from roundtable.notifications.push import schedule_push
from roundtable.posts.aggregate import reaction_summaries
from roundtable.posts.audience import can_react_to
from roundtable.posts.gold_stars import GOLD_STAR, allowance
from roundtable.users.loaders import load_users_by_ids

reactions_bp = Blueprint("reactions", __name__, url_prefix="/api/reactions")

# Messages were in the schema's check constraint and in every read path from the
# start — chat's routes load reaction_summaries(target_type="message") and the
# promoted card's anchor carries its own — but this list never grew past posts,
# so every react in a channel or on a promoted card 400'd and the client's
# silent catch turned it into a button that did nothing.
VALID_TARGETS = ("post", "message")
_TARGET_MODELS = {"post": Post, "message": Message}
# Multi-codepoint emoji (ZWJ sequences, skin-tone modifiers) run long; cap
# generously but bound it. Closed community, so we don't strictly validate that
# the string IS an emoji.
MAX_EMOJI_LEN = 32


@reactions_bp.route("/reactors", methods=["GET"])
@require_auth
async def reactors():
    """Who put a given emoji on a given thing, oldest first.

    Its own request rather than a `users` list on every reaction summary: a room
    page carries fifty messages, and names nobody asked to see would be paid for
    on every load of every timeline in the app. This is asked once, when a
    reader points at the chip and wants to know.

    Oldest first because the first person to react is the interesting one — they
    are who the rest agreed with.

    Blocked members are dropped here for the same reason `reaction_summaries`
    drops them from the COUNT: somebody the viewer has stopped hearing from must
    not be able to keep appearing under their words.
    """
    user_id = current_user_id()
    target_type = request.args.get("target_type")
    emoji = (request.args.get("emoji") or "").strip()
    if target_type not in VALID_TARGETS or not emoji:
        return jsonify({"error": "invalid_request"}), 400
    try:
        target_id = uuid.UUID(str(request.args.get("target_id")))
    except (ValueError, AttributeError, TypeError):
        return jsonify({"error": "invalid_target_id"}), 400

    async with async_session() as db:
        target = await db.get(_TARGET_MODELS[target_type], target_id)
        if target is None or target.deleted_at is not None:
            return jsonify({"error": "not_found"}), 404
        # The same standing reacting needs. Names are more than a count, so a
        # weaker check here would leak who is in a private room to anyone
        # holding a message id.
        if not await can_react_to(db, target_type, target, user_id):
            return jsonify({"error": "not_found"}), 404
        hidden = await blocked_ids(db, user_id)
        rows = (
            await db.execute(
                select(Reaction.user_id)
                .where(
                    Reaction.target_type == target_type,
                    Reaction.target_id == target_id,
                    Reaction.emoji == emoji,
                )
                .order_by(Reaction.created_at)
            )
        ).scalars().all()
        wanted = [uid for uid in rows if uid not in hidden]
        people = await load_users_by_ids(db, wanted)
    return jsonify({
        "emoji": emoji,
        # Ordered by the query, so rebuild the list rather than reading the map
        # out — a dict lookup per id keeps first-reacted first.
        "users": [people[uid].to_public_dict() for uid in wanted if uid in people],
    }), 200


@reactions_bp.route("/gold-stars", methods=["GET"])
@require_auth
async def gold_stars():
    """Your gold-star hand: whether stars are on, how many you have left this
    week, and when the next one comes back. Asked when the star button is
    drawn, so the cap is on screen before anyone runs into it."""
    user_id = current_user_id()
    async with async_session() as db:
        settings = await get_settings(db)
        return jsonify(await allowance(db, user_id, settings)), 200


@reactions_bp.route("", methods=["POST"])
@require_auth
async def toggle():
    user_id = current_user_id()

    payload = await request.get_json(silent=True) or {}
    target_type = payload.get("target_type")
    emoji = (payload.get("emoji") or "").strip()
    if target_type not in VALID_TARGETS:
        return jsonify({"error": "invalid_target_type"}), 400
    if not emoji or len(emoji) > MAX_EMOJI_LEN:
        return jsonify({"error": "invalid_emoji"}), 400
    try:
        target_id = uuid.UUID(str(payload.get("target_id")))
    except (ValueError, AttributeError, TypeError):
        return jsonify({"error": "invalid_target_id"}), 400

    async with async_session() as db:
        target = await db.get(_TARGET_MODELS[target_type], target_id)
        if target is None or target.deleted_at is not None:
            return jsonify({"error": "not_found"}), 404
        # Existence was the whole check. Reacting is a write onto something
        # everyone in that audience then sees, so it needs the standing to READ
        # it — otherwise anyone holding an id could put an emoji on a private
        # group's post or on a message in a room they aren't in.
        if not await can_react_to(db, target_type, target, user_id):
            return jsonify({"error": "not_found"}), 404

        star = emoji == GOLD_STAR
        settings = await get_settings(db) if star else None
        if star and not settings.gold_stars_enabled:
            return jsonify({"error": "gold_stars_off"}), 403
        # A definition, not policing: a star you give yourself says nothing.
        if star and str(getattr(target, "author_id", None)) == str(user_id):
            return jsonify({"error": "gold_star_own"}), 400

        existing = (
            await db.execute(
                select(Reaction).where(
                    Reaction.target_type == target_type,
                    Reaction.target_id == target_id,
                    Reaction.user_id == user_id,
                    Reaction.emoji == emoji,
                )
            )
        ).scalar_one_or_none()

        # Toggle. Reactions never bump last_activity_at (spec).
        if existing is not None:
            await db.delete(existing)
            reacted = False
        else:
            if star:
                hand = await allowance(db, user_id, settings)
                if hand["left"] <= 0:
                    # 429, not 400: nothing is wrong with the request, there
                    # is just none left — and the body says when there will be.
                    return jsonify({"error": "gold_stars_spent", "gold_stars": hand}), 429
            db.add(Reaction(target_type=target_type, target_id=target_id, user_id=user_id, emoji=emoji))
            reacted = True

        # Counted before the commit: the SELECT autoflushes the pending row, so
        # this sees the toggle, and publish_* only ships once the commit lands.
        summary = (await reaction_summaries(db, [target_id], user_id, target_type=target_type)).get(target_id, [])
        await _announce(db, target_type, target, target_id, emoji, user_id, reacted, summary)
        push = await _notify_author(db, target_type, target, target_id, emoji, user_id) if reacted else None
        # The hand after this toggle, so the button can repaint without asking.
        hand = await allowance(db, user_id, settings) if star else None
        await db.commit()
    # After the commit, per schedule_push's contract: a phone woken for a row
    # that then failed to write is the one order these can't go in.
    if push is not None:
        schedule_push([push[0]], push[1], "", push[2])
    body = {"target_type": target_type, "target_id": str(target_id), "reacted": reacted, "reactions": summary}
    if hand is not None:
        body["gold_stars"] = hand
    return jsonify(body), 200


async def _notify_author(db, target_type, target, target_id, emoji, user_id):
    """Tell the writer somebody reacted — unless they were watching it happen.

    Returns the push to send after the commit, or None for no push. Only on the
    REACT: taking an emoji back is not an event anybody needs announced, and a
    notification that appears and vanishes is worse than one that never came.

    Three reasons this stays quiet:

    * **Your own emoji.** Reacting to yourself is allowed and notifying yourself
      about it is not.
    * **A room set to `none`.** That level promises nothing, and an emoji is not
      the exception to it. `all` and `mentions` both notify: a reaction on YOUR
      message is aimed at you the way a DM is, so gating it on mentions would
      make the common setting the silent one.
    * **You were looking.** The notification is still written, but already read
      — see chat/viewing.py. A bell that lights for something you just watched
      arrive is an interruption with nothing to tell you.
    """
    author_id = getattr(target, "author_id", None)
    if author_id is None or str(author_id) == str(user_id):
        return None
    read_at = None
    if target_type == "message":
        level = await db.scalar(
            select(RoomMember.notify_level).where(
                RoomMember.room_id == target.room_id, RoomMember.user_id == author_id
            )
        )
        # A reaction is addressed to the author the way a DM is, so `is_mention`
        # rather than a fourth level nobody asked for.
        if level is not None and not should_notify(level, is_mention=True, is_dm=False):
            return None
        if viewing.is_viewing(str(author_id), str(target.room_id)):
            read_at = datetime.now(timezone.utc)
    star = emoji == GOLD_STAR
    await notify(
        db, author_id, kind="gold_star" if star else "reaction", source_type=target_type,
        source_id=target_id, actor_id=user_id, read_at=read_at,
    )
    if read_at is not None:
        return None
    actor = await db.get(User, user_id)
    where = f"/rooms/{target.room_id}?m={target_id}" if target_type == "message" else f"/posts/{target_id}"
    said = f"gave you a gold star {GOLD_STAR}" if star else f"reacted {emoji}"
    return (str(author_id), f"{actor.display_name} {said}", where)


async def _announce(db, target_type, target, target_id, emoji, user_id, reacted, summary) -> None:
    """Tell everyone else's screen, without telling them they reacted.

    `you` is per viewer and a frame is one payload for every recipient, so
    shipping the summary as-is would light the button up for the whole room.
    The frame carries counts only, plus who toggled what — each client decides
    its own `you` from that (and a second tab of the ACTOR gets it right too,
    which a bare "somebody reacted" nudge could not).
    """
    event = {
        "type": "reaction",
        "target_type": target_type,
        "target_id": str(target_id),
        "emoji": emoji,
        "user_id": str(user_id),
        "reacted": reacted,
        "reactions": [{"emoji": r["emoji"], "count": r["count"]} for r in summary],
    }
    if target_type == "message":
        # The room, which is the audience that has the message on screen. A
        # promoted card shows the same anchor to people outside the room; they
        # pick the change up on their next load rather than growing a
        # per-promotion fanout for an emoji.
        event["room_id"] = str(target.room_id)
        # frame_or_refresh for the same reason every other room frame uses it:
        # a message wearing enough distinct emoji would overflow NOTIFY's cap,
        # and a refetch nudge repaints correctly where a dropped frame wouldn't.
        await publish_room(db, target.room_id, frame_or_refresh(target.room_id, event))
        return
    if target.group_id is None:
        await publish(db, ["*"], event)
        return
    # A group's post reaches that group — the same audience readable_by grants,
    # resolved to ids here because publish() addresses users.
    members = (
        await db.execute(select(GroupMember.user_id).where(GroupMember.group_id == target.group_id))
    ).scalars().all()
    await publish(db, [str(m) for m in members], event)
