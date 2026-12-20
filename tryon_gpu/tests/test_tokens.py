import pytest

from tryon_gpu import tokens

SECRET = tokens.derive_secret("k")


def test_round_trip() -> None:
    token = tokens.issue(SECRET, "abc", 1000)
    assert tokens.verify(SECRET, token, 999.0) == "abc"


def test_expired() -> None:
    token = tokens.issue(SECRET, "abc", 1000)
    with pytest.raises(tokens.InvalidToken, match="expired"):
        tokens.verify(SECRET, token, 1000.0)


@pytest.mark.parametrize("token", ["", "abc", "abc.1000", "abc.x.sig", "a.b.c.d"])
def test_malformed(token: str) -> None:
    with pytest.raises(tokens.InvalidToken, match="malformed"):
        tokens.verify(SECRET, token, 0.0)


def test_tampered_session_or_expiry() -> None:
    sid, exp, sig = tokens.issue(SECRET, "abc", 1000).split(".")
    for forged in (f"abd.{exp}.{sig}", f"{sid}.9999.{sig}"):
        with pytest.raises(tokens.InvalidToken, match="bad signature"):
            tokens.verify(SECRET, forged, 0.0)


def test_other_key_rejected() -> None:
    token = tokens.issue(tokens.derive_secret("other"), "abc", 1000)
    with pytest.raises(tokens.InvalidToken, match="bad signature"):
        tokens.verify(SECRET, token, 0.0)
