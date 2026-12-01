"""The by-team and by-key charts cover the last 30 days, so the demo's story holds on the 1st of a
month, and `docker compose up -d` brings an existing stack's Superset objects up to date."""
import json
import os
from datetime import date, timedelta

import duckdb
import pytest
import yaml

from bootstrap.superset import build_dashboards, datasets_need_setup, ensure_dashboard

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OLD_DATASET, NEW_DATASET = "spend_by_key_this_month", "spend_by_key_last_30_days"
RENAMED_CHARTS = {
    "Spend by team this month, including unattributed": "Spend by team, last 30 days, including unattributed",
    "Top 10 API keys by cost this month": "Top 10 API keys by cost, last 30 days",
}


def template() -> dict:
    with open(os.path.join(ROOT, "superset", "dashboard_template.json")) as f:
        return json.load(f)


def old_template() -> dict:
    """The template as an existing stack was built from it: the former names and month filter."""
    old = template()
    dataset = old["datasets"].pop(NEW_DATASET)
    old["datasets"][OLD_DATASET] = {
        "sql": dataset["sql"].replace("current_date - 30", "date_trunc('month', current_date)::DATE")}
    former = {new: old_name for old_name, new in RENAMED_CHARTS.items()}
    for chart in old["charts"]:
        chart.pop("renamed_from", None)
        chart["name"] = former.get(chart["name"], chart["name"])
        if chart["dataset"] == NEW_DATASET:
            chart["dataset"] = OLD_DATASET
    return old


class FakeSuperset:
    """Datasets, charts and dashboards in memory, behind the client calls the bootstrap makes."""

    def __init__(self):
        self.objects = {"dataset": {}, "chart": {}, "dashboard": {}}
        self.writes = []
        self.next_id = 0

    def find(self, resource, filters):
        wanted = {column: value for column, _, value in filters}
        for row in self.objects[resource].values():
            if all(row.get(column) == value for column, value in wanted.items()):
                return dict(row)
        return None

    def find_role(self, name):
        return 1

    def call(self, method, path, **kw):
        parts = path.strip("/").split("/")[2:]
        resource, body = parts[0], kw.get("json", {})
        if method == "GET":
            return {"result": dict(self.objects[resource][int(parts[1])], columns=[])}
        self.writes.append((method, path, body))
        if method == "POST":
            self.next_id += 1
            row = dict(body, id=self.next_id)
            if resource == "dataset":
                row["database"] = row["rel_o_m"] = body["database"]
            self.objects[resource][self.next_id] = row
            return {"id": self.next_id}
        if len(parts) == 2:
            self.objects[resource][int(parts[1])].update(body)
        return {}

    def names(self, resource, column):
        return sorted(row[column] for row in self.objects[resource].values())


def apply(ss, tpl):
    for dash in build_dashboards(tpl, {"qod": 1, "branch_preview": 2}):
        ensure_dashboard(ss, dash)


def test_by_key_window_still_shows_legacy_spend_on_the_first_of_a_month():
    first = date(2026, 12, 1)
    con = duckdb.connect()
    con.execute("ATTACH ':memory:' AS acme_gateway")
    con.execute("CREATE SCHEMA acme_gateway.telemetry; CREATE SCHEMA acme_gateway.analytics")
    con.execute("CREATE TABLE acme_gateway.telemetry.llm_requests (request_day DATE, api_key_alias VARCHAR, "
                "team_id VARCHAR, model_group VARCHAR, spend DOUBLE)")
    con.execute("CREATE TABLE acme_gateway.analytics.key_team_map (api_key_alias VARCHAR, team_id VARCHAR)")
    for days_ago in (1, 30, 31):
        con.execute("INSERT INTO acme_gateway.telemetry.llm_requests VALUES (?, 'legacy-1', NULL, 'm', 1.0)",
                    [first - timedelta(days_ago)])
    sql = template()["datasets"][NEW_DATASET]["sql"].replace("current_date", f"DATE '{first}'")

    rows = con.execute(f"SELECT request_day, team_id FROM ({sql}) ORDER BY request_day").fetchall()

    assert rows == [(first - timedelta(30), "unattributed"), (first - timedelta(1), "unattributed")]


