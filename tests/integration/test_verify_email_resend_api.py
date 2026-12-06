"""Asking for another verification link.

Registration mints exactly one and it lasts a day. Until this endpoint existed,
an account whose mail went to spam — or whose day ran out — had no self-serve
way back; an admin had to edit the row.

The interesting property is not that it sends mail. It is that **what it does
and what it says are decoupled**: the answer is identical for an address with no
account, an address already verified, and an address that just received a link,
because anything else would let an unauthenticated caller ask who is a member
here. So every test below asserts the response AND the action separately.
"""
import pytest

from roundtable.models import async_session
from roundtable.models.user import User

pytestmark = pytest.mark.integration


@pytest.fixture
def sent(monkeypatch):
    """Records who a verification link was actually mailed to.

    Patched at the point of use rather than at the SMTP client, so the test is
    about this endpoint's decision and not about mail delivery — which in CI has
    no SMTP configured and would quietly no-op either way, hiding the difference
    this whole file is about.
    """
    addresses: list[str] = []

    async def _record(to, display_name, verify_url):
        addresses.append(to)

    monkeypatch.setattr("roundtable.auth.native.send_verify_email", _record)
    return addresses


async def _unverified(new_user, name: str = "Unverified") -> User:
    user = await new_user(name)
    async with async_session() as db:
        row = await db.get(User, user.id)
        row.email_verified = False
        await db.commit()
    return user


async def _resend(client, email: str):
    return await client.post("/api/auth/verify-email/resend", json={"email": email})


async def test_an_unverified_account_gets_another_link(client, new_user, sent):
    user = await _unverified(new_user)

    res = await _resend(client, user.email)

    assert res.status_code == 200
    assert sent == [user.email]


async def test_an_address_we_have_never_seen_looks_exactly_the_same(client, sent):
    """The whole point. This endpoint needs no session, so a caller able to tell
    "no such account" from "link sent" could enumerate the membership."""
    res = await _resend(client, "nobody@example.test")

    assert res.status_code == 200
    assert (await res.get_json())["status"] == "ok"
    assert sent == []


async def test_an_account_already_verified_looks_the_same_too(client, new_user, sent):
    """`new_user` is verified. A second confirmation to somebody already in is a
    message that can only confuse, and a link that would verify the verified."""
    user = await new_user("Already In")

    res = await _resend(client, user.email)

    assert res.status_code == 200
    assert sent == []


async def test_the_address_is_matched_case_insensitively(client, new_user, sent):
    """Emails are stored lowercased at registration. Someone retyping their
    address with a capital would otherwise get the silent no-account path and no
    way to tell why nothing arrived."""
    user = await _unverified(new_user)

    res = await _resend(client, user.email.upper())

    assert res.status_code == 200
    assert sent == [user.email]


async def test_the_fourth_request_for_one_address_is_refused_with_a_wait(
    client, new_user, sent
):
    """Every call sends mail, so an unmetered resend button is a mail-bomb aimed
    at whatever address you type. Three an hour, then a number to wait on —
    the client renders it, so it has to be in the body."""
    user = await _unverified(new_user)

    for _ in range(3):
        assert (await _resend(client, user.email)).status_code == 200

    refused = await _resend(client, user.email)

    assert refused.status_code == 429
    body = await refused.get_json()
    assert body["error"] == "rate_limited"
    assert body["retry_after"] > 0
    # Refused before the send, not after it: the budget exists to stop the mail.
    assert len(sent) == 3


async def test_the_limit_is_per_address_not_per_caller(client, new_user, sent):
    """Otherwise one person exhausting their own budget would lock everybody
    behind the same NAT out of their own account recovery."""
    ana = await _unverified(new_user, "Ana")
    boris = await _unverified(new_user, "Boris")

    for _ in range(3):
        assert (await _resend(client, ana.email)).status_code == 200
    assert (await _resend(client, ana.email)).status_code == 429

    assert (await _resend(client, boris.email)).status_code == 200
    assert sent[-1] == boris.email
