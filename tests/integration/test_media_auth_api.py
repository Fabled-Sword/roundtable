"""Who may fetch a picture.

`/media/` was open. The reasoning was that a rendition's path is a uuid and
therefore unguessable — which is true, and which is not the same as private. The
address is durable, it sits in a `body_html` every member of the room can read,
and the moment it leaves this app by any route at all — a copied link, a
bookmark, a screenshot of a URL bar, a bug report — it works for anybody, with
no account, until the file is reaped.

"should definitely be authenticated no matter what".

The boundary is deliberately the COMMUNITY and not the room: an asset can be
referenced from any number of messages in any number of rooms, so a per-asset
audience is not derivable, and `/api/media/file/` already made the same call for
the same reason. These tests pin what was actually bought — no account, no
picture — rather than implying a stricter promise the code does not keep.
"""
import os
from datetime import datetime, timezone

import pytest

from roundtable.config import Config
from roundtable.models import async_session
from roundtable.models.user import User

pytestmark = pytest.mark.integration

RELPATH = "2026/08/deadbeef_800.webp"
# A one-pixel WebP is not needed; the route streams bytes off disk and the test
# is about who reaches them, not what they decode to.
BYTES = b"not-really-a-webp-but-served-verbatim"


@pytest.fixture(autouse=True)
def a_rendition_on_disk():
    path = os.path.join(Config.MEDIA_ROOT, RELPATH)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(BYTES)
    return RELPATH


async def test_a_stranger_gets_nothing(client):
    """The whole point. Holding the address is no longer holding the picture."""
    res = await client.get(f"/media/{RELPATH}")

    assert res.status_code == 401
    assert await res.get_data() != BYTES


async def test_a_signed_in_member_gets_the_picture(client, new_user, sign_in):
    await sign_in(client, await new_user("Ada"))

    res = await client.get(f"/media/{RELPATH}")

    assert res.status_code == 200
    assert await res.get_data() == BYTES


async def test_the_cache_stops_being_shareable(client, new_user, sign_in):
    """`public` on a route behind a session would let a shared cache hold a copy
    nobody checked a session against — which is the door this just closed,
    propped open again by a header. Still immutable: a member's own browser
    cache is as useful as it ever was, because renditions never mutate."""
    await sign_in(client, await new_user("Ada"))

    res = await client.get(f"/media/{RELPATH}")

    cache = res.headers["Cache-Control"]
    assert "private" in cache
    assert "public" not in cache
    assert "immutable" in cache


async def test_attachments_are_still_refused_here(client, new_user, sign_in):
    """Unchanged by the auth gate and worth keeping pinned: this route sets no
    disposition and guesses a type from the path, which is exactly what an
    uploaded file must never get. Its only address is the download route."""
    await sign_in(client, await new_user("Ada"))
    path = os.path.join(Config.MEDIA_ROOT, "2026/08/deadbeef.bin")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(b"<html>whatever</html>")

    res = await client.get("/media/2026/08/deadbeef.bin")

    assert res.status_code == 404


async def test_a_suspended_member_still_reaches_their_own_avatar(
    client, new_user, sign_in
):
    """`/media/` sits outside `/api/`, so `_confine_suspended_session` returns
    before it ever looks — and `exile_allows` admits it on purpose anyway,
    because the exile screen has to draw the member's own face. Adding the auth
    gate must not take that with it: a suspended session is still a session.

    The state is set on the row rather than driven through the moderator route,
    which needs a second signed-in client with two capabilities granted. What is
    under test is the new auth gate, not how somebody comes to be suspended.
    """
    ada = await new_user("Ada")
    await sign_in(client, ada)
    async with async_session() as db:
        user = await db.get(User, ada.id)
        user.suspended_at = datetime.now(timezone.utc)
        user.suspension_reason = "Rude"
        await db.commit()

    res = await client.get(f"/media/{RELPATH}")

    assert res.status_code == 200
