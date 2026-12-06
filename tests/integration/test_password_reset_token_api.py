"""Who a reset link is for.

The confirm form used to know nothing but the token: it couldn't say whose
password it was about to change, and a password manager had no username to file
the new password against, so it created a stray entry instead of updating the
one you already had. This endpoint answers that one question.

It is not a disclosure — the token is a signed grant over exactly this account,
so anyone who can call this can already set its password — and these tests hold
that line: a token this server didn't sign gets nothing.
"""
import pytest

from roundtable.auth.tokens import make_token
from roundtable.models import async_session
from roundtable.models.user import User

pytestmark = pytest.mark.integration


async def test_a_valid_token_names_the_account_it_belongs_to(client, new_user):
    user = await new_user("Ana")
    token = make_token("password_reset", user.id, ttl_seconds=3600)

    res = await client.get(f"/api/auth/password-reset/token?token={token}")

    assert res.status_code == 200
    assert (await res.get_json())["email"] == user.email


async def test_a_token_we_did_not_sign_gets_nothing(client):
    res = await client.get("/api/auth/password-reset/token?token=not-a-real-token")

    assert res.status_code == 400
    assert (await res.get_json())["error"] == "invalid_token"


async def test_no_token_is_the_same_refusal(client):
    """The view calls this before it has decided the link is usable, so the
    empty case has to land somewhere sane rather than 500."""
    res = await client.get("/api/auth/password-reset/token")

    assert res.status_code == 400


async def test_a_token_for_a_deleted_account_is_refused_not_crashed(client, new_user):
    """The signature can outlive the row. Reading `user.email` off a None was the
    obvious way for this to become a 500 in front of someone."""
    user = await new_user("Gone")
    token = make_token("password_reset", user.id, ttl_seconds=3600)
    async with async_session() as db:
        await db.delete(await db.get(User, user.id))
        await db.commit()

    res = await client.get(f"/api/auth/password-reset/token?token={token}")

    assert res.status_code == 400
