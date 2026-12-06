"""The disclosure a member sees once, and what an operator may say on it.

A new member used to arrive with no account of any of it: pictures rebuilt and
stripped of camera data, animations converted in a sandbox, tracking parameters
removed from links, previews fetched by the server, embeds that refuse to load
until asked. Silence about that is not neutral — some of it reads as a fault,
and somebody who half-notices the rest can conclude they are protected in ways
they are not.

The load-bearing assertions here are the two that keep it honest: the server
decides whether a member is behind (a client that could answer that about itself
is a first-run screen that can silently never appear), and an acknowledgement
never moves the version BACKWARDS.
"""
import pytest

from roundtable.content.welcome import DISCLOSURE_SECTIONS, WELCOME_VERSION
from roundtable.invites.service import get_settings
from roundtable.models import async_session
from roundtable.models.user import User

pytestmark = pytest.mark.integration


async def _read(client) -> dict:
    res = await client.get("/api/welcome")
    assert res.status_code == 200, await res.get_json()
    return await res.get_json()


async def test_a_new_member_is_owed_the_disclosure(client, new_user, sign_in):
    """Version 0 is every member who has never been shown it — including
    everybody who existed before this shipped, which is the point: they have
    been living with these behaviours undisclosed the longest."""
    await sign_in(client, await new_user("Ada"))

    body = await _read(client)

    assert body["needs_ack"] is True
    assert body["version"] == WELCOME_VERSION


async def test_acknowledging_settles_it(client, new_user, sign_in):
    await sign_in(client, await new_user("Ada"))

    res = await client.post("/api/welcome/ack")

    assert res.status_code == 200
    assert (await res.get_json())["needs_ack"] is False
    assert (await _read(client))["needs_ack"] is False


async def test_an_ack_never_moves_the_version_backwards(client, new_user, sign_in):
    """A stale tab, or a client that has not reloaded since a bump, can post an
    acknowledgement for a version older than the one the member was actually
    shown. Taking that at face value would un-see the newer one and show the
    screen again — and a first-run screen that reappears is one people learn to
    dismiss unread, which costs the single time it matters.
    """
    ada = await new_user("Ada")
    await sign_in(client, ada)
    async with async_session() as db:
        user = await db.get(User, ada.id)
        user.welcome_ack_version = WELCOME_VERSION + 5
        await db.commit()

    await client.post("/api/welcome/ack")

    async with async_session() as db:
        assert (await db.get(User, ada.id)).welcome_ack_version == WELCOME_VERSION + 5
    assert (await _read(client))["needs_ack"] is False


async def test_the_operator_gets_the_intro_and_nothing_below_it(
    client, admin_client, other_client, new_user, sign_in
):
    """The one editable part.

    Everything under it describes what the code does and is therefore the code's
    to state — an editable copy of a privacy claim is a claim that can drift
    away from the thing that was supposed to be making it true. So the settings
    row carries the intro and there is no second field for the rest.
    """
    res = await client.patch(
        "/api/admin/settings", json={"welcome_intro": "  We are a small group of gardeners.  "}
    )
    assert res.status_code == 200, await res.get_json()

    await sign_in(other_client, await new_user("Boris"))
    body = await _read(other_client)

    assert body["intro"] == "We are a small group of gardeners."
    async with async_session() as db:
        settings = await get_settings(db)
    # Nothing else on that page is reachable from settings — if a second
    # editable field ever appears here, this is the test that should be argued
    # with first.
    assert not [
        k
        for k in settings.to_admin_dict()
        if k.startswith("welcome_") and k != "welcome_intro"
    ]


async def test_an_empty_intro_is_absent_rather_than_blank(client, admin_client):
    """So the page renders as itself rather than with an empty plate at the top
    on the overwhelming majority of instances, which will never set one."""
    await client.patch("/api/admin/settings", json={"welcome_intro": "   "})

    assert (await _read(client))["intro"] is None


async def test_a_stranger_cannot_read_it(client):
    res = await client.get("/api/welcome")
    assert res.status_code in (401, 403)


# ------------------------------------------------- the copy is the server's

async def test_the_page_itself_is_served_not_written_by_the_client(client, new_user, sign_in):
    """The reason this moved server-side. Two clients writing
    their own copy is two sets of claims about what the code does, free to
    drift — and a drifted privacy claim is the failure this page exists to
    prevent. A client that receives the text cannot drift from it."""
    await sign_in(client, await new_user("Ada"))

    page = (await _read(client))["disclosure"]

    assert page["title"] and page["lede"] and page["footer"]
    assert [s["key"] for s in page["sections"]] == [s["key"] for s in DISCLOSURE_SECTIONS]


async def test_every_section_carries_both_shapes_so_one_renderer_serves_all(client, new_user, sign_in):
    """`paragraphs` and `items` are always present, either possibly empty. A
    client writes one loop, and a section added here later needs no client
    change — which is the only way one text stays true of two clients at once.
    A section that omitted a key would crash whichever client indexed it."""
    await sign_in(client, await new_user("Ada"))

    for section in (await _read(client))["disclosure"]["sections"]:
        assert section["heading"], section["key"]
        assert isinstance(section["paragraphs"], list), section["key"]
        assert isinstance(section["items"], list), section["key"]
        assert section["tone"] in {"neutral", "thesis", "caveat"}, section["key"]
        for item in section["items"]:
            assert item["title"] and item["body"], section["key"]


async def test_the_half_that_takes_something_back_is_marked_for_both_clients(client, new_user, sign_in):
    """`does_not` is the section this page exists for, and `tone` is how a
    client is told not to render it as quietly as the rest. Sent as meaning
    rather than as styling: a server shipping CSS classes would be deciding
    Android's layout from Python."""
    await sign_in(client, await new_user("Ada"))

    sections = {s["key"]: s for s in (await _read(client))["disclosure"]["sections"]}

    assert sections["does_not"]["tone"] == "caveat"
    assert sections["does_not"]["items"], "the caveats are the point of the page"


async def test_the_copy_never_carries_markup(client, new_user, sign_in):
    """Both clients render these as TEXT. That is what lets the operator's
    `welcome_intro` go through the same path without becoming a hole an
    admin-supplied string could make a claim through — so the code-owned copy
    must not quietly rely on markup either."""
    await sign_in(client, await new_user("Ada"))

    page = (await _read(client))["disclosure"]
    blobs = [page["title"], page["lede"], page["footer"]]
    for section in page["sections"]:
        blobs += [section["heading"], *section["paragraphs"]]
        blobs += [v for item in section["items"] for v in (item["title"], item["body"])]

    assert not [b for b in blobs if "<" in b or "&" in b]
