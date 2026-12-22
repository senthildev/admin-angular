"""FirebaseIdentity.verify_token: local verification plus a short-lived revocation cache."""

from types import SimpleNamespace

import pytest

from app.core.exceptions import Unauthorized
from app.integrations.firebase import identity as identity_mod


class FakeAuth:
    class UserNotFoundError(Exception):
        pass

    def __init__(self):
        self.lookups = 0
        self.user = SimpleNamespace(tokens_valid_after_timestamp=0, disabled=False)

    def verify_id_token(self, token, check_revoked=False, clock_skew_seconds=0):
        assert check_revoked is False  # revocation is checked (and cached) by FirebaseIdentity
        if token == "bad":
            raise ValueError("malformed")
        return {"uid": "u1", "iat": 1_000}

    def get_user(self, uid):
        self.lookups += 1
        return self.user

    def revoke_refresh_tokens(self, uid):
        self.user.tokens_valid_after_timestamp = 2_000_000


@pytest.fixture
def ident():
    i = identity_mod.FirebaseIdentity.__new__(identity_mod.FirebaseIdentity)
    i.auth = FakeAuth()
    i._revocation = {}
    import threading
    i._lock = threading.Lock()
    return i


def test_revocation_lookup_is_cached(ident):
    assert ident.verify_token("t")["uid"] == "u1"
    ident.verify_token("t")
    ident.verify_token("t")
    assert ident.auth.lookups == 1


def test_revoke_takes_effect_immediately_on_this_instance(ident):
    ident.verify_token("t")
    ident.revoke_tokens("u1")
    with pytest.raises(Unauthorized) as e:
        ident.verify_token("t")
    assert e.value.code == "token_revoked"


def test_disabled_and_invalid(ident):
    with pytest.raises(Unauthorized) as e:
        ident.verify_token("bad")
    assert e.value.code == "invalid_token"
    ident.auth.user.disabled = True
    with pytest.raises(Unauthorized) as e:
        ident.verify_token("t")
    assert e.value.code == "account_disabled"


def test_cache_expires(ident, monkeypatch):
    ident.verify_token("t")
    monkeypatch.setattr(identity_mod, "REVOCATION_TTL_SECONDS", 0)
    ident.verify_token("t")
    assert ident.auth.lookups == 2
