import json
import os

from gateway_demo import config
from gateway_demo.mcp import MCPClient
from tests.stack.conftest import ROOT, compose


def test_tenant_database_pool_exist(stack):
    assert stack.sql("ops", "SELECT 1") == [(1,)]
    assert stack.sql("ops", "SELECT current_database()") == [(config.CATALOG,)]


def test_every_principal_can_connect(stack):
    for principal in config.PRINCIPALS:
        assert stack.sql(principal, "SELECT 1") == [(1,)], principal


def test_schemas_exist(stack):
    rows = stack.sql("ops", f"SELECT schema_name FROM information_schema.schemata WHERE catalog_name = '{config.CATALOG}'")
    assert {"telemetry", "analytics"} <= {r[0] for r in rows}


def test_agent_cannot_write_main(stack):
    # QoD accepts personal access tokens on REST and MCP, not on Flight SQL: the agent's
    # branch-only token is exercised through the MCP run_sql tool.
    ok, text = stack.mcp("agent").call(
        "run_sql", database=config.CATALOG, pool=config.POOL,
        sql=f"CREATE TABLE {config.CATALOG}.analytics.t (x INT)")
    assert not ok
    assert "write_requires_branch" in text


def test_bootstrap_is_idempotent(stack):
    before = stack.credentials["agent"]["pat"]
    result = compose("run", "--rm", "bootstrap")
    assert result.returncode == 0, result.stdout[-2000:] + result.stderr[-2000:]
    assert "created" not in result.stdout, result.stdout
    with open(os.path.join(ROOT, ".demo", "credentials.json")) as f:
        creds = json.load(f)
    assert creds["agent"]["pat"] == before, "a valid agent token was replaced"
    ok, text = MCPClient(creds["agent"]["pat"]).call(
        "run_sql", database=config.CATALOG, pool=config.POOL, sql="SELECT 1")
    assert ok, text
