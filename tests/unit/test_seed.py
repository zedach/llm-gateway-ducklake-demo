import calendar
from collections import defaultdict
from datetime import date, timedelta

import pytest

from seed.generate import (PRICES, days_to_seed, generate_history, missing_budgets, missing_days, month_projection, price,
                           reference_rows)

TODAY = date(2026, 11, 18)


@pytest.fixture(scope="module")
def history():
    return generate_history(TODAY)


def test_history_is_deterministic(history):
    assert generate_history(TODAY) == history


def test_history_covers_30_days_ending_yesterday(history):
    assert {r["request_day"] for r in history} == {TODAY - timedelta(d) for d in range(1, 31)}


def test_rows_have_the_sink_columns(history):
    from seed.generate import REQUEST_COLUMNS
    assert all(tuple(r.keys()) == REQUEST_COLUMNS for r in history[:50])
    assert {r["client_source"] for r in history} == {"seed"}


def test_three_teams_and_unattributed_keys(history):
    assert {r["team_id"] for r in history} == {"data", "support", "product", None}
    assert {r["api_key_alias"] for r in history if r["team_id"] is None} == {"legacy-1", "legacy-2"}


def test_spend_positive_and_priced(history):
    for r in history:
        assert r["spend"] == price(r["model_group"], r["prompt_tokens"], r["completion_tokens"]) > 0


def test_providers_and_models(history):
    assert {r["provider"] for r in history} == {"anthropic", "openai"}
    assert {r["model_group"] for r in history} == set(PRICES)


def test_some_errors(history):
    errors = [r for r in history if r["status"] != "success"]
    assert 0 < len(errors) < len(history) * 0.1
    assert all(r["error_type"] for r in errors)


def daily_spend(history, alias):
    out = defaultdict(float)
    for r in history:
        if r["api_key_alias"] == alias:
            out[r["request_day"]] += r["spend"]
    return out


@pytest.mark.parametrize("alias,factor", [("data-batch-1", 5.0), ("support-agent-1", 3.0)])
def test_anomaly_yesterday(history, alias, factor):
    spend = daily_spend(history, alias)
    yesterday = TODAY - timedelta(1)
    baseline = sum(spend[yesterday - timedelta(d)] for d in range(1, 15)) / 14
    assert spend[yesterday] >= factor * baseline


def test_reference_rows():
    ref = reference_rows(TODAY)
    km = {r["api_key_alias"]: r for r in ref["key_team_map"]}
    assert km["legacy-1"]["team_id"] is None and km["legacy-1"]["owner_email"] == "ana@acme.example"
    assert km["legacy-2"]["team_id"] is None and km["legacy-2"]["owner_email"] == "ben@acme.example"
    people = {r["email"]: r["team_id"] for r in ref["people"]}
    assert people["ana@acme.example"] == "support" and people["ben@acme.example"] == "product"
    budgets = ref["team_budgets"]
    assert {(b["team_id"], b["month"]) for b in budgets} == {(t, TODAY.replace(day=1)) for t in ("data", "support", "product")}


@pytest.mark.parametrize("today", [date(2026, 11, 18), date(2026, 11, 1), date(2026, 11, 2), date(2026, 11, 3),
                                   date(2026, 11, 30), date(2026, 12, 31), date(2027, 2, 15)])
def test_budgets_put_support_over_and_others_under(today):
    """Projected month end (spend so far / days elapsed * days in month, the budget_burn
    formula) is over budget for support and under it for data and product."""
    history = generate_history(today)
    budgets = {b["team_id"]: b["budget_usd"] for b in reference_rows(today)["team_budgets"]}
    projected = month_projection(history, today)
    assert projected["support"] > budgets["support"]
    assert projected["data"] < budgets["data"]
    assert projected["product"] < budgets["product"]
    assert calendar.monthrange(today.year, today.month)[1] >= today.day


def test_missing_days():
    seeded = {TODAY - timedelta(d) for d in (1, 2, 5, 30, 31)}
    expected = [TODAY - timedelta(d) for d in range(30, 0, -1) if d not in (1, 2, 5, 30)]
    assert missing_days(seeded, TODAY) == expected
    assert missing_days(set(), TODAY) == [TODAY - timedelta(d) for d in range(30, 0, -1)]


def test_history_of_a_day_does_not_depend_on_the_run_day():
    """A day's rows are the same whichever day the seed runs, except on the incident day."""
    later = generate_history(TODAY + timedelta(3))
    day = TODAY - timedelta(10)
    assert [r for r in generate_history(TODAY) if r["request_day"] == day] == [r for r in later if r["request_day"] == day]


def test_days_to_seed_replaces_missing_and_changed_days(history):
    counts = {}
    for r in history:
        counts[r["request_day"]] = counts.get(r["request_day"], 0) + 1
    assert days_to_seed(counts, history) == []
    yesterday = TODAY - timedelta(1)
    partial = dict(counts)
    del partial[yesterday]
    partial[TODAY - timedelta(4)] -= 1
    assert days_to_seed(partial, history) == [TODAY - timedelta(4), yesterday]
    # the day after, yesterday's incident day is an ordinary day: its count changes, so it is re-seeded
    tomorrow = generate_history(TODAY + timedelta(1))
    assert yesterday in days_to_seed(counts, tomorrow) and TODAY in days_to_seed(counts, tomorrow)


def test_budgets_for_current_month():
    for today in (TODAY, date(2026, 12, 1), date(2027, 1, 15)):
        budgets = reference_rows(today)["team_budgets"]
        assert sorted((b["team_id"], b["month"]) for b in budgets) == [(t, today.replace(day=1)) for t in ("data", "product", "support")]
    existing = {("data", date(2026, 11, 1)), ("support", date(2026, 11, 1)), ("product", date(2026, 11, 1))}
    assert missing_budgets(existing, date(2026, 11, 20)) == []
    december = missing_budgets(existing, date(2026, 12, 2))
    assert sorted(b["team_id"] for b in december) == ["data", "product", "support"]
    assert {b["month"] for b in december} == {date(2026, 12, 1)}


@pytest.mark.parametrize("today", [date(2026, 11, 16) + timedelta(d) for d in range(7)])
@pytest.mark.parametrize("alias", ["data-batch-1", "support-agent-1"])
def test_anomalies_detected_every_weekday(today, alias):
    """As cost_anomalies.sql: yesterday's spend over the average daily spend of the 14 days
    before it (days with data), at least 3.0, whatever weekday yesterday is."""
    spend = daily_spend(generate_history(today), alias)
    yesterday = today - timedelta(1)
    window = [spend[yesterday - timedelta(d)] for d in range(1, 15) if spend.get(yesterday - timedelta(d))]
    assert len(window) >= 3
    assert spend[yesterday] / (sum(window) / len(window)) >= 3.0, (yesterday.strftime("%A"), spend[yesterday])
