"""A suspension can name the report it answers.

`suspend_user` already demanded a reason — an empty one is a 400 — but the
reason was a moderator's sentence about an incident with no way back to the
incident. The citation is the join, and it is read by three different people:
the moderator reviewing a suspension, the reviewer of an appeal against it, and
the suspended member trying to understand it.

The decision these tests pin down is that the citation is OPTIONAL and VISIBLE
rather than required: a suspension without a reason should be obvious. So the interesting cases are the null one, and the refusal to accept
a citation that points at somebody else.
"""
import pytest


pytestmark = pytest.mark.integration


async def _report(client, message) -> dict:
    res = await client.post(
        "/api/reports",
        json={"target_type": "message", "target_id": message["id"], "category": "harassment"},
    )
    assert res.status_code in (200, 201), await res.get_json()
    return await res.get_json()


async def _suspend(client, user_id, **body):
    return await client.post(f"/api/admin/users/{user_id}/suspend", json={"reason": "Rude", **body})


async def _state(client, user_id):
    res = await client.get(f"/api/admin/users/{user_id}/moderation")
    assert res.status_code == 200, await res.get_json()
    return await res.get_json()


async def test_a_suspension_with_no_report_is_allowed_and_says_so(mod_client, 
    pair, new_user, sign_in, app, client
):
    """The decision, in one test. An uncited suspension is not refused — it is
    marked, which is what makes it obvious to whoever reviews it."""
    _ana, boris, _room = pair
    mod = await mod_client()

    res = await _suspend(mod, boris.id)

    assert res.status_code == 200, await res.get_json()
    assert (await _state(mod, boris.id))["cited"] is None


async def test_a_cited_suspension_carries_the_words_it_answers(mod_client, 
    pair, say, new_user, sign_in, app, client, other_client
):
    _ana, boris, room = pair
    said = await say(other_client, room, "Something rude")
    filed = await _report(client, said)
    mod = await mod_client()

    res = await _suspend(mod, boris.id, report_id=filed["id"])

    assert res.status_code == 200, await res.get_json()
    cited = (await _state(mod, boris.id))["cited"]
    assert cited["report_id"] == filed["id"]
    assert cited["category"] == "harassment"
    assert "Something rude" in cited["excerpt"]
    assert cited["removed"] is False


async def test_the_citation_never_names_the_reporter(mod_client, 
    pair, say, new_user, sign_in, app, client, other_client
):
    """The suspended member reads this. Who flagged them is not part of
    understanding why, and saying so would send them looking."""
    ana, boris, room = pair
    said = await say(other_client, room)
    filed = await _report(client, said)
    mod = await mod_client()
    await _suspend(mod, boris.id, report_id=filed["id"])

    cited = (await _state(mod, boris.id))["cited"]

    assert "reporter" not in cited
    assert str(ana.id) not in str(cited)


async def test_a_report_about_somebody_else_is_refused(mod_client, 
    pair, say, new_user, sign_in, app, client, other_client
):
    """A citation pointing at the wrong person's words would read as an
    explanation while explaining nothing — worse than no citation at all."""
    _ana, boris, room = pair
    said_by_ana = await say(client, room, "Ana's own message")
    posted = await other_client.post(
        "/api/reports",
        json={"target_type": "message", "target_id": said_by_ana["id"], "category": "spam"},
    )
    assert posted.status_code == 201, await posted.get_json()
    filed = await posted.get_json()
    mod = await mod_client()

    res = await _suspend(mod, boris.id, report_id=filed["id"])

    assert res.status_code == 400
    assert (await res.get_json())["error"] == "report_not_about_user"


async def test_suspending_resolves_the_report_it_answers(mod_client, 
    pair, say, new_user, sign_in, app, client, other_client
):
    """An answered report should not sit in the open queue waiting for somebody
    to notice it was already dealt with."""
    _ana, boris, room = pair
    said = await say(other_client, room)
    filed = await _report(client, said)
    mod = await mod_client()

    await _suspend(mod, boris.id, report_id=filed["id"])

    queue = await mod.get("/api/admin/reports", query_string={"status": "open"})
    assert [r["id"] for r in (await queue.get_json())["items"]] == []
    resolved = await mod.get("/api/admin/reports", query_string={"status": "resolved"})
    assert [r["id"] for r in (await resolved.get_json())["items"]] == [filed["id"]]


async def test_lifting_a_suspension_takes_the_citation_with_it(mod_client, 
    pair, say, new_user, sign_in, app, client, other_client
):
    _ana, boris, room = pair
    said = await say(other_client, room)
    filed = await _report(client, said)
    mod = await mod_client()
    await _suspend(mod, boris.id, report_id=filed["id"])

    lifted = await mod.post(f"/api/admin/users/{boris.id}/unsuspend")

    assert lifted.status_code == 200, await lifted.get_json()
    assert (await _state(mod, boris.id))["cited"] is None


async def test_an_unknown_report_is_a_404_not_a_silent_uncited_suspension(mod_client, 
    pair, new_user, sign_in, app
):
    """Dropping an id we could not resolve would produce exactly the record the
    whole feature exists to prevent — one that looks deliberate and says
    nothing."""
    _ana, boris, _room = pair
    mod = await mod_client()

    res = await _suspend(mod, boris.id, report_id="00000000-0000-0000-0000-000000000000")

    assert res.status_code == 404
    assert (await res.get_json())["error"] == "report_not_found"


async def test_a_removed_message_still_cites(mod_client, 
    pair, say, new_user, sign_in, app, client, other_client
):
    """Taking the message down before suspending its author is the order we
    want, so it must not cost the citation. `removed` says what happened."""
    _ana, boris, room = pair
    said = await say(other_client, room)
    filed = await _report(client, said)
    mod = await mod_client()
    dropped = await other_client.delete(f"/api/chat/messages/{said['id']}")
    assert dropped.status_code in (200, 204), await dropped.get_json()

    res = await _suspend(mod, boris.id, report_id=filed["id"])

    assert res.status_code == 200, await res.get_json()
    assert (await _state(mod, boris.id))["cited"]["removed"] is True


async def test_an_appeal_arrives_with_both_halves(mod_client, 
    pair, say, new_user, sign_in, app, client, other_client
):
    """The reviewer weighs the appeal against what was done and why, so they
    should not have to go and find the other half."""
    _ana, boris, room = pair
    said = await say(other_client, room, "Something rude")
    filed = await _report(client, said)
    mod = await mod_client()
    await _suspend(mod, boris.id, report_id=filed["id"])
    # Filed from Boris's own session: being suspended no longer refuses the
    # login, it confines it.
    appealed = await other_client.post("/api/appeal", json={"message": "I disagree"})
    assert appealed.status_code == 201, await appealed.get_json()

    queue = await mod.get("/api/admin/appeals")
    item = (await queue.get_json())["items"][0]

    assert item["suspension_reason"] == "Rude"
    assert item["cited"]["report_id"] == filed["id"]
    assert "Something rude" in item["cited"]["excerpt"]
