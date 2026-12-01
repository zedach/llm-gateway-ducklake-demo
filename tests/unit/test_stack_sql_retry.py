"""The stack tests' sql helper retries a write that lost a commit race to the live writers, and
raises a refusal at once (tests that expect a refused write do not wait)."""
from contextlib import contextmanager

import pytest

from gateway_demo import flight
from tests.stack.conftest import Stack

CONFLICT = "IO: [FlightSQL] concurrent write conflict committing the transaction; retry the statement"
# the refusal's shape as measured on QoD (docs/spike-findings.md), for a write
REFUSAL = "access denied: svc_starflow lacks grants on acme_gateway.telemetry.llm_requests:write"


class FakeConnection:
    """A Flight SQL connection whose statements fail with the given errors, then return rows."""

    def __init__(self, errors, rows):
        self.errors = list(errors)
        self.rows = rows
        self.executed = []

    @contextmanager
    def cursor(self):
        yield self

    def execute(self, sql):
        self.executed.append(sql)
        if self.errors:
            raise Exception(self.errors.pop(0))  # ADBC raises several classes for the same cause

    def fetchall(self):
        return self.rows

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(flight.time, "sleep", lambda _seconds: None)


def stack_on(monkeypatch, conn):
    monkeypatch.setattr(flight, "connect", lambda *args, **kwargs: conn)
    return Stack({"ops": {"password": "fictive"}, "svc_starflow": {"password": "fictive"}})


def test_write_that_lost_a_commit_race_is_sent_again(monkeypatch):
    conn = FakeConnection([CONFLICT, CONFLICT], rows=[(42,)])
    stack = stack_on(monkeypatch, conn)

    assert stack.sql("ops", "DELETE FROM t WHERE day = DATE '2026-01-01'") == [(42,)]
    assert len(conn.executed) == 3


def test_refused_write_raises_at_once(monkeypatch):
    conn = FakeConnection([REFUSAL], rows=[])
    stack = stack_on(monkeypatch, conn)

    with pytest.raises(Exception, match="lacks grants"):
        stack.sql("svc_starflow", "DELETE FROM t WHERE false")
    assert len(conn.executed) == 1
