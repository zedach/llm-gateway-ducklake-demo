"""A stack left running into a new month: the seed has not written that month's budgets yet
(it runs at start only), so budget_burn carries each team's latest budget over."""
from datetime import date

import pytest

from seed.generate import insert_sql, reference_rows
from tests.unit.test_transforms import add, budget, db, run  # noqa: F401 - db is a fixture

NOV, DEC = date(2026, 11, 1), date(2026, 12, 1)


def amounts(rows):
    return {r["team_id"]: (r["month"], r["budget_usd"]) for r in rows}


def test_seeded_budgets_still_show_after_the_month_changes(db):
    seeded = reference_rows(date(2026, 11, 20))["team_budgets"]
    db.execute(insert_sql("acme_gateway.analytics.team_budgets", seeded))
    rows, _ = run(db, "budget_burn", DEC)
    assert len(rows) == 3
    assert amounts(rows) == {b["team_id"]: (DEC, b["budget_usd"]) for b in seeded}


def test_carried_budget_is_measured_against_the_new_month(db):
    budget(db, "data", NOV, 100.0)
    add(db, date(2026, 11, 30), "k1", "data", 50.0)
    add(db, DEC, "k1", "data", 2.0)
    r = run(db, "budget_burn", DEC)[0][0]
    assert (r["month"], r["days_elapsed"], r["days_in_month"]) == (DEC, 1, 31)
    assert r["spend_mtd"] == 2.0
    assert r["projected_month_end"] == pytest.approx(50.0 / 7 * 31)


def test_each_team_carries_its_own_latest_budget(db):
    budget(db, "data", date(2026, 10, 1), 100.0)
    budget(db, "data", NOV, 200.0)
    budget(db, "support", date(2026, 10, 1), 300.0)
    rows, _ = run(db, "budget_burn", date(2027, 1, 15))
    january = date(2027, 1, 1)
    assert len(rows) == 2
    assert amounts(rows) == {"data": (january, 200.0), "support": (january, 300.0)}


def test_current_month_budget_replaces_the_carried_one(db):
    budget(db, "data", NOV, 100.0)
    budget(db, "data", DEC, 400.0)
    rows, _ = run(db, "budget_burn", date(2026, 12, 2))
    assert len(rows) == 1 and amounts(rows) == {"data": (DEC, 400.0)}


def test_a_later_months_budget_is_not_used(db):
    budget(db, "data", DEC, 400.0)
    rows, _ = run(db, "budget_burn", date(2026, 11, 30))
    assert rows == []


def test_a_budget_dated_mid_month_counts_for_its_month(db):
    budget(db, "data", date(2026, 11, 15), 100.0)
    rows, _ = run(db, "budget_burn", date(2026, 11, 20))
    assert amounts(rows) == {"data": (NOV, 100.0)}


@pytest.mark.parametrize("order", [(100.0, 200.0), (200.0, 100.0)])
def test_duplicate_budgets_do_not_depend_on_row_order(db, order):
    for amount in order:
        budget(db, "data", NOV, amount)
    assert amounts(run(db, "budget_burn", date(2026, 11, 20))[0]) == {"data": (NOV, 200.0)}
