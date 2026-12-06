import uuid

import pytest

from roundtable.auth.tokens import TokenError, make_token, verify_token


def test_round_trip():
    user_id = uuid.uuid4()
    token = make_token("verify_email", user_id, ttl_seconds=60)
    payload = verify_token("verify_email", token)
    assert payload["user_id"] == str(user_id)


def test_wrong_purpose_rejected():
    token = make_token("verify_email", uuid.uuid4(), ttl_seconds=60)
    with pytest.raises(TokenError):
        verify_token("password_reset", token)


def test_tampered_token_rejected():
    token = make_token("verify_email", uuid.uuid4(), ttl_seconds=60)
    with pytest.raises(TokenError):
        verify_token("verify_email", token + "x")
