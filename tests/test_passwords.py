from roundtable.auth.passwords import hash_password, verify_password


def test_round_trip():
    h = hash_password("hunter2hunter2")
    assert verify_password("hunter2hunter2", h) is True
    assert verify_password("wrong", h) is False


def test_hash_is_not_plaintext():
    h = hash_password("hunter2hunter2")
    assert "hunter2" not in h
