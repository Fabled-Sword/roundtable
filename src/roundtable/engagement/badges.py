"""Built-in badges: tracks that level up, and the rules that award them.

A TRACK is one thing measured over a member's whole time here — their longest
streak, their level, how often they spotted what the community went on to love
— with a ladder of tiers. Each tier is its own `badges` row (key
`<track>-tier-<n>`, except where a key predates tracks), so everything that
already works on a badge — holding it, pinning it, an admin seeing who has it —
works on a tier unchanged. What a track adds is the collapse: a member is shown
their HIGHEST tier in it, once, with the tier marked, not every rung they
climbed past.

The ladders live here in code. The engagement job inserts any tier row that is
missing (insert-if-absent, so an admin's edit to a name or icon survives), so
adding a rung is a code change, not a migration. Ladders climb roughly ×3–5 per
tier on round numbers: early tiers arrive in a member's first weeks, the top
ones are meant to take years.

Custom admin badges have no track and no rule here — they're awarded by hand.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from roundtable.engagement.scoring import TASTE_THRESHOLD
from roundtable.models.member_stats import MemberStats


@dataclass(frozen=True)
class Tier:
    threshold: float
    name: str
    description: str
    # Only for rungs whose key predates tracks; the rest are `<track>-tier-<n>`.
    # (Not `<track>-<n>`: the legacy keys put the THRESHOLD there — `level-5`
    # is level 5 — so `level-3` would read as level 3 while meaning tier 3.)
    legacy_key: str | None = None


@dataclass(frozen=True)
class Track:
    key: str
    name: str
    icon: str
    color: str
    category: str
    # What the ladder measures, read off the member's freshly recomputed stats.
    metric: Callable[[MemberStats], float]
    # The unit the owner's progress line counts in ("days", "levels", …).
    unit: str
    tiers: tuple[Tier, ...]
    # Scales every threshold from the admin config; None = fixed ladder.
    scale: Callable[[object], float] | None = field(default=None)
    # A site feature the track belongs to (e.g. "gold_stars"). While that
    # feature is off the track is neither awarded nor shown in progress; a tier
    # already held stays held — earned badges are never taken away.
    feature: str | None = None

    def tier_key(self, n: int) -> str:
        """Badge key of tier `n` (1-based)."""
        return self.tiers[n - 1].legacy_key or f"{self.key}-tier-{n}"

    def thresholds(self, cfg=None) -> list[float]:
        factor = self.scale(cfg) if (self.scale and cfg is not None) else 1.0
        return [t.threshold * factor for t in self.tiers]

    def tier_for(self, value: float, cfg=None) -> int:
        """Highest tier `value` has reached; 0 for none."""
        reached = 0
        for n, threshold in enumerate(self.thresholds(cfg), start=1):
            if value >= threshold:
                reached = n
        return reached


def _taste_scale(cfg) -> float:
    # The first rung is the admin-tunable taste threshold; the rest keep their
    # ratio to it.
    return getattr(cfg, "taste_threshold", TASTE_THRESHOLD) / TASTE_THRESHOLD


TRACKS: tuple[Track, ...] = (
    Track(
        key="streak",
        name="Streak",
        icon="🔥",
        color="#C04A1F",
        category="streak",
        # longest, so a tier stays earned after the streak lapses.
        metric=lambda s: s.longest_streak,
        unit="days in a row",
        tiers=(
            Tier(7, "Week-Long", "Active seven days in a row.", legacy_key="streak-7"),
            Tier(30, "Monthlong", "Active thirty days in a row.", legacy_key="streak-30"),
            Tier(100, "Hundred Days", "Active a hundred days in a row."),
            Tier(365, "Year-Round", "Active every day for a year."),
            Tier(1000, "Thousand Days", "Active a thousand days in a row."),
        ),
    ),
    Track(
        key="level",
        name="Level",
        icon="⭐",
        color="#4A5D7E",
        category="level",
        metric=lambda s: s.level,
        unit="levels",
        tiers=(
            Tier(5, "Regular", "Reached level 5.", legacy_key="level-5"),
            Tier(10, "Pillar", "Reached level 10.", legacy_key="level-10"),
            Tier(15, "Stalwart", "Reached level 15."),
            Tier(20, "Mainstay", "Reached level 20."),
            Tier(25, "Cornerstone", "Reached level 25."),
            Tier(30, "Bedrock", "Reached level 30."),
        ),
    ),
    Track(
        key="taste",
        name="Taste",
        icon="🔮",
        color="#6B5B95",
        category="resonance",
        metric=lambda s: s.taste_points,
        unit="early spots",
        scale=_taste_scale,
        tiers=(
            Tier(
                TASTE_THRESHOLD,
                "Taste-Maker",
                "Spotted what the community loved before it took off.",
                legacy_key="taste-maker",
            ),
            Tier(TASTE_THRESHOLD * 3, "Trendspotter", "Was early to what took off, again and again."),
            Tier(TASTE_THRESHOLD * 10, "Oracle", "Called it before anyone else, many times over."),
            Tier(TASTE_THRESHOLD * 30, "Seer", "The community's early ear."),
        ),
    ),
    Track(
        key="words",
        name="Words",
        icon="📜",
        color="#8B7355",
        category="chat",
        # The chat-character badges cut in 0041 come back here, tiered — named
        # for what that many words would make (≈6 characters a word). Volume
        # is not policed: a level or a badge confers nothing, so an inflated
        # one costs nobody anything.
        metric=lambda s: s.chat_chars,
        unit="characters",
        tiers=(
            Tier(5_000, "Letter", "Wrote 5,000 characters in chat — about a letter's worth."),
            Tier(20_000, "Short Story", "Wrote 20,000 characters in chat — a short story."),
            Tier(75_000, "Novelette", "Wrote 75,000 characters in chat — a novelette."),
            Tier(250_000, "Novel", "Wrote 250,000 characters in chat — a short novel."),
            Tier(1_000_000, "Epic", "Wrote a million characters in chat — an epic."),
            Tier(3_000_000, "Doorstopper", "Wrote 3 million characters in chat — War and Peace, nearly."),
            Tier(10_000_000, "Saga", "Wrote 10 million characters in chat — a whole saga."),
            Tier(30_000_000, "Cycle", "Wrote 30 million characters in chat — longer than The Wheel of Time."),
            Tier(100_000_000, "Encyclopedia", "Wrote 100 million characters in chat. An encyclopedia."),
        ),
    ),
    Track(
        key="days",
        name="Days here",
        icon="🗓️",
        color="#4A5D3F",
        category="presence",
        # Cumulative, unlike the streak: a missed day never takes one away.
        metric=lambda s: s.active_days,
        unit="days",
        tiers=(
            Tier(7, "Settling In", "Here on seven different days."),
            Tier(30, "Familiar Face", "Here on thirty different days."),
            Tier(100, "Regular Haunt", "Here on a hundred different days."),
            Tier(250, "Hearthside", "Here on 250 different days."),
            Tier(500, "Old Hand", "Here on 500 different days."),
            Tier(1000, "Fixture", "Here on a thousand different days."),
            Tier(2500, "Part of the Furniture", "Here on 2,500 different days."),
        ),
    ),
    Track(
        key="anniversary",
        name="Anniversary",
        icon="🎂",
        color="#A0522D",
        category="presence",
        metric=lambda s: s.years_here,
        unit="years",
        tiers=(
            Tier(1, "One Year", "A member for a year."),
            Tier(2, "Two Years", "A member for two years."),
            Tier(3, "Three Years", "A member for three years."),
            Tier(5, "Five Years", "A member for five years."),
            Tier(10, "Ten Years", "A member for ten years."),
            Tier(20, "Twenty Years", "A member for twenty years."),
        ),
    ),
    Track(
        key="lifted",
        name="Lifted",
        icon="🪶",
        color="#2F6F73",
        category="resonance",
        # Promotions holding something you said: what the community kept.
        metric=lambda s: s.lifted,
        unit="conversations kept",
        tiers=(
            Tier(1, "Quoted", "Something you said was kept in the stream."),
            Tier(5, "Worth Keeping", "Five conversations you were part of were kept."),
            Tier(25, "Often Kept", "25 conversations you were part of were kept."),
            Tier(100, "Much Kept", "A hundred conversations you were part of were kept."),
            Tier(500, "Chronicled", "500 conversations you were part of were kept."),
        ),
    ),
    Track(
        key="appreciator",
        name="Appreciator",
        icon="👏",
        color="#B8860B",
        category="giving",
        metric=lambda s: s.reactions_given,
        unit="reactions given",
        tiers=(
            Tier(25, "Appreciative", "Reacted to others' words 25 times."),
            Tier(100, "Encouraging", "Reacted to others' words a hundred times."),
            Tier(500, "Cheerleader", "Reacted to others' words 500 times."),
            Tier(2000, "Patron", "Reacted to others' words 2,000 times."),
            Tier(10_000, "Benefactor", "Reacted to others' words 10,000 times."),
            Tier(50_000, "Heart of the Table", "Reacted to others' words 50,000 times."),
        ),
    ),
    # The two gold-star ladders. Stars are rationed (3 a week by default), so
    # these climb far slower than the volume tracks: a member using every star
    # gives about 150 a year, and a well-loved one might receive a few a week.
    Track(
        key="starred",
        name="Gold Stars",
        icon="🌟",
        color="#B8860B",
        category="resonance",
        feature="gold_stars",
        metric=lambda s: s.stars_received,
        unit="gold stars received",
        tiers=(
            Tier(1, "First Star", "Somebody gave something you wrote a gold star."),
            Tier(5, "Handful of Stars", "Five gold stars on your words."),
            Tier(25, "Constellation", "25 gold stars on your words."),
            Tier(100, "Starfield", "A hundred gold stars on your words."),
            Tier(300, "Galaxy", "300 gold stars on your words."),
            Tier(1000, "Firmament", "A thousand gold stars on your words."),
        ),
    ),
    Track(
        key="star-giver",
        name="Star-Giver",
        icon="✨",
        color="#C9A227",
        category="giving",
        feature="gold_stars",
        metric=lambda s: s.stars_given,
        unit="gold stars given",
        tiers=(
            Tier(1, "First Gift", "Gave someone a gold star."),
            Tier(10, "Generous", "Gave ten gold stars."),
            Tier(50, "Star-Giver", "Gave fifty gold stars."),
            Tier(150, "Lamplighter", "Gave 150 gold stars — about a year of every one."),
            Tier(500, "Keeper of Stars", "Gave 500 gold stars."),
        ),
    ),
)

TRACKS_BY_KEY = {t.key: t for t in TRACKS}


def site_features(settings) -> frozenset[str]:
    """The optional features a site has switched on, as track `feature` names."""
    return frozenset({"gold_stars"} if getattr(settings, "gold_stars_enabled", False) else ())


def _live(features: frozenset[str]):
    return [t for t in TRACKS if t.feature is None or t.feature in features]


def catalog_rows() -> list[dict]:
    """Every tier as a `badges` row, for the job's insert-if-absent seed."""
    return [
        {
            "key": track.tier_key(n),
            "name": tier.name,
            "description": tier.description,
            "icon": track.icon,
            "color": track.color,
            "category": track.category,
            "is_auto": True,
            "track": track.key,
            "tier": n,
        }
        for track in TRACKS
        for n, tier in enumerate(track.tiers, start=1)
    ]


