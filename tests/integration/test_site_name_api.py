"""The community's own name.

It was a literal in the sidebar's template until 2026-08-19, so every instance
anyone stood up was called Roundtable. What matters now is that it behaves like
a NAME rather than like the brand colours it sits beside: blank clears a colour
back to the shipped default, and blank must NOT clear this — a community with no
name is not a state any surface can render.
"""
import pytest

pytestmark = pytest.mark.integration


@pytest.fixture
async def admin(new_user, sign_in, client):
    user = await new_user("Ada", is_admin=True)
    await sign_in(client, user)
    return user


async def _patch(client, **payload):
    return await client.patch("/api/admin/settings", json=payload)


async def test_a_fresh_instance_is_already_named(client, admin):
    """The setting arrives working. Nobody should have to name their
    community before the sidebar has a heading."""
    res = await client.get("/api/config")
    assert res.status_code == 200
    assert (await res.get_json())["site_name"] == "Roundtable"


async def test_an_admin_can_rename_the_community(client, admin):
    res = await _patch(client, site_name="Hollow Ridge")
    assert res.status_code == 200, await res.get_json()
    assert (await res.get_json())["site_name"] == "Hollow Ridge"
    # And it reaches the unauthenticated config, which is what the clients read.
    public = await (await client.get("/api/config")).get_json()
    assert public["site_name"] == "Hollow Ridge"


async def test_the_name_is_trimmed(client, admin):
    res = await _patch(client, site_name="  Hollow Ridge  ")
    assert (await res.get_json())["site_name"] == "Hollow Ridge"


async def test_a_blank_name_is_refused_rather_than_reset(client, admin):
    """The difference from the brand colours beside it. Blank there means "use
    the default"; blank here would mean renaming somebody's community back to
    ours because they cleared a field."""
    await _patch(client, site_name="Hollow Ridge")
    res = await _patch(client, site_name="   ")
    assert res.status_code == 400
    assert (await res.get_json())["error"] == "site_name_required"
    unchanged = await (await client.get("/api/config")).get_json()
    assert unchanged["site_name"] == "Hollow Ridge"


async def test_a_slogan_is_refused(client, admin):
    """The rail's heading sizes itself to the column and will shrink a paragraph
    to 12px rather than refuse it, so the refusal has to happen here."""
    res = await _patch(client, site_name="x" * 61)
    assert res.status_code == 400
    assert (await res.get_json())["error"] == "site_name_too_long"


async def test_saving_only_colours_leaves_the_name_alone(client, admin):
    """One card, one save button, two very different fields — a PATCH that omits
    site_name must not be read as clearing it."""
    await _patch(client, site_name="Hollow Ridge")
    res = await _patch(client, brand_accent="#123456")
    assert res.status_code == 200, await res.get_json()
    assert (await res.get_json())["site_name"] == "Hollow Ridge"


async def test_an_ordinary_member_cannot_rename_the_community(
    client, other_client, new_user, sign_in, admin
):
    member = await new_user("Boris")
    await sign_in(other_client, member)
    res = await other_client.patch("/api/admin/settings", json={"site_name": "Mine Now"})
    assert res.status_code in (401, 403)
