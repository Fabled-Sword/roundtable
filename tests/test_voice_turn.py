"""TURN credential minting — the coturn use-auth-secret derivation.

Security-sensitive token crypto, so it's pinned (light, per the testing-light
rule): the credential must be the exact HMAC coturn will re-derive, and it must
change with the expiry so a captured pair can't be replayed past its window.
"""
import base64
import hashlib
import hmac

from roundtable.voice.routes import make_turn_credential


def test_make_turn_credential_format_and_hmac():
    username, credential = make_turn_credential("s3cret", "user-1", 3600, 1000)
    assert username == "4600:user-1"  # expiry (now+ttl) : identity
    expected = base64.b64encode(
        hmac.new(b"s3cret", b"4600:user-1", hashlib.sha1).digest()
    ).decode()
    assert credential == expected


def test_make_turn_credential_varies_with_expiry():
    u1, c1 = make_turn_credential("s", "u", 10, 100)
    u2, c2 = make_turn_credential("s", "u", 10, 200)
    assert u1 != u2 and c1 != c2  # different window → different username + HMAC
