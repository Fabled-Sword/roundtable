"""Duplicate detection for proposed groups (groups/similar.py).

Pure functions, no database. What's being pinned down is the judgment
call: which pairs a reviewer should be shown as "this may already exist", and
which would just be noise.
"""
from dataclasses import dataclass

from roundtable.groups.similar import (
    SIMILAR_THRESHOLD,
    overlap,
    rank,
    score,
    tokenize,
)


@dataclass
class FakeGroup:
    id: str
    name: str
    description: str | None


def test_tokenize_drops_stopwords_and_punctuation():
    assert tokenize("The Book Club!") == {"book"}


def test_tokenize_keeps_distinguishing_words():
    # "club" is noise; "book" and "bike" are the entire signal.
    assert tokenize("Book Club") != tokenize("Bike Club")


def test_tokenize_handles_none_and_empty():
    assert tokenize(None) == set()
    assert tokenize("   ") == set()


def test_overlap_uses_the_smaller_set_not_the_union():
    # This is the reason for Szymkiewicz-Simpson over Jaccard: a short name
    # fully contained in a long description should score 1.0, where Jaccard
    # would report 0.25 and hide a real duplicate.
    small = {"board", "games"}
    large = {"board", "games", "every", "other", "tuesday", "downstairs"}
    assert overlap(small, large) == 1.0


def test_overlap_of_empty_is_zero():
    assert overlap(set(), {"a"}) == 0.0
    assert overlap({"a"}, set()) == 0.0


def test_identical_names_are_maximally_similar():
    assert score("Board Games", "anything", "Board Games", "something else") == 1.0


def test_same_activity_different_names_is_caught_via_description():
    # The case the feature exists for: someone proposes a second space for
    # something that already has one, under a name that doesn't collide.
    s = score(
        "Board Games", "We play board games monthly",
        "Boardgame Night", "Monthly board gaming",
    )
    assert s >= SIMILAR_THRESHOLD


def test_one_shared_noise_word_is_not_a_duplicate():
    # "Club" alone must never make two groups look alike, or every proposal
    # gets flagged and the reviewer stops reading the flags.
    s = score("Book Club", "We read novels", "Bike Club", "We ride bikes")
    assert s < SIMILAR_THRESHOLD


def test_unrelated_groups_score_zero():
    assert score("Hiking", "weekend trail walks", "Movie Night", "we watch films") == 0.0


def test_rank_orders_by_similarity_and_filters_below_threshold():
    candidates = [
        FakeGroup("a", "Cooking", "recipes and food"),
        FakeGroup("b", "Board Game Night", "we play board games"),
        FakeGroup("c", "Board Games", "board games monthly"),
    ]
    hits = rank("Board Games", "playing board games", candidates)
    assert [g.id for g, _s in hits] == ["c", "b"]
    assert all(s >= SIMILAR_THRESHOLD for _g, s in hits)


def test_rank_respects_limit():
    candidates = [FakeGroup(str(i), "Board Games", "board games") for i in range(10)]
    assert len(rank("Board Games", "board games", candidates, limit=3)) == 3


def test_rank_returns_empty_when_nothing_is_close():
    candidates = [FakeGroup("a", "Cooking", "recipes")]
    assert rank("Hiking", "trail walks", candidates) == []


def test_description_none_does_not_crash():
    assert score("Board Games", None, "Board Games", None) == 1.0
