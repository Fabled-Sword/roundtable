"""What a suspension answers.

A suspension can point at the report it answers, so the moderator's sentence
leads back to the incident. `users.suspension_report_id` is the join, and this is the
one place that reads it — because three different readers need the same answer
and would otherwise each grow their own version of it:

* the **moderator** reviewing a suspension, who needs to see whether it answered
  anything at all;
* the **appeal reviewer**, who needs both halves in one place;
* the **suspended member**, who needs to know which of their own words it was.

That last reader is why the shape is careful about what it does NOT carry. It
names the content and the category, never the reporter — who flagged you is not
part of understanding why you were suspended, and telling you would turn every
suspension into an invitation to go and find them.
"""
from roundtable.auth.suspension import is_suspended
from roundtable.models.chat import Message
from roundtable.models.community_rule import CommunityRule
from roundtable.models.post import Post
from roundtable.models.report import Report

TARGET_MODELS = {"post": Post, "message": Message}


async def suspension_citation(db, user) -> dict | None:
    """The report [user]'s suspension cites, resolved, or None when it cites none.

    None is a real answer, not a failure: an uncited suspension is allowed, and
    every surface that shows one is expected to say so.
    """
    if user is None or user.suspension_report_id is None:
        return None
    report = await db.get(Report, user.suspension_report_id)
    if report is None:
        return None
    return {
        "report_id": str(report.id),
        "category": report.category,
        "target_type": report.target_type,
        "target_id": str(report.target_id),
        **await _target_words(db, report),
        "rule": await _cited_rule(db, report),
    }


async def _target_words(db, report: Report) -> dict:
    """The content the report pointed at — or a note that it is gone.

    `removed` and a missing excerpt are different facts: a moderator may have
    taken the message down before suspending, and "we deleted what you said" is
    still an explanation, where silence is not.
    """
    model = TARGET_MODELS.get(report.target_type)
    target = await db.get(model, report.target_id) if model else None
    if target is None:
        return {"excerpt": None, "removed": True}
    return {"excerpt": target.body_html, "removed": target.deleted_at is not None}


async def _cited_rule(db, report: Report) -> dict | None:
    """The community rule the reporter named, if they named one. Its title is
    the most useful sentence in the whole citation — it is the standard the
    member is said to have broken, in the community's own words."""
    if report.rule_id is None:
        return None
    rule = await db.get(CommunityRule, report.rule_id)
    return {"id": str(rule.id), "title": rule.title} if rule else None


async def self_suspension(db, user) -> dict | None:
    """A member's own suspension, as they are shown it. None when not suspended.

    Separate from [suspension_citation] because it answers a different question:
    that one is "what did this suspension cite", this one is "am I suspended,
    and why". It rides on `/me` because a suspended member holds a real
    session, so `/me` is where the clients learn to draw the exile shell.

    Carries no more than the moderator wrote plus the incident cited. Notably
    not the moderator's name: who suspended you is not something the suspension
    tells you, for the same reason the citation withholds the reporter.
    """
    if user is None or not is_suspended(user.suspended_at, user.suspended_until):
        return None
    return {
        "reason": user.suspension_reason,
        # Null means indefinite, not unknown. Every surface says which.
        "until": user.suspended_until.isoformat() if user.suspended_until else None,
        "cited": await suspension_citation(db, user),
    }


async def self_body(db, user) -> dict:
    """A member's own record as the clients receive it, suspension included.

    Login and `/me` must agree on this: the router guard reads the suspension
    the moment sign-in returns, and a login response missing it would show the
    app to a suspended member for exactly one navigation.
    """
    return {**user.to_self_dict(), "suspension": await self_suspension(db, user)}
