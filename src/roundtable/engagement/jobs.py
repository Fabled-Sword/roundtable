"""Engagement recompute job + its per-worker scheduler.

Every ~3h one worker (Postgres advisory lock) recomputes, from full history:
- each member's hidden decaying **pulse** (+ its 0..1 normalized form), their
  cumulative monotonic **standing** → level, and activity **streaks**;
- each post's **resonance** (`content_scores.hot_score`) — pulse-weighted,
  decaying — which is what later surfaces the "Resonating" strip and the recap;
- each **chat burst** (`engagement/bursts.py`): the lively stretches of
  conversation nobody has promoted yet, scored on the same resonance currency
  but a much faster clock, which is what feeds the catch-up view and in-room
  auto-nomination;
- **taste** credit for the earliest engagers of a post that goes on to resonate
  (the surviving piece of the dropped "Rising" sort), one-time per post;
- any newly-earned built-in **badges**, with an `achievement` notification.

Scale is a small community, so it loads the engagement rows and computes in
Python rather than with heavy windowed SQL — simplest thing that's correct.
"""
import asyncio
import logging
import uuid
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from roundtable.engagement import badges as badge_rules
from roundtable.engagement import bursts as burst_pass
from roundtable.engagement import scoring
from roundtable.engagement.config import load_engagement_config
from roundtable.engagement.upsert import upsert_member_stats
from roundtable.invites.service import get_settings
from roundtable.jobs.sweeps import run_and_record
from roundtable.models import async_session
from roundtable.models.badge import Badge
from roundtable.models.scheduled_run import ENGAGEMENT
from roundtable.models.chat import Message
from roundtable.models.content_score import ContentScore
from roundtable.models.member_stats import MemberStats
from roundtable.notifications.emit import notify
from roundtable.models.post import Post
from roundtable.models.post_promotion import PostPromotion, PromotedMessage
from roundtable.models.reaction import Reaction
from roundtable.models.user import User
from roundtable.models.user_badge import UserBadge
from roundtable.notifications.push import schedule_push
from roundtable.posts.gold_stars import GOLD_STAR

logger = logging.getLogger("roundtable.engagement.jobs")

# Distinct from the digest lock (84120319) so the two jobs never block each other.
_LOCK_KEY = 84120320
# How far back the DECAYED passes (pulse, resonance, taste) read events, in
# member half-lives. At 8 half-lives an event contributes <0.4% of a fresh one —
# below anything a strip or level displays — so scanning past it is pure cost.
# This is what keeps the Python fold bounded as the community's history grows;
# the undecayed standing is aggregated in SQL over full history instead (counts
# per user, never the rows).
DECAY_WINDOW_HALFLIVES = 8
# Slow decay → no need to run often; ~3h keeps the strip fresh enough.
RECOMPUTE_INTERVAL_SECONDS = 3 * 60 * 60
_STARTUP_DELAY_SECONDS = 90

_task: asyncio.Task | None = None


def _age_days(now: datetime, ts: datetime) -> float:
    return max(0.0, (now - ts).total_seconds() / 86400.0)


