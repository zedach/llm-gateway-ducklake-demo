from datetime import date, datetime, timezone, timedelta

import pytest

from tests.stack.conftest import compose, require_current_seed

C = "acme_gateway"


def run_cycle():
    result = compose("exec", "-T", "starflow", "/project-src/run.sh", "once", timeout=600)
    assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-3000:]


def test_tables_refreshed(stack):
    run_cycle()
    for table in ("daily_team_spend", "budget_burn"):
        assert stack.sql("analyst", f"SELECT count(*) FROM {C}.analytics.{table}")[0][0] > 0, table
    today = datetime.now(timezone.utc).date()
    rows = stack.sql("analyst", f"SELECT team_id, budget_usd, projected_month_end FROM {C}.analytics.budget_burn "
                                f"WHERE month = DATE '{today.replace(day=1)}' ORDER BY team_id")
    assert [r[0] for r in rows] == ["data", "product", "support"]
    over = {team: projected > budget for team, budget, projected in rows}
    assert over == {"data": False, "product": False, "support": True}


def test_live_rows_reach_daily_team_spend(stack):
    run_cycle()
    assert stack.sql("analyst", f"SELECT sum(live_requests) > 0 FROM {C}.analytics.daily_team_spend") == [(True,)]


def test_anomalies_for_yesterday(stack):
    require_current_seed(stack)
    last_seed_day = datetime.now(timezone.utc).date() - timedelta(1)
    rows = stack.sql("analyst", f"SELECT api_key_alias, team_id FROM {C}.analytics.cost_anomalies "
                                f"WHERE request_day = DATE '{last_seed_day}' ORDER BY 1")
    assert rows == [("data-batch-1", "data"), ("support-agent-1", "support")]


def test_unattributed_spend_present(stack):
    rows = stack.sql("analyst", f"SELECT sum(spend) FROM {C}.analytics.daily_team_spend WHERE team_id = 'unattributed'")
    assert rows[0][0] > 0


def test_cycle_after_restart(stack):
    """A lock left by a stop mid-cycle does not block the runner after a restart."""
    import os
    import time
    interval = int(os.environ.get("STARFLOW_INTERVAL_SEC", "120"))
    assert compose("exec", "-T", "starflow", "mkdir", "-p", "/tmp/starflow-cycle.lock").returncode == 0
    since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    assert compose("restart", "starflow").returncode == 0

    def cycled():
        logs = compose("logs", "--since", since, "starflow").stdout
        return "[starflow] cycle" in logs and "status=0" in logs
    stack.eventually(cycled, timeout=interval + 60, interval=5)


def test_health_fails_without_a_recent_cycle():
    """The health check reads unhealthy when no cycle has succeeded for 3 x the interval."""
    # Right after a (re)start, run.sh deletes the marker and the loop's first cycle has not
    # finished yet, so the check reads unhealthy: run a cycle first instead of relying on the loop.
    run_cycle()
    assert compose("exec", "-T", "starflow", "/project-src/run.sh", "health").returncode == 0
    old = compose("exec", "-T", "starflow", "sh", "-c",
                  "touch -d '@0' /tmp/starflow-cycle-ok && /project-src/run.sh health")
    assert old.returncode != 0
    run_cycle()  # a successful cycle makes it healthy again
    assert compose("exec", "-T", "starflow", "/project-src/run.sh", "health").returncode == 0
