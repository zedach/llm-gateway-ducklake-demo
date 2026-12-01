"""The p95 latency and error rate chart covers the last 30 days, as its title says, without cutting
the other charts of its dataset, and `docker compose up -d` brings an existing stack's chart up to date."""
import json
from datetime import date, timedelta

import duckdb

from bootstrap.superset import build_dashboards, datasets_need_setup
from tests.unit.test_dashboard_rolling_window import FakeSuperset, apply, template

WINDOW = "request_day >= current_date - 30"


def chart(tpl: dict, key: str) -> dict:
    return next(c for c in tpl["charts"] if c["key"] == key)


def test_latency_chart_keeps_the_last_30_days_only():
    today = date(2026, 12, 1)
    tpl = template()
    latency = chart(tpl, "latency_errors")
    con = duckdb.connect()
    con.execute("ATTACH ':memory:' AS acme_gateway")
    con.execute("CREATE SCHEMA acme_gateway.analytics")
    con.execute("CREATE TABLE acme_gateway.analytics.daily_team_spend (request_day DATE, team_id VARCHAR, "
                "model_group VARCHAR, provider VARCHAR, requests BIGINT, prompt_tokens BIGINT, "
                "completion_tokens BIGINT, spend DOUBLE, errors BIGINT, p95_latency_ms DOUBLE, live_requests BIGINT)")
    for days_ago in (0, 1, 30, 31):
        con.execute("INSERT INTO acme_gateway.analytics.daily_team_spend VALUES "
                    "(?, 'data', 'm', 'p', 1, 1, 1, 1.0, 0, 100.0, 0)", [today - timedelta(days_ago)])
    sql = tpl["datasets"][latency["dataset"]]["sql"]
    where = latency.get("where", "true").replace("current_date", f"DATE '{today}'")

    rows = con.execute(f"SELECT request_day FROM ({sql}) WHERE {where} ORDER BY request_day").fetchall()

    assert rows == [(today - timedelta(n),) for n in (30, 1, 0)]


def test_other_charts_of_the_dataset_keep_all_history():
    tpl = template()
    assert "WHERE" not in tpl["datasets"]["daily_team_spend"]["sql"]
    for key in ("requests_per_day", "tokens_per_day"):
        assert chart(tpl, key)["where"] == "request_day < current_date"


def test_existing_stack_gets_the_window_on_both_dashboards():
    former = template()
    chart(former, "latency_errors").pop("where", None)
    ss = FakeSuperset()
    apply(ss, former)
    ss.writes.clear()
    preview = build_dashboards(template(), {"qod": 1, "branch_preview": 2})[1]
    assert datasets_need_setup(ss, preview) is False

    apply(ss, template())

    assert not [w for w in ss.writes if w[0] == "POST" or "/dataset/" in w[1]]
    updated = [body for _, path, body in ss.writes if path.startswith("/api/v1/chart/")]
    assert len(updated) == 2
    for body in updated:
        assert [f["sqlExpression"] for f in json.loads(body["params"])["adhoc_filters"]] == [WINDOW]
        assert json.loads(body["query_context"])["queries"][0]["extras"]["where"] == f"({WINDOW})"
    name = chart(template(), "latency_errors")["name"]
    stored = {row["slice_name"]: row["params"] for row in ss.objects["chart"].values()}
    assert all(WINDOW in stored[n] for n in (name, f"{name} [branch preview]"))

    ss.writes.clear()
    apply(ss, template())
    assert all(path.startswith("/api/v1/dashboard/") for _, path, _ in ss.writes), ss.writes
