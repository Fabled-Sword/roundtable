"""Finding groups that already cover what a new one proposes.

The review queue exists to stop a community fragmenting across six overlapping
spaces for one interest, which makes the reviewer's question comparative —
*does this already exist?* — rather than a judgment on the person asking. This
module answers it, and answers it twice: once for the CREATOR while they type
(the cheaper intervention, since a group never proposed costs nobody anything)
and once for the reviewer, who sees the proposal beside what it resembles.

What gets compared is the group's `description`, on the operator's reasoning
that if you can't tell two groups apart from their descriptions, that IS the
duplicate — a separate private justification field would only invite a group to
argue for a distinctness its members never see.

Deliberately NOT pg_trgm. A directory of a few dozen rows is a sequential scan
whichever way you index it, and requiring `CREATE EXTENSION` — which the app's
own DB role may not hold on a self-hosted instance — is a real deployment cost
for an unmeasurable gain. See 0054.
"""
from __future__ import annotations

import re

# Words too common in a group name to carry any signal about what it's FOR.
# Kept short on purpose: an over-eager stop list makes "The Book Club" and
# "The Bike Club" look identical, which is the failure that matters here.
STOPWORDS = frozenset({
    "a", "an", "and", "the", "of", "for", "to", "in", "on", "at", "or",
    "group", "club", "crew", "chat", "channel", "room", "team",
})

# Below this, two groups are about different things. Tuned so a shared topic
# word out of a handful counts, but one incidental overlap does not.
SIMILAR_THRESHOLD = 0.34
# What a creator sees while typing. Enough to notice a real overlap, short
# enough that it reads as a hint rather than a wall of search results.
SUGGEST_LIMIT = 4


def tokenize(text: str | None) -> set[str]:
    """Content words, lowercased. Punctuation and stopwords dropped."""
    if not text:
        return set()
    words = re.findall(r"[a-z0-9']+", text.lower())
    return {w for w in words if len(w) > 1 and w not in STOPWORDS}


def overlap(a: set[str], b: set[str]) -> float:
    """Szymkiewicz–Simpson overlap: shared words over the SMALLER set.

    Jaccard would be the reflex, but it punishes length difference — a
    three-word name scored against a fifty-word description shares little of
    the union no matter how exactly it matches. Overlap asks the question that
    actually matters: is the smaller thing contained in the bigger one?
    """
    if not a or not b:
        return 0.0
    return len(a & b) / min(len(a), len(b))


def score(name: str, description: str | None, other_name: str, other_description: str | None) -> float:
    """How much an existing group already covers a proposed one.

    Name and description are scored separately and the STRONGER wins, rather
    than being pooled. Two groups with the same name are duplicates whatever
    their blurbs say, and two groups whose descriptions describe one activity
    are duplicates even if someone picked a cute distinct name.
    """
    by_name = overlap(tokenize(name), tokenize(other_name))
    by_body = overlap(
        tokenize(f"{name} {description or ''}"),
        tokenize(f"{other_name} {other_description or ''}"),
    )
    return max(by_name, by_body)


def rank(name: str, description: str | None, candidates: list, *, limit: int = SUGGEST_LIMIT) -> list:
    """`[(group, score)]` for candidates that plausibly already cover this,
    most similar first. Candidates are any object with .name/.description."""
    scored = [
        (g, score(name, description, g.name, g.description))
        for g in candidates
    ]
    hits = [(g, s) for g, s in scored if s >= SIMILAR_THRESHOLD]
    hits.sort(key=lambda pair: pair[1], reverse=True)
    return hits[:limit]
