"""Create the Superset side of the demo through Superset's REST API (idempotent).

Two password-less connections to QoD: "QoD" (main) and "QoD (branch preview)" (the agent's branch,
through the `branch` header). Superset's DB_CONNECTION_MUTATOR (superset_config.py) signs a
short-lived token for the QoD principal mapped to the signed-in Superset user, so every user opens
the same dashboard and QoD decides the rows. The Superset users support_lead and ops, and the
dashboard roles that open each dashboard, are created here.

One dashboard template (superset/dashboard_template.json) becomes "LLM gateway" and "LLM gateway
(branch preview)". Objects are found by name and created only when missing; a dataset whose stored
SQL differs from the template, or a chart whose stored params differ, is updated. A dataset is also
set up again until it carries the mark written at the end of its setup. An object whose
template entry says `renamed_from` is found by that former name and renamed in place.
"""
import copy
import hashlib
import json
import os
import sys
import time
import uuid

import contextlib

import httpx

from gateway_demo import config, flight
from gateway_demo.qod_rest import QoDError, QoDRest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE = os.environ.get("DASHBOARD_TEMPLATE", os.path.join(ROOT, "superset", "dashboard_template.json"))

CONNECTIONS = {
    # key: (database name, branch). No credential: Superset's DB_CONNECTION_MUTATOR signs a
    # short-lived token for the QoD principal of the signed-in Superset user.
    "qod": ("QoD", None),
    "branch_preview": ("QoD (branch preview)", config.BRANCH),
}
LABELS = {"qod": None, "branch_preview": "branch preview"}
CHART_HEIGHT = 50
# In a dataset's `extra`: what its last complete setup was made from.
SETUP_KEY = "demo_setup"

# Superset users besides admin: (password env var, default, roles). Dashboard access is given by
# role (DASHBOARD_RBAC); the rows each user gets are decided by QoD.
USERS = {
    "support_lead": ("SUPERSET_SUPPORT_LEAD_PASSWORD", "support-lead", ["Gamma", "gateway_viewer"]),
    "ops": ("SUPERSET_OPS_PASSWORD", "ops", ["Gamma", "gateway_viewer", "branch_reviewer"]),
}


def log(msg: str) -> None:
    print(f"[superset-init] {msg}", flush=True)


def connection_uri(key: str) -> str:
    _, branch = CONNECTIONS[key]
    host = config.env("QOD_HOST", "qod")
    uri = f"qod://{host}:{config.flight_port()}?tenant={config.TENANT}&pool={config.POOL}"
    return uri + (f"&branch={branch}" if branch else "")


def metric(sql: str, label: str) -> dict:
    return {"expressionType": "SQL", "sqlExpression": sql, "label": label}


def chart_params(chart: dict, dataset_id: int) -> dict:
    metrics = [metric(sql, label) for sql, label in chart["metrics"]]
    filters = []
    if chart.get("where"):
        filters.append({"expressionType": "SQL", "clause": "WHERE", "sqlExpression": chart["where"],
                        "filterOptionName": f"filter_{chart['key']}"})
    params = {
        "datasource": f"{dataset_id}__table",
        "viz_type": chart["viz_type"],
        "metrics": metrics,
        "groupby": chart.get("groupby", []),
        "adhoc_filters": filters,
        "row_limit": chart.get("row_limit", 1000),
    }
    if chart["viz_type"] == "table":
        params.update({"query_mode": "aggregate", "order_desc": chart.get("order_desc", False),
                       "timeseries_limit_metric": metrics[0] if chart.get("order_desc") else None,
                       "server_pagination": False, "table_timestamp_format": "%Y-%m-%d",
                       "column_config": {label: {"d3NumberFormat": fmt}
                                         for label, fmt in chart.get("column_formats", {}).items()}})
    else:
        params.update({"x_axis": chart["x_axis"], "show_legend": True, "rich_tooltip": True,
                       "truncate_metric": True, "x_axis_title": "", "y_axis_format": "SMART_NUMBER"})
        if chart.get("time_grain"):
            params["time_grain_sqla"] = chart["time_grain"]
        if chart.get("stack"):
            params["stack"] = "Stack"
        if chart.get("order_desc"):
            params.update({"x_axis_sort": metrics[0]["label"], "x_axis_sort_asc": False})
    return params


