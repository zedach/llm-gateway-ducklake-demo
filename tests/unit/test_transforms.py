"""Run each Starflow transform's SQL with DuckDB on small in-memory fixture tables."""
import os
from datetime import date, timedelta

import duckdb
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SQL_DIR = os.path.join(ROOT, "starflow", "metadata", "transform", "analytics")


def transform_sql(name: str, ref_date: date) -> str:
    with open(os.path.join(SQL_DIR, f"{name}.sql")) as f:
        return f.read().replace("{{ref_date}}", ref_date.isoformat())


@pytest.fixture
def db():
    con = duckdb.connect()
    con.execute("ATTACH ':memory:' AS acme_gateway")
    con.execute("CREATE SCHEMA acme_gateway.telemetry; CREATE SCHEMA acme_gateway.analytics")
    con.execute("""CREATE TABLE acme_gateway.telemetry.llm_requests (
        request_id VARCHAR, request_day DATE, request_ts TIMESTAMP, api_key_hash VARCHAR,
        api_key_alias VARCHAR, team_id VARCHAR, end_user_id VARCHAR, model_group VARCHAR,
        deployment_model VARCHAR, provider VARCHAR, prompt_tokens BIGINT, completion_tokens BIGINT,
        cached_tokens BIGINT, spend DOUBLE, latency_ms DOUBLE, time_to_first_token_ms DOUBLE,
        cache_hit BOOLEAN, status VARCHAR, error_type VARCHAR, client_source VARCHAR)""")
    con.execute("CREATE TABLE acme_gateway.analytics.key_team_map (api_key_alias VARCHAR, owner_email VARCHAR, team_id VARCHAR)")
    con.execute("CREATE TABLE acme_gateway.analytics.team_budgets (team_id VARCHAR, month DATE, budget_usd DOUBLE)")
    return con


_n = 0


def add(con, day, alias, team, spend, source="seed", status="success", model="claude-haiku-4-5", latency=100.0):
    global _n
    _n += 1
    con.execute("INSERT INTO acme_gateway.telemetry.llm_requests (request_id, request_day, request_ts, api_key_alias, team_id, "
                "model_group, provider, prompt_tokens, completion_tokens, spend, latency_ms, status, client_source) "
                "VALUES (?, ?, ?, ?, ?, ?, 'anthropic', 10, 20, ?, ?, ?, ?)",
                [f"r{_n}", day, day, alias, team, model, spend, latency, status, source])


def run(con, name, ref_date):
    rel = con.sql(transform_sql(name, ref_date))
    return [dict(zip(rel.columns, row)) for row in rel.fetchall()], dict(zip(rel.columns, rel.types))


D = date(2026, 11, 10)


def test_daily_team_spend_columns(db):
    add(db, D, "k1", "data", 1.0)
    rows, types = run(db, "daily_team_spend", D)
    assert list(types) == ["request_day", "team_id", "model_group", "provider", "requests", "prompt_tokens",
                           "completion_tokens", "spend", "errors", "p95_latency_ms", "live_requests"]
    assert str(types["requests"]) == "BIGINT" and str(types["spend"]) == "DOUBLE"


def test_unattributed_resolved_by_map(db):
    add(db, D, "legacy-1", None, 2.0)
    add(db, D, "legacy-9", None, 3.0)
    db.execute("INSERT INTO acme_gateway.analytics.key_team_map VALUES ('legacy-1', 'ana@acme.example', 'support'), ('legacy-9', 'x@acme.example', NULL)")
    rows, _ = run(db, "daily_team_spend", D)
    by_team = {r["team_id"]: r["spend"] for r in rows}
    assert by_team == {"support": 2.0, "unattributed": 3.0}


def test_daily_counts_errors_and_live(db):
    add(db, D, "k1", "data", 1.0)
    add(db, D, "k1", "data", 1.0, status="failure")
    add(db, D, "k1", "data", 1.0, source="acme-traffic/1.0")
    rows, _ = run(db, "daily_team_spend", D)
    assert (rows[0]["requests"], rows[0]["errors"], rows[0]["live_requests"]) == (3, 1, 1)


def test_duplicate_request_ids_counted_once(db):
    for _ in range(2):
        db.execute("INSERT INTO acme_gateway.telemetry.llm_requests (request_id, request_day, api_key_alias, team_id, model_group, provider, spend, status, client_source) "
                   "VALUES ('dup', ?, 'k1', 'data', 'gpt-4o-mini', 'openai', 1.0, 'success', 'x')", [D])
    rows, _ = run(db, "daily_team_spend", D)
    assert rows[0]["requests"] == 1 and rows[0]["spend"] == 1.0


def budget(db, team, month, amount):
    db.execute("INSERT INTO acme_gateway.analytics.team_budgets VALUES (?, ?, ?)", [team, month, amount])


def test_budget_burn_day_one(db):
    first = date(2026, 11, 1)
    budget(db, "data", first, 100.0)
    add(db, first, "k1", "data", 2.0)
    add(db, first - timedelta(1), "k1", "data", 50.0)  # last month: not in spend_mtd
    rows, types = run(db, "budget_burn", first)
    r = rows[0]
    assert (r["days_elapsed"], r["days_in_month"]) == (1, 30)
    assert r["spend_mtd"] == 2.0
    assert str(types["days_elapsed"]) == "INTEGER"