def earned_tiers(stats: MemberStats, cfg=None, features: frozenset[str] = frozenset()) -> dict[str, int]:
    """Track key -> the highest tier this member has reached (tracks at 0 omitted).
    Tracks of a site feature that is off are left out."""
    out = {}
    for track in _live(features):
        reached = track.tier_for(track.metric(stats), cfg)
        if reached:
            out[track.key] = reached
    return out


def tier_count(track_key: str | None) -> int | None:
    track = TRACKS_BY_KEY.get(track_key) if track_key else None
    return len(track.tiers) if track else None


def public(badge) -> dict:
    """A badge as clients get it: its row, plus how many tiers its track has."""
    return {**badge.to_dict(), "tier_count": tier_count(badge.track)}


def highest_per_track(badges) -> list:
    """Collapse a member's badges to one per track — the highest tier held —
    keeping one-off badges as they are. Order is kept: a track sits where the
    first of its badges sat, so a most-recent-first input stays that way."""
    best: dict = {}
    for b in badges:
        if b.track and (b.track not in best or (b.tier or 0) > (best[b.track].tier or 0)):
            best[b.track] = b
    out, seen = [], set()
    for b in badges:
        if not b.track:
            out.append(b)
        elif b.track not in seen:
            seen.add(b.track)
            out.append(best[b.track])
    return out