def query_context(chart: dict, dataset_id: int, params: dict) -> dict:
    """What the frontend would save with the chart, so /api/v1/chart/<id>/data works."""
    columns = []
    if chart.get("x_axis"):
        if chart.get("time_grain"):
            columns.append({"timeGrain": chart["time_grain"], "columnType": "BASE_AXIS", "sqlExpression": chart["x_axis"],
                            "label": chart["x_axis"], "expressionType": "SQL"})
        else:
            columns.append(chart["x_axis"])
    columns += chart.get("groupby", [])
    query = {"columns": columns, "metrics": params["metrics"], "filters": [],
             "extras": {"having": "", "where": f"({chart['where']})" if chart.get("where") else ""},
             "row_limit": params["row_limit"], "orderby": [[params["metrics"][0], False]] if chart.get("order_desc") else []}
    return {"datasource": {"id": dataset_id, "type": "table"}, "force": False, "queries": [query],
            "form_data": params, "result_format": "json", "result_type": "full"}


def build_dashboards(template: dict, connections: dict[str, int]) -> list[dict]:
    """Expand the template into one dashboard spec per connection: its database id, its
    datasets and its charts (chart names carry the connection label to stay unique)."""
    def slice_name(name: str, label: str | None) -> str:
        return f"{name} [{label}]" if label else name

    out = []
    for dash in template["dashboards"]:
        key = dash["connection"]
        label = LABELS[key]
        out.append({
            "title": dash["title"],
            "connection": key,
            "database_id": connections[key],
            "datasets": {name: dict(spec) for name, spec in template["datasets"].items()},
            "charts": [dict(copy.deepcopy(c), slice_name=slice_name(c["name"], label),
                            former_slice_name=slice_name(c["renamed_from"], label) if "renamed_from" in c else None)
                       for c in template["charts"]],
            "roles": dash.get("roles", []),
            "label_colors": template.get("label_colors", {}),
        })
    return out


def position_json(title: str, charts: list[tuple[dict, dict]]) -> dict:
    """A grid of rows holding the charts in template order (widths add up to 12 per row)."""
    pos = {"DASHBOARD_VERSION_KEY": "v2",
           "ROOT_ID": {"type": "ROOT", "id": "ROOT_ID", "children": ["GRID_ID"]},
           "GRID_ID": {"type": "GRID", "id": "GRID_ID", "children": [], "parents": ["ROOT_ID"]},
           "HEADER_ID": {"id": "HEADER_ID", "type": "HEADER", "meta": {"text": title}}}
    row, used = None, 12
    for n, (spec, saved) in enumerate(charts, start=1):
        width = spec.get("width", 6)
        if used + width > 12:
            row = f"ROW-{n}"
            pos[row] = {"type": "ROW", "id": row, "children": [], "parents": ["ROOT_ID", "GRID_ID"],
                        "meta": {"background": "BACKGROUND_TRANSPARENT"}}
            pos["GRID_ID"]["children"].append(row)
            used = 0
        cid = f"CHART-{n}"
        pos[cid] = {"type": "CHART", "id": cid, "children": [], "parents": ["ROOT_ID", "GRID_ID", row],
                    "meta": {"width": width, "height": spec.get("height", CHART_HEIGHT), "chartId": saved["id"],
                             "sliceName": spec["slice_name"], "sliceNameOverride": spec["name"],
                             "uuid": saved.get("uuid") or str(uuid.uuid4())}}
        pos[row]["children"].append(cid)
        used += width
    return pos


def _retry_after(value: str | None) -> float | None:
    """Seconds from a Retry-After header given in seconds; None when absent or a date."""
    try:
        return max(float(value), 0.0) if value is not None else None
    except ValueError:
        return None