def test_budget_burn_day_one_uses_trailing_week(db):
    first = date(2026, 11, 1)
    budget(db, "data", first, 200.0)
    for d in range(1, 8):
        add(db, first - timedelta(d), "k1", "data", 10.0)
    add(db, first - timedelta(8), "k1", "data", 500.0)  # outside the 7 days: ignored
    add(db, first, "k1", "data", 1.0)  # today so far: not part of the trailing rate
    r = run(db, "budget_burn", first)[0][0]
    assert r["projected_month_end"] == pytest.approx(10.0 * 30)
    assert r["projected_overrun_day"] == date(2026, 11, 20)  # 10 USD a day reaches 200 on day 20


def test_budget_burn_day_two_uses_trailing_week(db):
    second = date(2026, 11, 2)
    budget(db, "data", second.replace(day=1), 1000.0)
    for d in range(1, 8):
        add(db, second - timedelta(d), "k1", "data", 7.0)
    r = run(db, "budget_burn", second)[0][0]
    assert r["projected_month_end"] == pytest.approx(7.0 * 30)
    assert r["projected_overrun_day"] is None


def test_budget_burn_trailing_week_with_no_history(db):
    first = date(2026, 11, 1)
    budget(db, "data", first, 100.0)
    r = run(db, "budget_burn", first)[0][0]
    assert r["projected_month_end"] == 0.0 and r["projected_overrun_day"] is None


def test_budget_burn_day_three_uses_month_rate(db):
    third = date(2026, 11, 3)
    budget(db, "data", third.replace(day=1), 1000.0)
    for d in range(1, 8):
        add(db, third - timedelta(d + 2), "k1", "data", 100.0)  # last month: ignored from day 3
    for d in (1, 2, 3):
        add(db, date(2026, 11, d), "k1", "data", 3.0)
    r = run(db, "budget_burn", third)[0][0]
    assert r["days_elapsed"] == 3
    assert r["projected_month_end"] == pytest.approx(r["spend_mtd"] / 3 * 30) == pytest.approx(90.0)


def test_budget_burn_no_spend_yet(db):
    first = date(2026, 11, 1)
    budget(db, "data", first, 100.0)
    rows, _ = run(db, "budget_burn", first)
    assert rows[0]["spend_mtd"] == 0.0
    assert rows[0]["projected_month_end"] == 0.0
    assert rows[0]["projected_overrun_day"] is None


def test_budget_burn_last_day(db):
    last = date(2026, 11, 30)
    budget(db, "data", last.replace(day=1), 1000.0)
    add(db, date(2026, 11, 5), "k1", "data", 40.0)
    add(db, last, "k1", "data", 10.0)
    rows, _ = run(db, "budget_burn", last)
    assert rows[0]["projected_month_end"] == pytest.approx(rows[0]["spend_mtd"]) == pytest.approx(50.0)


def test_overrun_day(db):
    ref = date(2026, 11, 10)
    budget(db, "data", ref.replace(day=1), 100.0)
    for d in range(1, 11):
        add(db, date(2026, 11, d), "k1", "data", 5.0)
    rows, _ = run(db, "budget_burn", ref)
    assert rows[0]["spend_mtd"] == pytest.approx(50.0)
    assert rows[0]["projected_overrun_day"] == date(2026, 11, 20)


def test_no_overrun_when_projected_under(db):
    ref = date(2026, 11, 10)
    budget(db, "data", ref.replace(day=1), 1000.0)
    add(db, ref, "k1", "data", 5.0)
    rows, _ = run(db, "budget_burn", ref)
    assert rows[0]["projected_overrun_day"] is None


def test_budget_burn_ignores_future_rows_and_other_months(db):
    ref = date(2026, 11, 10)
    budget(db, "data", ref.replace(day=1), 100.0)
    budget(db, "data", date(2026, 10, 1), 100.0)
    add(db, date(2026, 11, 11), "k1", "data", 500.0)
    rows, _ = run(db, "budget_burn", ref)
    assert len(rows) == 1 and rows[0]["month"] == date(2026, 11, 1) and rows[0]["spend_mtd"] == 0.0


def history(db, alias, team, day, days, daily):
    for d in range(1, days + 1):
        add(db, day - timedelta(d), alias, team, daily)


@pytest.mark.parametrize("today_spend,kept", [(29.0, False), (30.0, True)])
def test_anomaly_threshold(db, today_spend, kept):
    ref = date(2026, 11, 18)
    history(db, "k1", "data", ref, 14, 10.0)
    add(db, ref, "k1", "data", today_spend)
    rows, _ = run(db, "cost_anomalies", ref)
    hits = [r for r in rows if r["request_day"] == ref]
    assert bool(hits) is kept
    if kept:
        assert hits[0]["ratio"] == pytest.approx(3.0) and hits[0]["baseline_avg"] == pytest.approx(10.0)


def test_anomaly_needs_three_days_of_history(db):
    ref = date(2026, 11, 18)
    history(db, "k1", "data", ref, 2, 1.0)
    add(db, ref, "k1", "data", 100.0)
    rows, _ = run(db, "cost_anomalies", ref)
    assert rows == []


def test_anomaly_covers_yesterday_and_today_only(db):
    ref = date(2026, 11, 18)
    history(db, "k1", "data", ref - timedelta(5), 14, 1.0)
    add(db, ref - timedelta(5), "k1", "data", 100.0)  # an old spike: not reported
    add(db, ref - timedelta(1), "k2", "support", 100.0)
    history(db, "k2", "support", ref - timedelta(1), 14, 1.0)
    rows, _ = run(db, "cost_anomalies", ref)
    assert [(r["request_day"], r["api_key_alias"], r["team_id"]) for r in rows] == [(ref - timedelta(1), "k2", "support")]
