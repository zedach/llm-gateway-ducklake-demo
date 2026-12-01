"""The Superset image's qod dialect: token only, routing headers and the bearer token sent with it,
TLS certificates verified unless the URL says otherwise."""
import os
import sys

import pytest
from pyarrow import flight
from sqlalchemy.engine import make_url

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "images", "superset", "qod_superset"))

from qod_superset import dialect  # noqa: E402


class RecordingFlightClient:
    instances = []

    def __init__(self, url, **kwargs):
        self.url, self.kwargs = url, kwargs
        RecordingFlightClient.instances.append(self)

    def authenticate_basic_token(self, user, password, options=None):
        self.auth = (user, password, options)
        return (b"authorization", b"Bearer test")


@pytest.fixture
def client_for(monkeypatch):
    monkeypatch.setattr(flight, "FlightClient", RecordingFlightClient)
    RecordingFlightClient.instances.clear()

    def build(query: str):
        dialect.QoDDialect().create_connect_args(make_url(f"qod://qod:31338?tenant=acme&pool=bi&token=abc.def.ghi{query}"))
        return RecordingFlightClient.instances[-1]
    return build


def test_tls_verifies_certificates_by_default(client_for):
    c = client_for("&tls=true")
    assert c.url == "grpc+tls://qod:31338"
    assert "disable_server_verification" not in c.kwargs


def test_only_explicit_tls_verify_false_disables_verification(client_for):
    assert client_for("&tls=true&tls_verify=false").kwargs == {"disable_server_verification": True}
    assert "disable_server_verification" not in client_for("&tls=true&tls_verify=true").kwargs


def test_plain_grpc_without_tls(client_for):
    c = client_for("")
    assert c.url == "grpc+tcp://qod:31338" and c.kwargs == {}


def test_branch_routing_header_sent_with_the_bearer_token(monkeypatch):
    # the branch preview connection: qod://qod:31338?tenant=acme&pool=bi&branch=... with a token
    monkeypatch.setattr(flight, "FlightClient", RecordingFlightClient)
    RecordingFlightClient.instances.clear()
    url = "qod://qod:31338?tenant=acme&pool=bi&branch=agent-attribution-fix&token=abc.def.ghi"
    client = dialect.QoDDialect().create_connect_args(make_url(url))[0][0]
    assert not hasattr(RecordingFlightClient.instances[-1], "auth"), "no Basic handshake with a token"
    headers = client.headers
    assert (b"branch", b"agent-attribution-fix") in headers
    assert (b"tenant", b"acme") in headers and (b"pool", b"bi") in headers
    assert (b"authorization", b"Bearer abc.def.ghi") in headers


def test_bearer_token_instead_of_a_password(client_for, monkeypatch):
    monkeypatch.setattr(flight, "FlightClient", RecordingFlightClient)
    RecordingFlightClient.instances.clear()
    args = dialect.QoDDialect().create_connect_args(make_url("qod://qod:31338?tenant=acme&pool=bi&token=abc.def.ghi"))
    client = args[0][0]
    assert not hasattr(RecordingFlightClient.instances[-1], "auth"), "no Basic handshake with a token"
    assert (b"authorization", b"Bearer abc.def.ghi") in client.headers
    assert (b"tenant", b"acme") in client.headers and (b"pool", b"bi") in client.headers


@pytest.mark.parametrize("userinfo", ["", "ops:secret@"], ids=["nothing", "password"])
def test_a_url_without_a_token_is_refused_with_the_reason(userinfo):
    url = make_url(f"qod://{userinfo}qod:31338?tenant=acme&pool=bi")
    with pytest.raises(ValueError, match="token"):
        dialect.QoDDialect().create_connect_args(url)