class Superset:
    # Superset rate-limits its API (50 requests per second by default); a fast machine reaches it.
    RETRY_ATTEMPTS = 6
    RETRY_FIRST_WAIT = 0.5
    RETRY_FACTOR = 2

    def __init__(self, url: str, http=None, sleep=time.sleep):
        self.http = http or httpx.Client(base_url=url, timeout=300)
        self.sleep = sleep

    def wait_ready(self, timeout: float = 600) -> None:
        deadline = time.time() + timeout
        while True:
            try:
                if self.http.get("/health").status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            if time.time() > deadline:
                raise TimeoutError("Superset did not become healthy")
            time.sleep(3)

    def login(self, user: str, password: str) -> None:
        r = self.http.post("/api/v1/security/login", json={"username": user, "password": password, "provider": "db"})
        r.raise_for_status()
        self.http.headers["Authorization"] = f"Bearer {r.json()['access_token']}"

    def call(self, method: str, path: str, **kw) -> dict:
        """One API call; a 429 is retried with exponential backoff, or after Retry-After."""
        wait = self.RETRY_FIRST_WAIT
        for attempt in range(1, self.RETRY_ATTEMPTS + 1):
            r = self.http.request(method, path, **kw)
            if r.status_code != 429 or attempt == self.RETRY_ATTEMPTS:
                break
            self.sleep(_retry_after(r.headers.get("Retry-After")) or wait)
            wait *= self.RETRY_FACTOR
        if r.status_code >= 400:
            raise RuntimeError(f"{method} {path} -> {r.status_code} {r.text[:800]}")
        return r.json() if r.content else {}

    def find_role(self, name: str) -> int | None:
        q = {"filters": [{"col": "name", "opr": "eq", "value": name}], "page_size": 100}
        rows = self.call("GET", "/api/v1/security/roles/", params={"q": json.dumps(q)}).get("result", [])
        return next((r["id"] for r in rows if r.get("name") == name), None)

    def find(self, resource: str, filters: list[tuple[str, str, object]]) -> dict | None:
        q = {"filters": [{"col": c, "opr": o, "value": v} for c, o, v in filters], "page_size": 100}
        res = self.call("GET", f"/api/v1/{resource}/", params={"q": json.dumps(q)})["result"]
        return res[0] if res else None


def ensure_database(ss: Superset, key: str) -> int:
    name = CONNECTIONS[key][0]
    found = ss.find("database", [("database_name", "eq", name)])
    if found:
        return found["id"]
    if CONNECTIONS[key][1]:
        # Superset tests a connection created through the API, and the branch does not exist
        # yet: the superset service registers this one at startup with `superset set-database-uri`.
        raise RuntimeError(f"database {name} missing: it is created by the superset service at startup")
    body = {"database_name": name, "sqlalchemy_uri": connection_uri(key), "expose_in_sqllab": True,
            "allow_run_async": False, "allow_dml": False, "cache_timeout": 0}
    db_id = ss.call("POST", "/api/v1/database/", json=body)["id"]
    log(f"database {name} created")
    return db_id


def find_dataset(ss: Superset, db_id: int, name: str, spec: dict) -> dict | None:
    """The dataset under its name, or else under the name it had before (`renamed_from`)."""
    for candidate in filter(None, (name, spec.get("renamed_from"))):
        found = ss.find("dataset", [("table_name", "eq", candidate), ("database", "rel_o_m", db_id)])
        if found:
            return found
    return None


def setup_mark(spec: dict) -> str:
    return hashlib.sha256(json.dumps([spec["sql"], spec.get("temporal")]).encode()).hexdigest()[:16]


def dataset_extra(found: dict) -> dict:
    return json.loads(found.get("extra") or "{}")


def dataset_outdated(found: dict, name: str, spec: dict) -> bool:
    """Renamed or changed in the template, or its last setup did not reach the end."""
    return (found["table_name"] != name or found["sql"] != spec["sql"]
            or dataset_extra(found).get(SETUP_KEY) != setup_mark(spec))


def finish_dataset(ss: Superset, ds_id: int, extra: dict, spec: dict) -> None:
    """Read the columns, then mark the setup complete. The mark comes last, so a failure on the
    way leaves the dataset outdated and the next run does it again."""
    ss.call("PUT", f"/api/v1/dataset/{ds_id}/refresh")
    changes = {"extra": json.dumps({**extra, SETUP_KEY: setup_mark(spec)})}
    if spec.get("temporal"):
        ds = ss.call("GET", f"/api/v1/dataset/{ds_id}")["result"]
        cols = [{"id": c["id"], "column_name": c["column_name"], "is_dttm": c["column_name"] == spec["temporal"] or c["is_dttm"]}
                for c in ds["columns"]]
        changes.update(main_dttm_col=spec["temporal"], columns=cols)
    ss.call("PUT", f"/api/v1/dataset/{ds_id}", json=changes)


