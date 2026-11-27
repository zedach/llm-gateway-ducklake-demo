"""Superset users reach QoD as their mapped principal, with a short-lived signed token."""
import base64
import hashlib
import hmac
import json
import os
import sys

import pytest
from sqlalchemy.engine import make_url

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "images", "superset", "qod_superset"))

from qod_superset import identity  # noqa: E402

SECRET = "test-secret-with-at-least-32-characters!!"


def decode(token: str) -> dict:
    head, payload, sig = token.split(".")
    expected = base64.urlsafe_b64encode(hmac.new(SECRET.encode(), f"{head}.{payload}".encode(), hashlib.sha256).digest()).rstrip(b"=")
    assert sig.encode() == expected, "bad signature"
    assert json.loads(base64.urlsafe_b64decode(head + "==")) == {"alg": "HS256", "typ": "JWT"}
    return json.loads(base64.urlsafe_b64decode(payload + "=="))


def test_parse_principals():
    assert identity.parse_principals("admin:analyst, support_lead:support_lead,ops:ops") == {
        "admin": "analyst", "support_lead": "support_lead", "ops": "ops"}


def test_token_names_the_principal_and_expires():
    claims = decode(identity.sign_token("support_lead", SECRET, ttl=300, now=1_000))
    assert claims == {"sub": "support_lead", "iat": 1_000, "exp": 1_300}


def test_mutator_signs_for_the_mapped_principal():
    mutate = identity.make_mutator({"support_lead": "support_lead", "admin": "analyst"}, SECRET)
    url, params = mutate(make_url("qod://qod:31338?tenant=acme&pool=bi"), {"x": 1}, "admin", None, None)
    assert params == {"x": 1}
    assert url.query["tenant"] == "acme" and decode(url.query["token"])["sub"] == "analyst"


def test_mutator_refuses_an_unmapped_user():
    mutate = identity.make_mutator({"admin": "analyst"}, SECRET)
    with pytest.raises(PermissionError, match="no QoD principal"):
        mutate(make_url("qod://qod:31338?tenant=acme&pool=bi"), {}, "mallory", None, None)
    with pytest.raises(PermissionError):
        mutate(make_url("qod://qod:31338?tenant=acme&pool=bi"), {}, None, None, None)


def test_mutator_leaves_other_connections_alone():
    mutate = identity.make_mutator({"admin": "analyst"}, SECRET)
    pg = make_url("postgresql://u:p@db/superset")
    assert mutate(pg, {}, "admin", None, None)[0] is pg
    with_password = make_url("qod://svc:pw@qod:31338?tenant=acme&pool=bi")
    assert mutate(with_password, {}, "admin", None, None)[0] is with_password
