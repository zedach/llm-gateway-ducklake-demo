import pytest

from tests.stack.conftest import require_current_seed
from tests.stack.test_modeled_tables import run_cycle

C = "acme_gateway"
GOVERNED = ["telemetry.llm_requests", "analytics.daily_team_spend", "analytics.budget_burn",
            "analytics.cost_anomalies", "analytics.team_budgets", "analytics.key_team_map"]
MODELED = GOVERNED[1:4]


def teams(stack, principal, table):
    return [r[0] for r in stack.sql(principal, f"SELECT DISTINCT team_id FROM {C}.{table} ORDER BY 1")]


@pytest.mark.parametrize("table", GOVERNED)
def test_support_lead_sees_one_team(stack, table):
    if table == "analytics.cost_anomalies":
        require_current_seed(stack)
    # eventually: a Starflow refresh (TRUNCATE, then INSERT) can be caught in between
    stack.eventually(lambda: teams(stack, "support_lead", table) == ["support"], timeout=30)
    stack.eventually(lambda: len([t for t in teams(stack, "analyst", table) if t]) > 1, timeout=30)


def test_policy_survives_refresh(stack):
    run_cycle()
    require_current_seed(stack)  # cost_anomalies has rows only while the seed is current
    for table in MODELED:
        stack.eventually(lambda: teams(stack, "support_lead", table) == ["support"], timeout=30)


def test_support_lead_aggregates_only_support(stack):
    lead = stack.sql("support_lead", f"SELECT round(sum(spend), 6) FROM {C}.analytics.daily_team_spend")[0][0]
    analyst = stack.sql("analyst", f"SELECT round(sum(spend), 6) FROM {C}.analytics.daily_team_spend WHERE team_id = 'support'")[0][0]
    assert lead == analyst


def test_support_lead_cannot_read_ungoverned_tables(stack):
    with pytest.raises(Exception, match="lacks grants"):
        stack.sql("support_lead", f"SELECT count(*) FROM {C}.analytics.people")


@pytest.mark.parametrize("principal,table", [
    ("analyst", "analytics.key_team_map"),
    ("svc_starflow", "analytics.key_team_map"),
    ("svc_starflow", "telemetry.llm_requests"),
    ("svc_sink", "analytics.daily_team_spend"),
])
def test_writes_outside_grants_refused(stack, principal, table):
    with pytest.raises(Exception, match="lacks grants"):
        stack.sql(principal, f"DELETE FROM {C}.{table} WHERE false")