def ensure_dataset(ss: Superset, db_id: int, name: str, spec: dict) -> dict:
    found = find_dataset(ss, db_id, name, spec)
    if found:
        # The list row is enough (id, name, SQL, extra); reading the dataset itself connects to the
        # database, which fails for the branch preview while no branch exists.
        if dataset_outdated(found, name, spec):
            extra = {k: v for k, v in dataset_extra(found).items() if k != SETUP_KEY}
            # the old mark goes with the first write: it may match this template (SQL edited by hand)
            ss.call("PUT", f"/api/v1/dataset/{found['id']}",
                    json={"table_name": name, "sql": spec["sql"], "extra": json.dumps(extra)})
            finish_dataset(ss, found["id"], extra, spec)
            log(f"dataset {name} updated on database {db_id}")
        return found
    ds_id = ss.call("POST", "/api/v1/dataset/", json={"database": db_id, "table_name": name, "sql": spec["sql"],
                                                      "schema": config.MODEL_SCHEMA})["id"]
    finish_dataset(ss, ds_id, {}, spec)
    log(f"dataset {name} created on database {db_id}")
    return ss.call("GET", f"/api/v1/dataset/{ds_id}")["result"]


def ensure_chart(ss: Superset, spec: dict, dataset_id: int, dashboard_id: int) -> dict:
    params = chart_params(spec, dataset_id)
    found = ss.find("chart", [("slice_name", "eq", spec["slice_name"])])
    renamed = False
    if not found and spec.get("former_slice_name"):
        found = ss.find("chart", [("slice_name", "eq", spec["former_slice_name"])])
        renamed = found is not None
    if found:
        saved = ss.call("GET", f"/api/v1/chart/{found['id']}")["result"]
        changes = {"slice_name": spec["slice_name"]} if renamed else {}
        if json.loads(saved.get("params") or "{}") != params:
            changes.update(params=json.dumps(params), query_context=json.dumps(query_context(spec, dataset_id, params)),
                           datasource_id=dataset_id, datasource_type="table")
        if changes:
            # the template changed since this chart was made: bring it up to date
            ss.call("PUT", f"/api/v1/chart/{found['id']}", json=changes)
            log(f"chart {spec['slice_name']} updated")
        return saved
    body = {"slice_name": spec["slice_name"], "viz_type": spec["viz_type"], "datasource_id": dataset_id,
            "datasource_type": "table", "params": json.dumps(params),
            "query_context": json.dumps(query_context(spec, dataset_id, params)), "dashboards": [dashboard_id]}
    chart_id = ss.call("POST", "/api/v1/chart/", json=body)["id"]
    log(f"chart {spec['slice_name']} created")
    return ss.call("GET", f"/api/v1/chart/{chart_id}")["result"]


def ensure_dashboard(ss: Superset, dash: dict, hold_back: set[str] = frozenset()) -> int:
    found = ss.find("dashboard", [("dashboard_title", "eq", dash["title"])])
    if found:
        dash_id = found["id"]
    else:
        dash_id = ss.call("POST", "/api/v1/dashboard/", json={"dashboard_title": dash["title"], "published": True})["id"]
        log(f"dashboard {dash['title']} created")
    # a held back dataset is used as stored; it is only created if it does not exist
    datasets = {name: (name in hold_back and find_dataset(ss, dash["database_id"], name, spec))
                or ensure_dataset(ss, dash["database_id"], name, spec) for name, spec in dash["datasets"].items()}
    charts = [(spec, ensure_chart(ss, spec, datasets[spec["dataset"]]["id"], dash_id)) for spec in dash["charts"]]
    layout = position_json(dash["title"], charts)
    # Superset rebuilds a dashboard's chart list from json_metadata.positions, so the layout goes there too.
    ss.call("PUT", f"/api/v1/dashboard/{dash_id}", json={
        "position_json": json.dumps(layout),
        # label_colors: every series keeps the same color on every dashboard.
        "json_metadata": json.dumps({"refresh_frequency": 0, "positions": layout, "label_colors": dash["label_colors"]}),
        # who may open it (DASHBOARD_RBAC); Admin opens every dashboard
        "roles": [ensure_role(ss, name) for name in dash["roles"]],
    })
    return dash_id


