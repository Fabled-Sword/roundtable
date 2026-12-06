"""Pure engagement math — the only part of the engine with unit tests.

No DB, no time-of-day, no side effects: every function here is a deterministic
calculation the job (`engagement/jobs.py`) feeds with rows it has already loaded.
Two axes (see the Pulse + Achievements design):

- **Pulse** (hidden, decaying): how "in tune right now" recent engagement is.
  Uses an UNWEIGHTED decayed event count so it doesn't depend on itself — that
  normalized value (`pulse_norm`) is then what weights content resonance, which
  breaks the otherwise-circular definition.
- **Standing** (visible, cumulative, monotonic): drives the member's level.

Tunable knobs live here as module constants for v1; they move to admin Settings
in the game-layer commit.
"""
from __future__ import annotations

import math

# Event weights — a reply is more signal than a one-tap reaction.
WEIGHT_REACTION = 1.0
WEIGHT_REPLY = 3.0

# Engager weighting: a member's pulse_norm (0..1) scales how much their
# engagement counts toward content resonance. Newcomers still count (floor 0.5);
# highly in-tune members count up to 2x. Lightly, so it nudges — not an aristocracy.
ENGAGER_FACTOR_MIN = 0.5
ENGAGER_FACTOR_MAX = 2.0

# Decay half-lives (days). Hot fades slowly so the strip stays populated on quiet
# days and reads curated, not churny (≈50% after a month, "cold" only at ~3).
HOT_HALFLIFE_DAYS = 30.0
MEMBER_HALFLIFE_DAYS = 45.0

# Credit for engagement a member GIVES (vs receives) toward their own pulse —
# small, so participation registers without making volume-farming worthwhile.
ENGAGEMENT_GIVEN_CREDIT = 0.25

# Standing → level. Cumulative standing crosses these thresholds to gain a level;
# levels never drop (losing one is demoralizing). Index 0 = level 1.
LEVEL_THRESHOLDS = (0, 25, 75, 175, 350, 650, 1100, 1800, 2800, 4200, 6000)
# Past the last listed threshold the curve keeps going: each further level costs
# this multiple of the one before (rounded to two significant figures, so the
# numbers stay readable). Levels are meant to keep arriving after years of use,
# not to top out — a ceiling is where a long-time member stops being told
# anything. 1.0 (or less) restores a hard cap at the end of the list.
LEVEL_GROWTH = 1.4

# Ordinary chat earns standing by the character: one point per this many
# characters written. Counted from what exists at recompute, so a deleted
# message stops counting. Not policed for volume on purpose:
# levels confer nothing, so an inflated one costs nobody anything.
CHAT_CHARS_PER_POINT = 100.0

# A post must clear this resonance to count as "hot" for early-signal crediting.
HOT_TASTE_MIN = 8.0
# How many of a hot post's earliest distinct engagers earn taste credit.
EARLY_ENGAGER_LIMIT = 3
# Taste points needed for the taste-maker badge.
TASTE_THRESHOLD = 5


def decay(age_days: float, halflife_days: float) -> float:
    """Exponential decay weight in (0, 1]: 1.0 at age 0, 0.5 at one half-life."""
    if age_days <= 0:
        return 1.0
    return 0.5 ** (age_days / halflife_days)


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


# The functions below take the tunable knobs as optional args (defaulting to the
# module constants) so this layer stays pure + testable; the job passes the
# admin-configured values from engagement/config.py.
def engager_factor(
    pulse_norm: float, lo: float = ENGAGER_FACTOR_MIN, hi: float = ENGAGER_FACTOR_MAX
) -> float:
    """Map a member's normalized pulse (0..1) to a content-resonance weight."""
    return clamp(lo + pulse_norm * (hi - lo), lo, hi)


def event_weight(
    is_reply: bool, w_reaction: float = WEIGHT_REACTION, w_reply: float = WEIGHT_REPLY
) -> float:
    return w_reply if is_reply else w_reaction


def _two_significant(value: float) -> float:
    """Round to two significant figures: 11760 → 12000, 8400 → 8400."""
    if value <= 0:
        return value
    unit = 10 ** (math.floor(math.log10(value)) - 1)
    return round(value / unit) * unit


def level_threshold(level: int, thresholds=LEVEL_THRESHOLDS, growth: float = LEVEL_GROWTH):
    """Standing needed to reach `level` (1-based), or None where the curve ends.

    The listed thresholds come first; past them each level is the previous one
    × `growth`. The curve ends only when growth can't climb — growth <= 1, or a
    last threshold of 0, which no multiple would ever leave."""
    if level <= len(thresholds):
        return thresholds[level - 1]
    if growth <= 1 or not thresholds or thresholds[-1] <= 0:
        return None
    value = float(thresholds[-1])
    for _ in range(level - len(thresholds)):
        value = _two_significant(value * growth)
    return value


def level_for_standing(standing: float, thresholds=LEVEL_THRESHOLDS, growth: float = LEVEL_GROWTH) -> int:
    """Highest level whose threshold the standing has crossed (>= 1)."""
    level = 1
    while True:
        nxt = level_threshold(level + 1, thresholds, growth)
        if nxt is None or standing < nxt:
            return level
        level += 1


def level_progress(standing: float, thresholds=LEVEL_THRESHOLDS, growth: float = LEVEL_GROWTH) -> dict:
    """Progress toward the next level as a 0..100 percentage — deliberately NOT
    the raw standing (no comparable score to leak; the system isn't a ladder).
    `at_max` only when the curve has an end (growth <= 1) and it was reached."""
    level = level_for_standing(standing, thresholds, growth)
    ceiling = level_threshold(level + 1, thresholds, growth)
    if ceiling is None:
        return {"level": level, "pct": 100, "at_max": True}
    floor = level_threshold(level, thresholds, growth)
    span = ceiling - floor
    pct = 0 if span <= 0 else round(clamp((standing - floor) / span, 0.0, 1.0) * 100)
    return {"level": level, "pct": pct, "at_max": False}


def normalize(value: float, peak: float) -> float:
    """Scale a raw pulse to 0..1 against the busiest member; 0 when nobody has any."""
    if peak <= 0:
        return 0.0
    return clamp(value / peak, 0.0, 1.0)


def hot_from_events(
    events,
    now,
    pulse_norm,
    *,
    w_reaction: float = WEIGHT_REACTION,
    w_reply: float = WEIGHT_REPLY,
    factor_lo: float = ENGAGER_FACTOR_MIN,
    factor_hi: float = ENGAGER_FACTOR_MAX,
    hot_halflife_days: float = HOT_HALFLIFE_DAYS,
) -> tuple[float, object]:
    """Resonance (`hot_score`) + the most-recent engagement timestamp for one piece
    of content. `events` is an iterable of `(created_at, user_id, is_weighted)`,
    where `is_weighted` selects the reply weight over the reaction weight.
    Each event contributes `weight × engager_factor(pulse_norm) × decay(age)`.
    Pure: the job feeds already-loaded rows + the effective knobs. Returns
    `(hot, last_engaged|None)`."""
    hot = 0.0
    last_engaged = None
    for created_at, user_id, is_weighted in events:
        w = event_weight(is_weighted, w_reaction, w_reply)
        f = engager_factor(pulse_norm.get(user_id, 0.0), factor_lo, factor_hi)
        age_days = max(0.0, (now - created_at).total_seconds() / 86400.0)
        hot += w * f * decay(age_days, hot_halflife_days)
        if last_engaged is None or created_at > last_engaged:
            last_engaged = created_at
    return hot, last_engaged


# Streaks moved to engagement/streaks.py (presence-based, not content-based).