def progress(
    stats: MemberStats | None, held: dict[str, int], cfg=None, features: frozenset[str] = frozenset()
) -> list[dict]:
    """The owner's view of every live track: where they are and what's next.

    Their own numbers only — this never goes to anyone else, so the raw value
    is fine here in a way it would not be on a public profile."""
    rows = []
    for track in _live(features):
        value = track.metric(stats) if stats is not None else 0
        thresholds = track.thresholds(cfg)
        tier = held.get(track.key, 0)
        nxt = tier + 1 if tier < len(track.tiers) else None
        row = {
            "track": track.key,
            "name": track.name,
            "icon": track.icon,
            "color": track.color,
            "unit": track.unit,
            "tier": tier,
            "tier_count": len(track.tiers),
            "tier_name": track.tiers[tier - 1].name if tier else None,
            "value": value,
            "next": None,
            "pct": 100,
        }
        if nxt is not None:
            floor = thresholds[tier - 1] if tier else 0
            ceiling = thresholds[nxt - 1]
            span = ceiling - floor
            pct = 0 if span <= 0 else round(max(0.0, min(1.0, (value - floor) / span)) * 100)
            row["next"] = {"tier": nxt, "name": track.tiers[nxt - 1].name, "threshold": ceiling}
            row["pct"] = pct
        rows.append(row)
    return rows
