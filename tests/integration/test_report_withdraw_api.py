"""Taking back a report you filed, and knowing you filed one.

Reporting used to be a one-way door. The three statuses were `open`, `resolved`
and `dismissed` — and the last two are moderator verdicts, so a member who filed
in anger or on a misreading had no exit that did not require somebody else to
judge the content. `withdrawn` is the reporter's own act.

Two routes carry it, and they are deliberately narrow:

* `GET /api/reports/mine` answers only about the CALLER's own open report, so
  the person menu can offer "Cancel report" instead of "Report" without leaking
  who reported what.
* `DELETE /api/reports/{id}` is gated on being the reporter — not on any
  moderation capability — and only while the report is still open.
"""
import pytest

from roundtable.models import async_session
from roundtable.models.role import Role, RoleCapability, UserRole

pytestmark = pytest.mark.integration


async def _make_moderator(user) -> None:
    async with async_session() as db:
        role = Role(name="Mods", color="#B44")
        db.add(role)
        await db.flush()
        db.add(RoleCapability(role_id=role.id, capability="moderate_content"))
        db.add(UserRole(user_id=user.id, role_id=role.id))
        await db.commit()


async def _report(client, message, category: str = "harassment") -> dict:
    res = await client.post(
        "/api/reports",
        json={"target_type": "message", "target_id": message["id"], "category": category},
    )
    assert res.status_code in (200, 201), await res.get_json()
    return await res.get_json()


async def _mine(client, message):
    return await client.get(
        "/api/reports/mine", query_string={"target_type": "message", "target_id": message["id"]}
    )


async def _queue(client, status: str = "open") -> list:
    res = await client.get("/api/admin/reports", query_string={"status": status})
    assert res.status_code == 200, await res.get_json()
    return (await res.get_json())["items"]


async def test_mine_says_nothing_until_you_report(pair, say, other_client, client):
    """The menu's default state. Nothing filed, nothing to cancel."""
    _ana, _boris, room = pair
    message = await say(other_client, room)

    res = await _mine(client, message)

    assert res.status_code == 200
    assert (await res.get_json())["report"] is None


async def test_mine_names_the_report_you_filed(pair, say, other_client, client):
    _ana, _boris, room = pair
    message = await say(other_client, room)
    filed = await _report(client, message)

    body = await (await _mine(client, message)).get_json()

    assert body["report"]["id"] == filed["id"]
    assert body["report"]["status"] == "open"


async def test_one_member_cannot_see_another_s_report(pair, say, other_client, client):
    """Privacy, not convenience: whether Ana reported something is Ana's."""
    _ana, _boris, room = pair
    message = await say(other_client, room)
    await _report(client, message)

    body = await (await _mine(other_client, message)).get_json()

    assert body["report"] is None


async def test_withdrawing_takes_it_out_of_the_open_queue(
    pair, say, new_user, sign_in, other_client, client, app
):
    _ana, _boris, room = pair
    message = await say(other_client, room)
    filed = await _report(client, message)

    res = await client.delete(f"/api/reports/{filed['id']}")

    assert res.status_code == 200, await res.get_json()
    assert (await res.get_json())["status"] == "withdrawn"

    mod = await new_user("Mod")
    await _make_moderator(mod)
    mod_client = app.test_client()
    await sign_in(mod_client, mod)
    assert [r["id"] for r in await _queue(mod_client)] == []
    assert [r["id"] for r in await _queue(mod_client, "withdrawn")] == [filed["id"]]


async def test_mine_goes_quiet_again_after_withdrawal(pair, say, other_client, client):
    """What makes the menu flip back to offering "Report"."""
    _ana, _boris, room = pair
    message = await say(other_client, room)
    filed = await _report(client, message)
    await client.delete(f"/api/reports/{filed['id']}")

    body = await (await _mine(client, message)).get_json()

    assert body["report"] is None


async def test_reporting_again_after_withdrawing_opens_a_fresh_one(pair, say, other_client, client):
    """Withdrawing is not a bar on ever reporting that message again — the
    open-report dedupe only ever looked at OPEN reports."""
    _ana, _boris, room = pair
    message = await say(other_client, room)
    first = await _report(client, message)
    await client.delete(f"/api/reports/{first['id']}")

    second = await _report(client, message)

    assert second["id"] != first["id"]
    assert second["status"] == "open"


async def test_somebody_else_cannot_withdraw_your_report(pair, say, other_client, client):
    """404 rather than 403: whether a report exists is not something a
    non-reporter gets to learn from the status code."""
    _ana, _boris, room = pair
    message = await say(other_client, room)
    filed = await _report(client, message)

    res = await other_client.delete(f"/api/reports/{filed['id']}")

    assert res.status_code == 404
    assert (await _mine(client, message)).status_code == 200
    assert (await (await _mine(client, message)).get_json())["report"]["id"] == filed["id"]


async def test_a_moderator_cannot_withdraw_it_for_you_either(
    pair, say, new_user, sign_in, other_client, client, app
):
    """Withdrawal is the reporter's act. A moderator has `dismissed` for the
    judgment they are entitled to make."""
    _ana, _boris, room = pair
    message = await say(other_client, room)
    filed = await _report(client, message)
    mod = await new_user("Mod")
    await _make_moderator(mod)
    mod_client = app.test_client()
    await sign_in(mod_client, mod)

    res = await mod_client.delete(f"/api/reports/{filed['id']}")

    assert res.status_code == 404


async def test_a_judged_report_cannot_be_taken_back(
    pair, say, new_user, sign_in, other_client, client, app
):
    """Once a moderator has ruled, the record of the ruling is not the
    reporter's to erase."""
    _ana, _boris, room = pair
    message = await say(other_client, room)
    filed = await _report(client, message)
    mod = await new_user("Mod")
    await _make_moderator(mod)
    mod_client = app.test_client()
    await sign_in(mod_client, mod)
    patched = await mod_client.patch(f"/api/admin/reports/{filed['id']}", json={"status": "dismissed"})
    assert patched.status_code == 200, await patched.get_json()

    res = await client.delete(f"/api/reports/{filed['id']}")

    assert res.status_code == 409
    assert (await res.get_json())["error"] == "already_reviewed"


async def test_mine_refuses_a_target_it_does_not_understand(pair, client):
    res = await client.get(
        "/api/reports/mine", query_string={"target_type": "user", "target_id": "not-a-uuid"}
    )

    assert res.status_code == 400
    assert (await res.get_json())["error"] == "invalid_target_type"
