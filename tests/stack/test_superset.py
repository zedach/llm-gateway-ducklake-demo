"""Superset dashboards over QoD, checked through Superset's REST API."""
import functools
import json
import os

import httpx
import pytest

from tests.stack.conftest import compose, require_current_seed

MAIN = "LLM gateway"
PREVIEW = "LLM gateway (branch preview)"
TITLES = {MAIN, PREVIEW}
CHARTS_PER_DASHBOARD = 8
PASSWORDS = {"admin": os.environ.get("SUPERSET_ADMIN_PASSWORD", "admin"),
             "support_lead": os.environ.get("SUPERSET_SUPPORT_LEAD_PASSWORD", "support-lead"),
             "ops": os.environ.get("SUPERSET_OPS_PASSWORD", "ops")}


def login(username: str) -> httpx.Client:
    client = httpx.Client(base_url=os.environ.get("SUPERSET_URL", "http://localhost:8088"), timeout=300)
    r = client.post("/api/v1/security/login", json={"username": username, "password": PASSWORDS[username], "provider": "db"})
    r.raise_for_status()
    client.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
    return client


@functools.cache
def admin_client() -> httpx.Client:
    return login("admin")


@pytest.fixture(scope="module")
def superset():
    return admin_client()


@pytest.fixture(scope="module")
def lead():
    return login("support_lead")


def dashboards(client) -> dict[str, int]:
    q = json.dumps({"page_size": 100})
    return {d["dashboard_title"]: d["id"] for d in client.get("/api/v1/dashboard/", params={"q": q}).json()["result"]}


def charts(client, dashboard_id: int) -> dict[str, int]:
    rows = client.get(f"/api/v1/dashboard/{dashboard_id}/charts").json()["result"]
    return {c["slice_name"]: c["id"] for c in rows}


def chart_data(client, chart_id: int) -> list[dict]:
    r = client.get(f"/api/v1/chart/{chart_id}/data/")
    assert r.status_code == 200, r.text[:800]
    return r.json()["result"][0]["data"]


def dashboard_chart_data(client, chart_id: int, dashboard_id: int) -> list[dict]:
    """A chart's data as the dashboard page asks for it: the saved query, with the dashboard named
    in the form data (a user holding only a dashboard role reads charts this way)."""
    qc = json.loads(admin_client().get(f"/api/v1/chart/{chart_id}").json()["result"]["query_context"])
    qc["form_data"].update({"dashboardId": dashboard_id, "slice_id": chart_id})
    r = client.post("/api/v1/chart/data", json=qc)
    assert r.status_code == 200, r.text[:800]
    return r.json()["result"][0]["data"]


def chart_by_prefix(client, dashboard_title: str, prefix: str) -> int:
    found = [cid for name, cid in charts(client, dashboards(client)[dashboard_title]).items() if name.startswith(prefix)]
    assert len(found) == 1, (prefix, found)
    return found[0]


def teams_in(rows: list[dict]) -> set:
    return {r["team_id"] for r in rows if "team_id" in r}


def test_dashboards_exist(superset):
    titles = dashboards(superset)
    assert TITLES <= set(titles)
    assert not {"LLM gateway (analyst)", "LLM gateway (support lead)"} & set(titles), "v1 dashboards left behind"
    for title in TITLES:
        assert len(charts(superset, titles[title])) == CHARTS_PER_DASHBOARD, title


def test_dashboard_layout_holds_every_chart(superset):
    dash = superset.get(f"/api/v1/dashboard/{dashboards(superset)[MAIN]}").json()["result"]
    layout = json.loads(dash["position_json"])
    placed = {v["meta"]["chartId"] for v in layout.values() if isinstance(v, dict) and v.get("type") == "CHART"}
    assert placed == set(charts(superset, dash["id"]).values())


def test_every_chart_returns_rows(superset, stack):
    require_current_seed(stack)  # the anomaly table has rows while the seed is current
    for name, chart_id in charts(superset, dashboards(superset)[MAIN]).items():
        def has_rows():
            assert chart_data(superset, chart_id), f"no rows: {name}"
        stack.eventually(has_rows, timeout=30)


def test_admin_sees_all_teams(superset):
    rows = chart_data(superset, chart_by_prefix(superset, MAIN, "Spend by team, last 30 days"))
    assert {"data", "support", "product", "unattributed"} <= teams_in(rows)


def test_support_lead_sees_only_support(lead, superset, stack):
    """support_lead opens the same dashboard; QoD returns only the support team's rows."""
    require_current_seed(stack)
    dash = dashboards(lead)[MAIN]
    for name, chart_id in charts(lead, dash).items():
        rows = stack.eventually(lambda: dashboard_chart_data(lead, chart_id, dash), timeout=30)
        assert teams_in(rows) <= {"support"}, name
    budget = dashboard_chart_data(lead, chart_by_prefix(lead, MAIN, "Spend this month vs budget"), dash)
    assert teams_in(budget) == {"support"}
    lead_requests = sum(r["Requests"] for r in dashboard_chart_data(lead, chart_by_prefix(lead, MAIN, "p95 latency"), dash))
    all_requests = sum(r["Requests"] for r in chart_data(superset, chart_by_prefix(superset, MAIN, "p95 latency")))
    assert 0 < lead_requests < all_requests


