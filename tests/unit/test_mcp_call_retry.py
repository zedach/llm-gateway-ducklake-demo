"""call_retry waits out the refusals a branch's pool gives while it starts, and returns the others."""
import pytest

from gateway_demo import mcp
from gateway_demo.mcp import MCPClient

NO_FALLBACK = "no fallback node available after a transient failure: cannot connect to the Quack node"


def client_replying(replies):
    """An MCPClient that answers call() from a list, without connecting to anything."""
    client = object.__new__(MCPClient)
    calls = []

    def call(tool, **arguments):
        calls.append(tool)
        return replies[min(len(calls), len(replies)) - 1]

    client.call = call
    return client, calls


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(mcp.time, "sleep", lambda _seconds: None)


def test_retries_while_the_branch_pool_cannot_be_reached():
    client, calls = client_replying([(False, NO_FALLBACK), (False, NO_FALLBACK), (True, "done")])

    assert client.call_retry("run_sql", sql="SELECT 1") == (True, "done")
    assert len(calls) == 3


def test_returns_a_refusal_that_is_not_transient_at_once():
    refusal = "access denied: write_requires_branch"
    client, calls = client_replying([(False, refusal), (True, "done")])

    assert client.call_retry("run_sql", sql="UPDATE t SET a = 1") == (False, refusal)
    assert len(calls) == 1


def test_gives_up_when_the_pool_stays_unreachable(monkeypatch):
    clock = iter([0, 1, 1000])
    monkeypatch.setattr(mcp.time, "time", lambda: next(clock))
    client, calls = client_replying([(False, NO_FALLBACK)])

    assert client.call_retry("run_sql", timeout=180, sql="SELECT 1") == (False, NO_FALLBACK)
    assert len(calls) == 2
