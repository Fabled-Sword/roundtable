"""Light pure-function tests for the engagement scoring math (no DB, no time).

Light tests for the pure-Python parts; the
DB recompute path defers to a later integration sweep.
"""
from datetime import date, datetime, timedelta, timezone

from roundtable.engagement import scoring
from roundtable.engagement.config import DEFAULTS, EngagementConfig
from roundtable.engagement.streaks import streak_after


def test_decay_halves_at_one_halflife():
    assert scoring.decay(0, 30) == 1.0
    assert scoring.decay(30, 30) == 0.5
    assert scoring.decay(60, 30) == 0.25


def test_engager_factor_floors_and_caps():
    assert scoring.engager_factor(0.0) == scoring.ENGAGER_FACTOR_MIN
    assert scoring.engager_factor(1.0) == scoring.ENGAGER_FACTOR_MAX
    assert scoring.engager_factor(5.0) == scoring.ENGAGER_FACTOR_MAX  # clamped


def test_level_rises_monotonically_with_standing():
    assert scoring.level_for_standing(0) == 1
    assert scoring.level_for_standing(-10) == 1
    assert scoring.level_for_standing(25) == 2
    assert scoring.level_for_standing(6000) == len(scoring.LEVEL_THRESHOLDS)


def test_levels_keep_going_past_the_listed_curve():
    # Past the list each level is the previous × growth, two significant figures:
    # 6000 → 8400 → 11760≈12000 → 16800≈17000.
    assert scoring.level_threshold(12) == 8400
    assert scoring.level_threshold(13) == 12000
    assert scoring.level_threshold(14) == 17000
    assert scoring.level_for_standing(12_000) == 13
    assert scoring.level_progress(10_200)["pct"] == 50  # halfway 8400 → 12000
    # Growth 1 restores the old hard cap at the end of the list.
    assert scoring.level_for_standing(10**9, growth=1.0) == len(scoring.LEVEL_THRESHOLDS)
    assert scoring.level_progress(10**9, growth=1.0)["at_max"] is True
    # A curve ending at 0 can never climb, so it ends rather than looping.
    assert scoring.level_for_standing(10**9, thresholds=(0,)) == 1


def test_hot_from_events_weights_decays_and_tracks_last():
    now = datetime(2026, 6, 22, tzinfo=timezone.utc)
    older = now - timedelta(days=30)  # one hot half-life (decay → 0.5)
    # One reaction (weight 1.0) from a max-pulse engager (factor 2.0) at one
    # half-life: 1.0 × 2.0 × 0.5 = 1.0, and last_engaged is that event's time.
    hot, last = scoring.hot_from_events([(older, "u1", False)], now, {"u1": 1.0})
    assert hot == 1.0
    assert last == older
    # No events → no resonance, no last-engaged timestamp.
    assert scoring.hot_from_events([], now, {}) == (0.0, None)


def test_engagement_config_defaults_track_scoring_constants():
    # The admin-config defaults must stay aligned with the pure-math fallbacks,
    # and every dataclass field must have a default (no silent drift).
    assert DEFAULTS["hot_halflife_days"] == scoring.HOT_HALFLIFE_DAYS
    assert DEFAULTS["taste_threshold"] == scoring.TASTE_THRESHOLD
    assert DEFAULTS["level_thresholds"] == list(scoring.LEVEL_THRESHOLDS)
    assert DEFAULTS["level_growth"] == scoring.LEVEL_GROWTH
    assert DEFAULTS["chat_chars_per_point"] == scoring.CHAT_CHARS_PER_POINT
    assert set(EngagementConfig.__dataclass_fields__) == set(DEFAULTS)


def test_streak_after_extends_resets_and_holds():
    today = date(2026, 6, 22)
    yesterday = today - timedelta(days=1)
    assert streak_after(yesterday, today, 4) == 5  # consecutive day extends
    assert streak_after(today, today, 4) == 4  # same day → unchanged
    assert streak_after(today - timedelta(days=3), today, 4) == 1  # gap resets
    assert streak_after(None, today, 0) == 1  # first ever


def test_a_track_awards_the_highest_tier_reached():
    from types import SimpleNamespace

    from roundtable.engagement import badges

    streak = badges.TRACKS_BY_KEY["streak"]
    assert streak.tier_for(6) == 0
    assert streak.tier_for(30) == 2
    assert streak.tier_key(1) == "streak-7"  # rungs older than tracks keep their key
    assert streak.tier_key(3) == "streak-tier-3"
    # The taste ladder scales with the admin's taste threshold.
    taste = badges.TRACKS_BY_KEY["taste"]
    assert taste.tier_for(10, SimpleNamespace(taste_threshold=10)) == 1
    stats = SimpleNamespace(
        longest_streak=100,
        level=1,
        taste_points=0,
        chat_chars=20_000,
        active_days=0,
        years_here=1,
        lifted=0,
        reactions_given=0,
    )
    assert badges.earned_tiers(stats) == {"streak": 3, "words": 2, "anniversary": 1}
    # Every tier key is unique, so the catalog seed can't collide with itself.
    keys = [row["key"] for row in badges.catalog_rows()]
    assert len(keys) == len(set(keys))


def test_highest_per_track_shows_a_track_once_where_it_first_sat():
    from types import SimpleNamespace as B

    from roundtable.engagement.badges import highest_per_track

    low, high = B(track="streak", tier=1), B(track="streak", tier=3)
    custom = B(track=None, tier=None)
    assert highest_per_track([low, custom, high]) == [high, custom]


def test_gold_star_tracks_only_count_while_the_owner_has_them_on():
    from types import SimpleNamespace

    from roundtable.engagement import badges

    stats = SimpleNamespace(
        longest_streak=0,
        level=1,
        taste_points=0,
        chat_chars=0,
        active_days=0,
        years_here=0,
        lifted=0,
        reactions_given=0,
        stars_received=5,
        stars_given=1,
    )
    off = badges.site_features(SimpleNamespace(gold_stars_enabled=False))
    on = badges.site_features(SimpleNamespace(gold_stars_enabled=True))
    assert badges.earned_tiers(stats, features=off) == {}
    assert badges.earned_tiers(stats, features=on) == {"starred": 2, "star-giver": 1}
    assert "starred" not in {row["track"] for row in badges.progress(stats, {}, features=off)}
