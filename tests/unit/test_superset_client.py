"""The Superset API client retries when Superset rate-limits it (429)."""
import json

import pytest

from bootstrap.superset import Superset


class FakeResponse:
    def __init__(self, status: int, body: dict | None = None, headers: dict | None = None):
        self.status_code = status
        self.headers = headers or {}
        self.text = json.dumps(body or {})
        self.content = self.text.encode()

    def json(self):
        return json.loads(self.text)


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = 0

    def request(self, method, path, **kw):
        self.calls += 1
        return self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]


def client(responses):
    waits = []
    ss = Superset("http://superset", http=FakeSession(responses), sleep=waits.append)
    return ss, waits


def test_call_retries_on_429():
    ss, waits = client([FakeResponse(429), FakeResponse(429), FakeResponse(200, {"id": 7})])
    assert ss.call("PUT", "/api/v1/dashboard/2") == {"id": 7}
    assert waits == [0.5, 1.0]
    assert ss.http.calls == 3


def test_call_honors_retry_after():
    ss, waits = client([FakeResponse(429, headers={"Retry-After": "3"}), FakeResponse(200, {"ok": True})])
    assert ss.call("GET", "/api/v1/chart/") == {"ok": True}
    assert waits == [3.0]


def test_call_gives_up_after_the_last_attempt():
    ss, waits = client([FakeResponse(429)])
    with pytest.raises(RuntimeError, match="429"):
        ss.call("PUT", "/api/v1/dashboard/2")
    assert ss.http.calls == 6
    assert waits == [0.5, 1.0, 2.0, 4.0, 8.0]


def test_call_does_not_retry_other_errors():
    ss, waits = client([FakeResponse(500, {"message": "boom"})])
    with pytest.raises(RuntimeError, match="500"):
        ss.call("GET", "/api/v1/chart/")
    assert ss.http.calls == 1 and waits == []