def test_titles_name_the_window_and_the_budget_chart_stays_monthly():
    tpl = template()
    names = {c["key"]: c["name"] for c in tpl["charts"]}
    assert [names["spend_by_team"], names["top_keys"]] == list(RENAMED_CHARTS.values())
    assert names["spend_vs_budget"] == "Spend this month vs budget, with month-end projection"
    assert "date_trunc('month', current_date)" in tpl["datasets"]["budget_burn_this_month"]["sql"]


def test_fresh_stack_gets_the_new_names_only():
    ss = FakeSuperset()
    apply(ss, template())
    assert OLD_DATASET not in ss.names("dataset", "table_name")
    assert ss.names("dataset", "table_name").count(NEW_DATASET) == 2
    assert not set(RENAMED_CHARTS) & set(ss.names("chart", "slice_name"))
    assert len(ss.objects["chart"]) == 16


def test_existing_stack_is_renamed_in_place_without_leftovers():
    ss = FakeSuperset()
    apply(ss, old_template())
    ids = {resource: set(rows) for resource, rows in ss.objects.items()}
    ss.writes.clear()

    apply(ss, template())

    assert {resource: set(rows) for resource, rows in ss.objects.items()} == ids
    assert not [w for w in ss.writes if w[0] == "POST"]
    assert OLD_DATASET not in ss.names("dataset", "table_name")
    sql = template()["datasets"][NEW_DATASET]["sql"]
    assert [d["sql"] for d in ss.objects["dataset"].values() if d["table_name"] == NEW_DATASET] == [sql, sql]
    charts = ss.names("chart", "slice_name")
    for old, new in RENAMED_CHARTS.items():
        assert old not in charts and f"{old} [branch preview]" not in charts
        assert new in charts and f"{new} [branch preview]" in charts


def test_second_run_changes_neither_datasets_nor_charts():
    ss = FakeSuperset()
    apply(ss, old_template())
    apply(ss, template())
    ss.writes.clear()

    apply(ss, template())

    assert all(path.startswith("/api/v1/dashboard/") for _, path, _ in ss.writes), ss.writes


def test_changed_sql_is_applied_to_an_existing_dataset(capsys):
    ss = FakeSuperset()
    apply(ss, template())
    changed = template()
    changed["datasets"]["cost_anomalies"]["sql"] += " WHERE ratio > 1"
    capsys.readouterr()

    apply(ss, changed)

    stored = [d["sql"] for d in ss.objects["dataset"].values() if d["table_name"] == "cost_anomalies"]
    assert stored == [changed["datasets"]["cost_anomalies"]["sql"]] * 2
    assert "dataset cost_anomalies updated" in capsys.readouterr().out


@pytest.mark.parametrize("built_from, expected", [(None, True), (old_template, True), (template, False)])
def test_branch_is_needed_while_a_dataset_is_missing_or_outdated(built_from, expected):
    """Changing a branch preview dataset reads the branch, as creating one does."""
    ss = FakeSuperset()
    if built_from:
        apply(ss, built_from())
    preview = build_dashboards(template(), {"qod": 1, "branch_preview": 2})[1]
    assert datasets_need_setup(ss, preview) is expected


def test_superset_init_runs_the_checkout_without_an_image_build():
    """The tools image keeps its tag (the QoD client version), so `up -d` does not rebuild it."""
    with open(os.path.join(ROOT, "compose.yaml")) as f:
        volumes = yaml.safe_load(f)["services"]["superset-init"]["volumes"]
    assert {"./bootstrap:/app/bootstrap:ro", "./superset:/app/superset:ro"} <= set(volumes)


def test_superset_init_runs_the_checkout_package_it_imports():
    """bootstrap imports gateway_demo: a change to both must not need an image build."""
    with open(os.path.join(ROOT, "compose.yaml")) as f:
        volumes = yaml.safe_load(f)["services"]["superset-init"]["volumes"]
    assert "./gateway_demo:/app/gateway_demo:ro" in volumes
