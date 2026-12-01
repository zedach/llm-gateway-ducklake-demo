"""Fixtures for tests that need the stack up (`docker compose up -d`, then `docker compose wait superset-init`)."""
import json
import os
import subprocess
import time

import pytest

from gateway_demo import config, flight
from gateway_demo.mcp import MCPClient

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def compose(*args: str, timeout: int = 900) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", "compose", *args], cwd=ROOT, capture_output=True, text=True, timeout=timeout)


class Stack:
    def __init__(self, credentials: dict):
        self.credentials = credentials

    def password(self, principal: str) -> str:
        return self.credentials[principal]["password"]

    def sql(self, principal: str, query: str, branch: str | None = None, retry_for: float = 120) -> list[tuple]:
        """Run one statement. The traffic generator and the LiteLLM sink write to the stack all the
        time, so a write can lose a commit race ("concurrent write conflict", nothing written): such
        transient errors are retried for `retry_for` seconds, as the seed does. Refusals such as
        "lacks grants" are not transient and raise at once."""
        with flight.connect(principal, self.password(principal), branch=branch) as conn:
            return flight.query(conn, query, retry_for=retry_for)

    def mcp(self, principal: str = "agent") -> MCPClient:
        return MCPClient(self.credentials[principal]["pat"])

    def eventually(self, check, timeout: float = 120, interval: float = 3):
        """Retry `check` until it returns a truthy value or raises no AssertionError."""
        deadline = time.time() + timeout
        while True:
            try:
                result = check()
                if result is None or result:
                    return result
            except AssertionError:
                if time.time() > deadline:
                    raise
            if time.time() > deadline:
                raise AssertionError(f"condition not met within {timeout}s")
            time.sleep(interval)


@pytest.fixture(scope="session")
def stack() -> Stack:
    path = os.environ.get("DEMO_CREDENTIALS", os.path.join(ROOT, ".demo", "credentials.json"))
    if not os.path.exists(path):
        pytest.fail("stack not up: .demo/credentials.json missing (run docker compose up -d, then docker compose wait superset-init)")
    with open(path) as f:
        return Stack(json.load(f))


@pytest.fixture(scope="session")
def catalog() -> str:
    return config.CATALOG


def require_current_seed(stack) -> None:
    """Anomalies are seeded for the day before the seed ran; skip checks that need them once a
    UTC midnight has passed since then."""
    from datetime import datetime, timedelta, timezone

    last = stack.sql("ops", f"SELECT max(request_day) FROM {config.CATALOG}.telemetry.llm_requests WHERE client_source = 'seed'")[0][0]
    if last != datetime.now(timezone.utc).date() - timedelta(1):
        pytest.skip(f"the seed history ends {last}, not yesterday: run `docker compose down -v && docker compose up -d`, then `docker compose wait superset-init`, to re-seed")