async def run_engagement_once() -> None:
    now = datetime.now(timezone.utc)
    async with async_session() as db:
        got = (await db.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": _LOCK_KEY})).scalar()
        if not got:
            return  # another worker is handling this run
        try:
            cfg = await load_engagement_config(db)
            await _recompute(db, now, cfg)
        finally:
            await db.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": _LOCK_KEY})
            await db.commit()


# A live reply on a post: engagement with that post, like a message it holds.
_on_a_post = (Message.thread_post_id.isnot(None), Message.deleted_at.is_(None))


async def _recompute(db, now: datetime, cfg) -> None:
    # Decayed passes only read the recent window (see DECAY_WINDOW_HALFLIVES):
    # this is what keeps the rows loaded into Python bounded on a box that runs
    # for years. Posts stay unwindowed — they're title-only promotion docs, one
    # row each, and the author map must cover reactions to old posts too.
    cutoff = now - timedelta(days=cfg.member_halflife_days * DECAY_WINDOW_HALFLIVES)
    posts = (
        await db.execute(select(Post.id, Post.author_id, Post.created_at).where(Post.deleted_at.is_(None)))
    ).all()
    # A promotion's discussion is the messages it holds, the same ones its card
    # renders, and the replies people leave on it. Resonance counts each of
    # them still standing.
    convo_range = [Message.deleted_at.is_(None)]
    convo = (
        await db.execute(
            select(PostPromotion.post_id, Message.author_id, Message.created_at)
            .join(PromotedMessage, PromotedMessage.post_id == PostPromotion.post_id)
            .join(Message, Message.id == PromotedMessage.message_id)
            .where(*convo_range, Message.created_at >= cutoff)
        )
    ).all() + (
        await db.execute(
            select(Message.thread_post_id.label("post_id"), Message.author_id, Message.created_at)
            .where(*_on_a_post, Message.created_at >= cutoff)
        )
    ).all()
    reactions = (
        await db.execute(
            select(Reaction.target_type, Reaction.target_id, Reaction.user_id, Reaction.created_at)
            .where(Reaction.created_at >= cutoff)
        )
    ).all()
    post_author = {p.id: p.author_id for p in posts}

    # --- Member axis: pulse (decayed, unweighted) + standing (raw) --------------
    # Streaks are NOT computed here — they're presence-based (engagement/streaks.py,
    # updated on visit). This pass owns standing/pulse/level and leaves streak +
    # taste_points fields alone on upsert.
    received = defaultdict(float)  # decayed resonance landing on a member's content
    given = defaultdict(float)  # decayed credit for engagement a member gives
    # Per-content engagement events, reused for the content pass.
    events_by_post = defaultdict(list)  # post_id -> [(created_at, user_id, is_message)]

    for r in reactions:
        d = scoring.decay(_age_days(now, r.created_at), cfg.member_halflife_days)
        given[r.user_id] += d * cfg.given_credit
        recipient = post_author.get(r.target_id) if r.target_type == "post" else None
        if recipient is not None and recipient != r.user_id:
            received[recipient] += d
            # Resonance is OTHERS engaging — exclude self-reactions (anti-gaming).
            if r.target_type == "post":
                events_by_post[r.target_id].append((r.created_at, r.user_id, False))

    for m in convo:
        d = scoring.decay(_age_days(now, m.created_at), cfg.member_halflife_days)
        given[m.author_id] += d * cfg.given_credit
        recipient = post_author.get(m.post_id)
        if recipient is not None and recipient != m.author_id:
            received[recipient] += d
            # Likewise exclude talking in one's own promoted stretch from its resonance.
            events_by_post[m.post_id].append((m.created_at, m.author_id, True))

    counts = await _track_counts(db, now, convo_range)
    raw = await _standing_raw(db, cfg, convo_range, counts["chat_chars"])
    # Include all-history users, not just windowed ones: a member whose last
    # event has aged out of the window still gets their pulse written down to
    # ~0 (what a scan of all history converges to) rather than freezing at its
    # last computed value. `years_here` covers every member, so everyone gets a
    # row and with it the anniversary track.
    users_seen = set(received) | set(given) | set(raw) | set(counts["years_here"])
    pulse = {u: received.get(u, 0.0) + given.get(u, 0.0) for u in users_seen}
    peak = max(pulse.values(), default=0.0)
    pulse_norm = {u: scoring.normalize(v, peak) for u, v in pulse.items()}

    existing = {
        s.user_id: s for s in (await db.execute(select(MemberStats))).scalars().all()
    }
    levelled_up = []  # (user_id, new level)
    for user_id in users_seen:
        standing_new = raw.get(user_id, 0.0)
        prev = existing.get(user_id)
        final_standing = max(standing_new, prev.standing_score if prev else 0.0)
        new_level = scoring.level_for_standing(final_standing, cfg.level_thresholds, cfg.level_growth)
        # One notification per recompute however many levels were crossed —
        # the first pass after chat started counting lifts most members
        # several levels at once, and "you reached level 9" says it once.
        if new_level > (prev.level if prev else 1):
            levelled_up.append((user_id, new_level))
        # Upsert standing/pulse only — streak fields + taste_points are owned
        # elsewhere (presence / the taste pass) and must not be clobbered.
        await upsert_member_stats(
            db,
            user_id,
            {
                "standing_score": final_standing,
                "level": new_level,
                "pulse_score": pulse.get(user_id, 0.0),
                "pulse_norm": pulse_norm.get(user_id, 0.0),
                **{name: counts[name].get(user_id, 0) for name in _JOB_COUNTERS},
            },
            touch=now,
        )
    # Presence owns `active_days` (one bump per day it sees you); this only
    # raises it to the days you wrote something, so history from before the
    # counter existed still counts. GREATEST in SQL, so a bump landing between
    # the read and this write is never undone.
    for user_id, days in counts["message_days"].items():
        await db.execute(
            text("UPDATE member_stats SET active_days = GREATEST(active_days, :d) WHERE user_id = :u"),
            {"d": days, "u": user_id},
        )
    for user_id, _level in levelled_up:
        await notify(db, user_id, kind="level_up", source_type="level", source_id=user_id)
    await db.commit()
    # After the commit, per schedule_push's contract.
    for user_id, level in levelled_up:
        schedule_push([user_id], "Level up", f"You reached level {level}.", "/profile")

    # --- Content axis: resonance + one-time taste crediting ---------------------
    prior_scores = {
        s.target_id: s
        for s in (await db.execute(select(ContentScore))).scalars().all()
    }
    taste_inc = defaultdict(int)
    for p in posts:
        events = events_by_post.get(p.id, [])
        hot, last_engaged = scoring.hot_from_events(
            events,
            now,
            pulse_norm,
            w_reaction=cfg.weight_reaction,
            w_reply=cfg.weight_reply,
            factor_lo=cfg.engager_factor_min,
            factor_hi=cfg.engager_factor_max,
            hot_halflife_days=cfg.hot_halflife_days,
        )

        prior = prior_scores.get(p.id)
        already_tasted = bool(prior and prior.tasted_done)
        tasted_done = already_tasted
        if not already_tasted and hot >= cfg.hot_taste_min:
            # Credit the earliest distinct engagers (not the author) — they spotted
            # it before it resonated. One-time, guarded by tasted_done.
            seen = set()
            for created_at, user_id, _is_message in sorted(events, key=lambda e: e[0]):
                if user_id == p.author_id or user_id in seen:
                    continue
                seen.add(user_id)
                taste_inc[user_id] += 1
                if len(seen) >= cfg.early_engager_limit:
                    break
            tasted_done = True

        stmt = pg_insert(ContentScore).values(
            target_type="post",
            target_id=p.id,
            hot_score=hot,
            tasted_done=tasted_done,
            last_engaged_at=last_engaged,
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=["target_type", "target_id"],
            set_={"hot_score": hot, "tasted_done": tasted_done, "last_engaged_at": last_engaged, "updated_at": now},
        )
        await db.execute(stmt)

    for user_id, inc in taste_inc.items():
        await db.execute(
            text("UPDATE member_stats SET taste_points = taste_points + :inc WHERE user_id = :uid"),
            {"inc": inc, "uid": user_id},
        )
    await db.commit()

    # Chat axis. Runs after the member pass so bursts can be weighted by the
    # same freshly-computed pulse the post pass used.
    await burst_pass.detect_bursts(db, now, cfg, pulse_norm)

    await _award_badges(db, now, cfg)


# The counters this job owns outright, written whole on every pass.
_JOB_COUNTERS = ("chat_chars", "years_here", "lifted", "reactions_given", "stars_received", "stars_given")


async def _track_counts(db, now: datetime, convo_range) -> dict:
    """Lifetime counters per member behind the badge tracks, from full history.

    Like standing, these are aggregated in SQL — a few hundred rows of counts,
    never the event rows. Returns {counter: {user_id: n}}, plus `message_days`
    (distinct days each member wrote something), which only ever RAISES
    `active_days` (see the caller)."""
    alive = Message.deleted_at.is_(None)
    # Characters as a reader sees them: the stored HTML with its tags
    # stripped, the same measure the old chat-character badges used.
    chars = func.sum(func.char_length(func.regexp_replace(Message.body_html, "<[^>]+>", "", "g")))
    chat_chars = dict(
        (await db.execute(select(Message.author_id, chars).where(alive).group_by(Message.author_id))).all()
    )
    message_days = dict(
        (
            await db.execute(
                select(Message.author_id, func.count(func.distinct(func.date(Message.created_at))))
                .where(alive)
                .group_by(Message.author_id)
            )
        ).all()
    )
    # Promotions holding something you said — the profile's "Lifted", counted.
    # A count of your own, so no reader's visibility applies; a stretch with
    # several of your messages counts once (DISTINCT post).
    lifted = dict(
        (
            await db.execute(
                select(Message.author_id, func.count(func.distinct(PostPromotion.post_id)))
                .select_from(PostPromotion)
                .join(PromotedMessage, PromotedMessage.post_id == PostPromotion.post_id)
            .join(Message, Message.id == PromotedMessage.message_id)
                .join(Post, Post.id == PostPromotion.post_id)
                .where(*convo_range, Post.deleted_at.is_(None))
                .group_by(Message.author_id)
            )
        ).all()
    )
    reactions_given = dict(
        (await db.execute(select(Reaction.user_id, func.count()).group_by(Reaction.user_id))).all()
    )
    # Gold stars are 🌟 reactions (posts/gold_stars.py). Received is counted
    # through whatever the star sits on — a message or a post — to its author.
    star = Reaction.emoji == GOLD_STAR
    stars_given = dict(
        (await db.execute(select(Reaction.user_id, func.count()).where(star).group_by(Reaction.user_id))).all()
    )
    stars_received: dict = defaultdict(int)
    for model, kind in ((Message, "message"), (Post, "post")):
        rows = await db.execute(
            select(model.author_id, func.count())
            .select_from(Reaction)
            .join(model, model.id == Reaction.target_id)
            .where(star, Reaction.target_type == kind, model.deleted_at.is_(None))
            .group_by(model.author_id)
        )
        for author_id, n in rows.all():
            stars_received[author_id] += n
    years_here = {
        uid: _whole_years(joined, now)
        for uid, joined in (await db.execute(select(User.id, User.created_at))).all()
    }
    return {
        "chat_chars": {u: int(n or 0) for u, n in chat_chars.items()},
        "message_days": message_days,
        "lifted": lifted,
        "reactions_given": reactions_given,
        "years_here": years_here,
        "stars_received": dict(stars_received),
        "stars_given": stars_given,
    }


def _whole_years(since: datetime, now: datetime) -> int:
    """Completed years from `since` to `now` — an anniversary is the day itself."""
    years = now.year - since.year
    if (now.month, now.day) < (since.month, since.day):
        years -= 1
    return max(0, years)


async def _standing_raw(db, cfg, convo_range, chat_chars: dict) -> dict:
    """Undecayed standing credit per user, aggregated in SQL over full history.

    Standing is cumulative, so unlike the decayed passes it genuinely needs all
    of history — but only as counts per user (a few hundred rows), never as the
    event rows themselves. Postgres folds millions of rows into that shape far
    more cheaply than Python holding them all, which is what makes this safe on
    retired hardware. Semantics mirror the decayed fold: every reaction and
    every promoted message and every reply on a post earns `given_credit`;
    a reaction on another member's live post, or a message in or reply on
    another member's promotion,
    earns its recipient 1.

    Plus ordinary chat, which only standing counts (the decayed pulse stays
    about engagement with content): one point per `chat_chars_per_point`
    characters of every message still standing. The presence streak writes
    only the streak fields, so without this chat would earn no level at all.
    """
    raw: defaultdict = defaultdict(float)
    given_reactions = (
        await db.execute(select(Reaction.user_id, func.count()).group_by(Reaction.user_id))
    ).all()
    given_msgs = (
        await db.execute(
            select(Message.author_id, func.count())
            .select_from(PostPromotion)
            .join(PromotedMessage, PromotedMessage.post_id == PostPromotion.post_id)
            .join(Message, Message.id == PromotedMessage.message_id)
            .where(*convo_range)
            .group_by(Message.author_id)
        )
    ).all() + (
        await db.execute(
            select(Message.author_id, func.count()).where(*_on_a_post).group_by(Message.author_id)
        )
    ).all()
    recv_reactions = (
        await db.execute(
            select(Post.author_id, func.count())
            .select_from(Reaction)
            .join(Post, Post.id == Reaction.target_id)
            .where(
                Reaction.target_type == "post",
                Post.deleted_at.is_(None),
                Reaction.user_id != Post.author_id,
            )
            .group_by(Post.author_id)
        )
    ).all()
    recv_msgs = (
        await db.execute(
            select(Post.author_id, func.count())
            .select_from(PostPromotion)
            .join(PromotedMessage, PromotedMessage.post_id == PostPromotion.post_id)
            .join(Message, Message.id == PromotedMessage.message_id)
            .join(Post, Post.id == PostPromotion.post_id)
            .where(*convo_range, Post.deleted_at.is_(None), Message.author_id != Post.author_id)
            .group_by(Post.author_id)
        )
    ).all() + (
        await db.execute(
            select(Post.author_id, func.count())
            .select_from(Message)
            .join(Post, Post.id == Message.thread_post_id)
            .where(*_on_a_post, Post.deleted_at.is_(None), Message.author_id != Post.author_id)
            .group_by(Post.author_id)
        )
    ).all()
    for uid, n in given_reactions:
        raw[uid] += n * cfg.given_credit
    for uid, n in given_msgs:
        raw[uid] += n * cfg.given_credit
    for uid, n in recv_reactions:
        raw[uid] += n
    for uid, n in recv_msgs:
        raw[uid] += n

    per_point = max(1.0, cfg.chat_chars_per_point)
    for uid, n in chat_chars.items():
        raw[uid] += n / per_point
    return raw


async def _seed_badge_catalog(db) -> None:
    """Insert any tier row the code catalog has and the table lacks. Never
    updates: an admin's edit to a built-in's name or icon outlives the seed."""
    rows = [{**row, "id": uuid.uuid4()} for row in badge_rules.catalog_rows()]
    if rows:
        await db.execute(pg_insert(Badge).values(rows).on_conflict_do_nothing(index_elements=["key"]))
        await db.commit()


async def _award_badges(db, now: datetime, cfg) -> None:
    await _seed_badge_catalog(db)
    auto = {b.key: b for b in (await db.execute(select(Badge).where(Badge.is_auto.is_(True)))).scalars().all()}
    if not auto:
        return
    held = {
        (ub.user_id, ub.badge_id)
        for ub in (await db.execute(select(UserBadge.user_id, UserBadge.badge_id))).all()
    }
    stats = (await db.execute(select(MemberStats))).scalars().all()
    features = badge_rules.site_features(await get_settings(db))

    awarded = []  # (user_id, badge) — the highest new tier per track
    for s in stats:
        for track_key, reached in badge_rules.earned_tiers(s, cfg, features).items():
            track = badge_rules.TRACKS_BY_KEY[track_key]
            # Every rung up to the one reached, so a member who jumps three
            # tiers in one pass holds all three — pins and the admin view
            # treat each tier as the badge it is.
            new = []
            for n in range(1, reached + 1):
                badge = auto.get(track.tier_key(n))
                if badge is None or (s.user_id, badge.id) in held:
                    continue
                db.add(UserBadge(user_id=s.user_id, badge_id=badge.id, awarded_by_id=None))
                new.append(badge)
            if new:
                # One notification per track, naming the top of what was
                # climbed — "you earned Novel", not four lines for each rung.
                top = new[-1]
                await notify(db, s.user_id, kind="achievement", source_type="badge", source_id=top.id)
                awarded.append((s.user_id, top))
    if awarded:
        await db.commit()
        for user_id, badge in awarded:
            schedule_push(
                [user_id], "Badge earned", f"You earned the {badge.name} badge.", "/me"
            )


async def _interval_seconds() -> int:
    """The admin-tunable recompute cadence (defaults on any error)."""
    try:
        async with async_session() as db:
            cfg = await load_engagement_config(db)
        return max(60, cfg.recompute_interval_minutes * 60)
    except Exception:  # pragma: no cover - fall back to the default cadence
        return RECOMPUTE_INTERVAL_SECONDS


async def _scheduler() -> None:
    await asyncio.sleep(_STARTUP_DELAY_SECONDS)
    while True:
        # Read BEFORE the run, and reused for both the record and the sleep, so
        # the cadence this reports is the one it then actually waits — reading it
        # twice could file a run under one interval and sleep for another.
        every = await _interval_seconds()
        # Swallowed to keep the loop alive, and written down, so a recompute
        # that keeps failing does not look like one with nothing to do. Unlike
        # its two nightly siblings this
        # interval is an admin setting, which is why it is passed rather than
        # assumed — a shared threshold would call a 15-minute sweep healthy two
        # days after it stopped.
        await run_and_record(ENGAGEMENT, run_engagement_once, every_seconds=every)
        # Re-read each loop so an admin interval change applies without a restart.
        await asyncio.sleep(every)


async def start_scheduler() -> None:
    global _task
    _task = asyncio.create_task(_scheduler())


async def stop_scheduler() -> None:
    global _task
    if _task is not None:
        _task.cancel()
        _task = None
