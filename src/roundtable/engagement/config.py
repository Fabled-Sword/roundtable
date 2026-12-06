"""Admin-tunable engagement knobs.

The numbers that drive the engine — half-lives, weights, the level curve — live in
`site_settings.engagement_config` (JSONB, null = defaults) so an operator can tune
them in the admin UI without a redeploy. `scoring.py` keeps the same values as its
function defaults (so the pure-math layer stays standalone + testable); this module
is the DB-backed source the job actually feeds in at runtime.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

from roundtable.conversations import session as sess
from roundtable.engagement import missed as missed_math
from roundtable.engagement import scoring

# Canonical defaults — mirror the constants in scoring.py, conversations/session.py
# and missed.py (each of those stays standalone + testable with its own values;
# this module is the DB-backed source the job feeds in at runtime).
DEFAULTS: dict = {
    "hot_halflife_days": scoring.HOT_HALFLIFE_DAYS,
    "member_halflife_days": scoring.MEMBER_HALFLIFE_DAYS,
    "weight_reaction": scoring.WEIGHT_REACTION,
    "weight_reply": scoring.WEIGHT_REPLY,
    "given_credit": scoring.ENGAGEMENT_GIVEN_CREDIT,
    "engager_factor_min": scoring.ENGAGER_FACTOR_MIN,
    "engager_factor_max": scoring.ENGAGER_FACTOR_MAX,
    "hot_taste_min": scoring.HOT_TASTE_MIN,
    "early_engager_limit": scoring.EARLY_ENGAGER_LIMIT,
    "taste_threshold": scoring.TASTE_THRESHOLD,
    "recompute_interval_minutes": 180,
    # How long a closed poll's answer stays pinned to its channel before the pin
    # lapses on its own. The point of the window is that people who never opened
    # the poll still see what it decided; past that it's just clutter, so it
    # lets go without anyone tidying up.
    "poll_results_window_hours": 24.0,
    "level_thresholds": list(scoring.LEVEL_THRESHOLDS),
    # Past the last listed threshold, each level costs this × the one before.
    "level_growth": scoring.LEVEL_GROWTH,
    # Ordinary chat's rate into standing: one point per this many characters.
    "chat_chars_per_point": scoring.CHAT_CHARS_PER_POINT,
    # --- Chat bursts -------------------------------------------------------
    # Resonance fades on a per-content-type clock. A pebble is still worth
    # seeing a month on; a chat burst is stale by the next evening, so it gets
    # HOURS rather than days. Same currency, different temperature.
    "burst_halflife_hours": 24.0,
    # How lively a stretch has to be before it earns a row at all. At the
    # default session weights this is roughly "three people and a real
    # exchange" — below it, every two-line back-and-forth becomes a burst.
    "burst_min_liveliness": 12.0,
    # How far back each job pass looks for bursts. Beyond about a week the
    # half-life has already flattened anything it would find.
    "burst_window_days": 7.0,
    # In-room nomination is a nudge over someone's shoulder while they're
    # reading, so it holds out for a clearly bigger conversation than the
    # catch-up view does.
    "nominate_min_liveliness": 20.0,
    # --- Session windowing (shared by promotions and bursts) ---------------
    "session_min_gap_minutes": sess.MIN_GAP_SECONDS / 60.0,
    "session_max_gap_hours": sess.MAX_GAP_SECONDS / 3600.0,
    "session_gap_tempo_multiple": sess.GAP_TEMPO_MULTIPLE,
    "anchor_weight_reply": sess.WEIGHT_REPLY,
    "anchor_weight_distinct_replier": sess.WEIGHT_DISTINCT_REPLIER,
    "anchor_weight_reaction": sess.WEIGHT_REACTION,
    "session_weight_participant": sess.WEIGHT_PARTICIPANT,
    "session_weight_reply_link": sess.WEIGHT_REPLY_LINK,
    "session_weight_reaction": sess.WEIGHT_SESSION_REACTION,
    "session_weight_message": sess.WEIGHT_MESSAGE,
    # --- "What you missed" ranking ----------------------------------------
    "missed_floor": missed_math.MISSED_FLOOR,
    "rank_weight_hot": missed_math.RANK_WEIGHT_HOT,
    "rank_weight_liveliness": missed_math.RANK_WEIGHT_LIVELINESS,
    "rank_weight_room_affinity": missed_math.RANK_WEIGHT_ROOM_AFFINITY,
    "rank_weight_tag_affinity": missed_math.RANK_WEIGHT_TAG_AFFINITY,
    # --- Stream ordering ---------------------------------------------------
    # Resonance nudges a thread FORWARD in the stream rather than sorting it
    # into a separate spotlight. One point of resonance buys this many hours of
    # apparent freshness, capped, so a well-received thread can outrank a quiet
    # one from this morning while a genuinely new post still leads. Set the cap
    # to 0 for a purely chronological stream.
    "feed_boost_hours_per_point": 1.0,
    "feed_boost_max_hours": 24.0,
    # --- Highlights (the human path into the review surface) ---------------
    # How long a moderator's highlight stays up. It expires on its own because
    # the alternative — someone has to remember to take it down — is the chore
    # the feature exists to avoid. A week is long enough that people who only
    # check in on weekends still see it.
    "highlight_lifetime_days": 7.0,
    # Ceiling on simultaneously-active highlights. Even trusted accounts get a
    # limit: a review surface that can be filled is one people stop reading, and
    # "pick the best few" is the discipline that keeps it worth opening.
    "highlight_max_active": 5,
    # --- Who has gone quiet (the admin Insights tab) -----------------------
    # How long since a member last SHOWED UP before an owner is told about it.
    # There is no right constant — three weeks is a long silence in a chatty
    # community and an ordinary gap in a slow one, which is exactly why it is a
    # knob. Twenty-one days is the middle: long enough that a holiday does not
    # put somebody on the list, short enough to still be worth a message.
    "quiet_after_days": 21,
    # A broken streak is only news if the streak meant something. Someone who
    # visits sporadically breaking a two-day run is noise; someone who came
    # every day for a fortnight and stopped is the signal this exists for.
    # Seven is a week — the unit people already think in about habits.
    "streak_worth_noting": 7,
}

# Knobs that are counts rather than weights. Everything else in DEFAULTS is a
# float; `level_thresholds` is a list and handled on its own.
INT_KEYS = {
    "early_engager_limit",
    "taste_threshold",
    "recompute_interval_minutes",
    "highlight_max_active",
    "quiet_after_days",
    "streak_worth_noting",
}


@dataclass
class EngagementConfig:
    hot_halflife_days: float
    member_halflife_days: float
    weight_reaction: float
    weight_reply: float
    given_credit: float
    engager_factor_min: float
    engager_factor_max: float
    hot_taste_min: float
    early_engager_limit: int
    taste_threshold: int
    recompute_interval_minutes: int
    poll_results_window_hours: float
    level_thresholds: list
    level_growth: float
    chat_chars_per_point: float
    burst_halflife_hours: float
    burst_min_liveliness: float
    burst_window_days: float
    nominate_min_liveliness: float
    session_min_gap_minutes: float
    session_max_gap_hours: float
    session_gap_tempo_multiple: float
    anchor_weight_reply: float
    anchor_weight_distinct_replier: float
    anchor_weight_reaction: float
    session_weight_participant: float
    session_weight_reply_link: float
    session_weight_reaction: float
    session_weight_message: float
    missed_floor: float
    rank_weight_hot: float
    rank_weight_liveliness: float
    rank_weight_room_affinity: float
    rank_weight_tag_affinity: float
    feed_boost_hours_per_point: float
    feed_boost_max_hours: float
    highlight_lifetime_days: float
    highlight_max_active: int
    quiet_after_days: int
    streak_worth_noting: int

    @property
    def burst_halflife_days(self) -> float:
        """The burst half-life in the unit `scoring.decay` speaks. Configured in
        hours because that is the scale an operator reasons about for chat."""
        return self.burst_halflife_hours / 24.0

    @property
    def gap_min_seconds(self) -> float:
        return self.session_min_gap_minutes * 60.0

    @property
    def gap_max_seconds(self) -> float:
        return self.session_max_gap_hours * 3600.0

    @classmethod
    def from_dict(cls, raw: dict | None) -> "EngagementConfig":
        """Merge a stored (possibly partial) config over DEFAULTS, coercing types.
        Forgiving on read — the PATCH endpoint does the strict validation.

        Coercion is driven off DEFAULTS rather than written out per field so a
        new knob is one DEFAULTS entry plus one dataclass field, with no third
        place to forget.
        """
        data = dict(DEFAULTS)
        if raw:
            for key in DEFAULTS:
                if raw.get(key) is not None:
                    data[key] = raw[key]
        thresholds = sorted({int(x) for x in data["level_thresholds"]}) or list(scoring.LEVEL_THRESHOLDS)
        kwargs: dict = {"level_thresholds": thresholds}
        for key in DEFAULTS:
            if key == "level_thresholds":
                continue
            kwargs[key] = int(data[key]) if key in INT_KEYS else float(data[key])
        return cls(**kwargs)

    def to_dict(self) -> dict:
        return asdict(self)


async def load_engagement_config(db) -> EngagementConfig:
    """Effective config = stored overrides merged over defaults (defaults on error)."""
    from roundtable.invites.service import get_settings

    settings = await get_settings(db)
    try:
        return EngagementConfig.from_dict(getattr(settings, "engagement_config", None))
    except (TypeError, ValueError):
        return EngagementConfig.from_dict(None)
