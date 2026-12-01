"""A carried budget says which month it comes from, and an existing budget_burn table gets the
column before anything writes or reads it."""
import contextlib
import json
import os
from datetime import date

import pytest
import yaml

from bootstrap import superset as bootstrap
from tests.unit.test_dashboard_rolling_window import FakeSuperset
from tests.unit.test_transforms import budget, db, run  # noqa: F401 - db is a fixture

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ALTER = "ALTER TABLE IF EXISTS analytics.budget_burn ADD COLUMN IF NOT EXISTS budget_month DATE"
NOV, DEC = date(2026, 11, 1), date(2026, 12, 1)


def dataset_sql() -> str:
    with open(os.path.join(ROOT, "superset", "dashboard_template.json")) as f:
        return json.load(f)["datasets"]["budget_burn_this_month"]["sql"]


def test_budget_month_is_the_month_the_budget_was_written_for(db):
    budget(db, "data", NOV, 100.0)
    budget(db, "support", DEC, 200.0)
    rows, types = run(db, "budget_burn", DEC)
    assert {r["team_id"]: r["budget_month"] for r in rows} == {"data": NOV, "support": DEC}
    assert str(types["budget_month"]) == "DATE"


def test_the_chart_labels_a_carried_budget_only(db):
    db.execute("CREATE TABLE acme_gateway.analytics.budget_burn (team_id VARCHAR, budget_usd DOUBLE, spend_mtd DOUBLE, "
               "projected_month_end DOUBLE, projected_overrun_day DATE, days_elapsed INTEGER, days_in_month INTEGER, "
               "month DATE, budget_month DATE)")
    for team, budget_month in (("data", NOV), ("product", None), ("support", DEC)):
        db.execute("INSERT INTO acme_gateway.analytics.budget_burn VALUES (?, 1, 1, 1, NULL, 1, 31, ?, ?)",
                   [team, DEC, budget_month])
    sql = dataset_sql().replace("current_date", f"DATE '{DEC}'")

    labels = [r[0] for r in db.execute(f"SELECT team_id FROM ({sql}) ORDER BY team_id").fetchall()]

    assert labels == ["data (November budget)", "product", "support"]


def test_the_transform_adds_the_column_before_writing():
    with open(os.path.join(ROOT, "starflow", "metadata", "transform", "analytics", "budget_burn.sl.yml")) as f:
        assert yaml.safe_load(f)["task"]["presql"] == [ALTER]


def test_superset_init_adds_the_column_before_reading_the_datasets(monkeypatch):
    run_sql = []
    monkeypatch.setattr(bootstrap.flight, "connect", lambda user, *a, **kw: contextlib.nullcontext(user))
    monkeypatch.setattr(bootstrap.flight, "query", lambda conn, sql, **kw: run_sql.append((conn, sql)))

    bootstrap.ensure_budget_month_column()

    assert run_sql == [("ops", ALTER.replace("analytics.", "acme_gateway.analytics."))]


@pytest.mark.parametrize("error, expected", [
    (None, True),
    ('Binder Error: Referenced column "budget_month" not found', False)])
def test_a_branch_forked_before_the_column_is_recognised(monkeypatch, error, expected):
    def query(conn, sql, **kw):
        if error:
            raise RuntimeError(error)
        return []
    monkeypatch.setattr(bootstrap.flight, "connect", lambda *a, branch=None, **kw: contextlib.nullcontext(branch))
    monkeypatch.setattr(bootstrap.flight, "query", query)
    assert bootstrap.branch_has_budget_month() is expected


def test_any_other_branch_error_is_raised(monkeypatch):
    def query(conn, sql, **kw):
        raise RuntimeError("access denied")
    monkeypatch.setattr(bootstrap.flight, "connect", lambda *a, **kw: contextlib.nullcontext())
    monkeypatch.setattr(bootstrap.flight, "query", query)
    with pytest.raises(RuntimeError, match="access denied"):
        bootstrap.branch_has_budget_month()


def test_a_held_back_dataset_is_left_as_it_is():
    """The rest of the dashboard is still brought up to date."""
    ss = FakeSuperset()
    with open(os.path.join(ROOT, "superset", "dashboard_template.json")) as f:
        template = json.load(f)
    preview = bootstrap.build_dashboards(template, {"qod": 1, "branch_preview": 2})[1]
    bootstrap.ensure_dashboard(ss, preview)
    held = "budget_burn_this_month"
    stored = next(d for d in ss.objects["dataset"].values() if d["table_name"] == held)
    stored.update(sql="SELECT old", extra=None)
    ss.writes.clear()

    bootstrap.ensure_dashboard(ss, preview, hold_back={held})

    assert stored["sql"] == "SELECT old"
    assert [w[1].startswith("/api/v1/dashboard/") for w in ss.writes] == [True]
