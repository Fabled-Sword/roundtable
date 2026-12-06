"""A space's own picture.

A group had a name and no face, which is why the rail's space heading was the
smallest text on screen labelling the most significant grouping in the app. The
upload deliberately mirrors a member's avatar — same field, same pipeline — so
what these pin down is mostly the part that ISN'T shared: who is allowed to
change how a space introduces itself to everybody else.
"""
import os
from io import BytesIO

import pytest
from werkzeug.datastructures import FileStorage


pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def _media_root(media_root):
    """Every test here uploads, so all of them want the shared fixture — see
    tests/conftest.py for why it is its own subdirectory."""
    return media_root


@pytest.fixture
async def owned_group(new_user, new_group, add_group_member, sign_in, client):
    owner = await new_user("Ada")
    await sign_in(client, owner)
    group = await new_group("Hollow Ridge")
    # Ownership is a membership row, not a column on the group.
    await add_group_member(group, owner, "owner")
    return group, owner


async def test_a_new_space_has_no_picture(client, owned_group):
    group, _ = owned_group
    res = await client.get(f"/api/groups/{group.id}")
    assert res.status_code == 200, await res.get_json()
    assert (await res.get_json())["avatar_path"] is None


async def test_an_owner_can_give_the_space_a_picture(client, owned_group, png_upload):
    group, _ = owned_group
    res = await client.post(f"/api/groups/{group.id}/avatar", files={"file": png_upload()})
    assert res.status_code == 200, await res.get_json()
    body = await res.get_json()
    assert body["avatar_path"]
    # And it sticks, rather than only being echoed back.
    again = await (await client.get(f"/api/groups/{group.id}")).get_json()
    assert again["avatar_path"] == body["avatar_path"]


async def test_the_picture_reaches_the_room_list(client, owned_group, new_user, png_upload):
    """Where it is actually FOR. The rail heads a space's section with this, and
    it rides the room rather than needing a second request to draw a heading."""
    group, _ = owned_group
    # A space starts with no channels; creating one joins every space member,
    # so this is also what puts the space into the owner's room list at all.
    made = await client.post(f"/api/groups/{group.id}/channels", json={"name": "session-notes"})
    assert made.status_code in (200, 201), await made.get_json()
    up = await (await client.post(f"/api/groups/{group.id}/avatar", files={"file": png_upload()})).get_json()
    rooms = (await (await client.get("/api/chat/rooms")).get_json())["items"]
    channels = [r for r in rooms if r["group_id"] == str(group.id)]
    assert channels, "a space should have at least one channel"
    assert all(c["group_avatar_path"] == up["avatar_path"] for c in channels)


async def test_a_member_who_is_not_the_owner_is_refused(
    client, other_client, owned_group, new_user, sign_in, add_group_member, png_upload
):
    """A space's picture is how it introduces itself in everybody's rail, so it
    is not a member-level setting."""
    group, _ = owned_group
    member = await new_user("Boris")
    await add_group_member(group, member)
    await sign_in(other_client, member)
    res = await other_client.post(f"/api/groups/{group.id}/avatar", files={"file": png_upload()})
    assert res.status_code == 403


async def test_authorization_is_decided_before_the_upload_is_read(
    client, other_client, owned_group, new_user, sign_in
):
    """A stranger sending nothing at all still gets 403, not "no_file" — the
    cheap question is asked first, so no upload from someone with no business
    here is ever decoded."""
    group, _ = owned_group
    stranger = await new_user("Cass")
    await sign_in(other_client, stranger)
    res = await other_client.post(f"/api/groups/{group.id}/avatar")
    assert res.status_code == 403


async def test_sending_no_file_is_a_400(client, owned_group):
    group, _ = owned_group
    res = await client.post(f"/api/groups/{group.id}/avatar")
    assert res.status_code == 400
    assert (await res.get_json())["error"] == "no_file"


async def test_something_that_is_not_an_image_is_refused(client, owned_group):
    group, _ = owned_group
    junk = FileStorage(
        stream=BytesIO(b"this is not a picture"), filename="x.png", content_type="image/png"
    )
    res = await client.post(f"/api/groups/{group.id}/avatar", files={"file": junk})
    assert res.status_code == 400
    assert (await res.get_json())["error"] == "invalid_image"


def _stored_images(root) -> list[str]:
    """Every image file under the media root, however it is foldered."""
    return [
        name for _, _, names in os.walk(root) for name in names if name.endswith(".webp")
    ]


async def test_a_picture_costs_exactly_one_file(client, owned_group, media_root, png_upload):
    """One upload, one file: nothing is orphaned.

    The avatar routes used to ask the responsive pipeline for 320/800/1600 and
    keep only the 320 relpath, so every upload wrote three files and referenced
    one. Nothing surfaced it: the orphans had no row, so no listing could show
    them and no sweep could find them.
    """
    group, _ = owned_group
    res = await client.post(f"/api/groups/{group.id}/avatar", files={"file": png_upload(1200, 1200)})
    assert res.status_code == 200, await res.get_json()
    assert len(_stored_images(media_root)) == 1


async def test_changing_the_picture_retires_the_old_one(client, owned_group, media_root, png_upload):
    """A replaced avatar's file has nothing pointing at it the moment the column
    moves, and no row records that it ever existed — so it is unreclaimable
    unless the handler that orphaned it deletes it."""
    group, _ = owned_group
    first = await (
        await client.post(f"/api/groups/{group.id}/avatar", files={"file": png_upload(400, 400)})
    ).get_json()
    second = await (
        await client.post(f"/api/groups/{group.id}/avatar", files={"file": png_upload(500, 500)})
    ).get_json()
    assert second["avatar_path"] != first["avatar_path"]
    remaining = _stored_images(media_root)
    assert len(remaining) == 1
    assert remaining[0] in second["avatar_path"]