@contextlib.contextmanager
def branch_for_setup():
    """Superset reads a dataset's columns when it is created or changed, which needs the branch. When
    no agent has created it (first run, upgrade), make a short-lived branch as ops and discard it after."""
    rest = QoDRest()
    rest.login("ops", config.env("QOD_OPS_PASSWORD", "demo-ops-password"), tenant=config.TENANT)
    path = f"/api/branch/tenant/{config.TENANT}/database/{config.CATALOG}/branches/{config.BRANCH}"
    try:
        exists = rest.get(path)["branch"]["status"] in ("open", "proposed")
    except QoDError as e:
        if e.status != 404:  # refused or failing, which says nothing about the branch
            raise
        exists = False
    if exists:
        yield
        return
    rest.post("/api/branch/create", {"tenant": config.TENANT, "tenantDb": config.CATALOG, "name": config.BRANCH, "ttlHours": 1})
    log(f"temporary branch {config.BRANCH} created for dataset setup")
    try:
        with flight.connect("ops", config.env("QOD_OPS_PASSWORD", "demo-ops-password"), branch=config.BRANCH) as conn:
            flight.query(conn, "SELECT 1", retry_for=180)
        yield
    finally:
        rest.post("/api/branch/discard", {"tenant": config.TENANT, "tenantDb": config.CATALOG, "branch": config.BRANCH})
        log(f"temporary branch {config.BRANCH} discarded")


def datasets_need_setup(ss: "Superset", dash: dict) -> bool:
    """Whether a dataset has to be created or changed, which reads the database (and so the branch)."""
    for name, spec in dash["datasets"].items():
        found = find_dataset(ss, dash["database_id"], name, spec)
        if found is None or dataset_outdated(found, name, spec):
            return True
    return False


def ensure_budget_month_column() -> None:
    """The budget dataset reads budget_month. Starflow adds it to an older table in its next
    cycle, which may come after this setup, so it is added here too."""
    with flight.connect("ops", config.env("QOD_OPS_PASSWORD", "demo-ops-password")) as conn:
        flight.query(conn, f"ALTER TABLE IF EXISTS {config.CATALOG}.{config.MODEL_SCHEMA}.budget_burn "
                           "ADD COLUMN IF NOT EXISTS budget_month DATE", retry_for=120)


def branch_has_budget_month() -> bool:
    """A branch holds the tables as they were when it was made: one left open since before
    budget_month existed does not have the column."""
    table = f"{config.CATALOG}.{config.MODEL_SCHEMA}.budget_burn"
    with flight.connect("ops", config.env("QOD_OPS_PASSWORD", "demo-ops-password"), branch=config.BRANCH) as conn:
        try:
            flight.query(conn, f"SELECT budget_month FROM {table} LIMIT 0", retry_for=180)
        except Exception as e:  # noqa: BLE001 - ADBC raises several classes for the same cause
            if "budget_month" not in str(e):
                raise
            return False
    return True


def ensure_role(ss: Superset, name: str) -> int:
    found = ss.find_role(name)
    if found:
        return found
    role_id = ss.call("POST", "/api/v1/security/roles/", json={"name": name})["id"]
    log(f"role {name} created")
    return role_id


def ensure_users(ss: Superset) -> None:
    existing = {u["username"] for u in ss.call("GET", "/api/v1/security/users/", params={"q": json.dumps({"page_size": 100})})["result"]}
    for username, (var, default, roles) in USERS.items():
        if username in existing:
            continue
        ss.call("POST", "/api/v1/security/users/", json={
            "username": username, "first_name": username, "last_name": "(demo)", "email": f"{username}@acme.example",
            "password": config.env(var, default), "active": True, "roles": [ensure_role(ss, r) for r in roles]})
        log(f"user {username} created")


def main() -> int:
    with open(TEMPLATE) as f:
        template = json.load(f)
    ss = Superset(config.env("SUPERSET_URL", "http://localhost:8088"))
    ss.wait_ready()
    ss.login(config.env("SUPERSET_ADMIN_USERNAME", "admin"), config.env("SUPERSET_ADMIN_PASSWORD", "admin"))
    ensure_budget_month_column()
    ensure_users(ss)
    connections = {key: ensure_database(ss, key) for key in CONNECTIONS}
    for dash in build_dashboards(template, connections):
        needs_branch = CONNECTIONS[dash["connection"]][1] and datasets_need_setup(ss, dash)
        with branch_for_setup() if needs_branch else contextlib.nullcontext():
            hold_back = set()
            if needs_branch and not branch_has_budget_month():
                hold_back = {"budget_burn_this_month"}
                log(f"branch {config.BRANCH} was made before budget_month existed: its budget dataset is left as is. "
                    "Merge or discard the branch, then run `docker compose up -d` again")
            ensure_dashboard(ss, dash, hold_back)
    log("done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