def test_no_cross_user_cache(superset, lead):
    dash = dashboards(superset)[MAIN]
    chart = chart_by_prefix(superset, MAIN, "Spend by team, last 30 days")
    assert len(teams_in(dashboard_chart_data(superset, chart, dash))) > 1
    assert teams_in(dashboard_chart_data(lead, chart, dash)) == {"support"}
    assert len(teams_in(dashboard_chart_data(superset, chart, dash))) > 1


def test_support_lead_cannot_open_the_branch_preview(lead, superset):
    assert PREVIEW not in dashboards(lead)
    preview, chart = dashboards(superset)[PREVIEW], chart_by_prefix(superset, PREVIEW, "Spend by team, last 30 days")
    assert lead.get(f"/api/v1/chart/{chart}/data/").status_code in (403, 404)
    qc = json.loads(superset.get(f"/api/v1/chart/{chart}").json()["result"]["query_context"])
    qc["form_data"].update({"dashboardId": preview, "slice_id": chart})
    assert lead.post("/api/v1/chart/data", json=qc).status_code in (403, 404)


def test_ops_opens_the_branch_preview():
    assert PREVIEW in dashboards(login("ops"))


def test_live_vs_seed_chart_separates_sources(superset):
    rows = chart_data(superset, chart_by_prefix(superset, MAIN, "Rows per day"))
    assert {r["source"] for r in rows} == {"seeded history", "live (LiteLLM -> sink -> QoD)"}


def test_superset_init_idempotent(superset):
    result = compose("run", "--rm", "superset-init")
    assert result.returncode == 0, result.stdout[-2000:] + result.stderr[-2000:]
    assert not [w for w in ("created", "updated", "removed") if w in result.stdout], result.stdout
    assert len([t for t in dashboards(superset) if t in TITLES]) == 2


def live_branches(stack) -> list[str]:
    from gateway_demo.qod_rest import QoDRest
    rest = QoDRest()
    rest.login("ops", stack.password("ops"), tenant="acme")
    rows = rest.get("/api/branch/tenant/acme/database/acme_gateway/branches")["branches"]
    return sorted(b["name"] for b in rows if b["status"] in ("open", "proposed"))


def test_no_leftover_branch(stack):
    from agent.replay import Scenario
    from agent.reset import reset
    reset()
    result = compose("run", "--rm", "superset-init")
    assert result.returncode == 0, result.stdout[-2000:]
    assert live_branches(stack) == []
    # mid-scenario: the agent's branch is left alone, and nothing else is created
    scenario = Scenario()
    try:
        assert all(r.ok for r in scenario.run(1, 2))
        result = compose("run", "--rm", "superset-init")
        assert result.returncode == 0, result.stdout[-2000:]
        assert live_branches(stack) == ["agent-attribution-fix"]
    finally:
        reset()
    assert live_branches(stack) == []


def test_setup_branch_is_discarded_even_on_error(stack):
    """The first-run path: superset-init's temporary branch is discarded in a finally."""
    from agent.reset import reset
    from bootstrap.superset import branch_for_setup
    reset()
    with pytest.raises(RuntimeError, match="setup failed"):
        with branch_for_setup():
            assert live_branches(stack) == ["agent-attribution-fix"]
            raise RuntimeError("setup failed")
    assert live_branches(stack) == []


def test_series_colors_consistent(superset):
    """Every dashboard built from the template gives each series the same color."""
    def colors(title):
        dash = superset.get(f"/api/v1/dashboard/{dashboards(superset)[title]}").json()["result"]
        return json.loads(dash["json_metadata"]).get("label_colors", {})
    budget_series = ("Spend so far (USD)", "Projected month end (USD)", "Budget (USD)")
    analyst, lead = colors(MAIN), colors(PREVIEW)
    assert all(analyst.get(s) for s in budget_series)
    assert {s: analyst[s] for s in budget_series} == {s: lead.get(s) for s in budget_series}
    assert len(set(analyst[s] for s in budget_series)) == 3


def test_daily_trends_exclude_the_current_day(superset):
    chart = chart_by_prefix(superset, MAIN, "Requests per day by model")
    params = json.loads(superset.get(f"/api/v1/chart/{chart}").json()["result"]["params"])
    assert any(f.get("sqlExpression") == "request_day < current_date" for f in params["adhoc_filters"])


def test_error_rate_is_a_percentage(superset):
    chart = chart_by_prefix(superset, MAIN, "p95 latency and error rate")
    params = json.loads(superset.get(f"/api/v1/chart/{chart}").json()["result"]["params"])
    assert params["column_config"]["Error rate"]["d3NumberFormat"] == ".2%"
