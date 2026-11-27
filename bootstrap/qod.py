"""Configure Quack on Demand for the demo: tenant, DuckLake database, pool, schemas,
principals, roles, grants, row policies and the agent's branch-only token.

Every step creates what is missing and leaves what exists, so running it again is a no-op.
Passwords come from the environment (demo defaults in compose.yaml); the agent's token is
kept in the credentials file and replaced only when the server no longer accepts it.
"""
import json
import os
import sys
import time

from gateway_demo import config, flight
from gateway_demo.mcp import MCPClient
from gateway_demo.qod_rest import QoDError, QoDRest

C = config.CATALOG
MODELED = ("daily_team_spend", "budget_burn", "cost_anomalies")
REFERENCE = ("team_budgets", "people", "key_team_map")

# role -> (verb, table) grants, table as schema.table (schema.* for a whole schema)
ROLES = {
    "analyst_reader": [("SELECT", "telemetry.*"), ("SELECT", "analytics.*")],
    "sink_writer": [("ALL", "telemetry.*")],
    "starflow_writer": [("SELECT", "telemetry.llm_requests")]
    + [("SELECT", f"analytics.{t}") for t in REFERENCE]
    + [("ALL", f"analytics.{t}") for t in MODELED],
    "agent_writer": [("SELECT", "telemetry.llm_requests"), ("SELECT", "analytics.people"),
                     ("SELECT", "analytics.team_budgets"), ("ALL", "analytics.key_team_map")],
    "support_reader": [],  # grants and row policies: see GOVERNED below
}

# Tables the support lead reads, each filtered to the support team.
GOVERNED = (["telemetry.llm_requests"] + [f"analytics.{t}" for t in MODELED]
            + ["analytics.team_budgets", "analytics.key_team_map"])
SUPPORT_PREDICATE = "team_id = 'support'"

USERS = {
    # name: (password env var, default, kind, roles)
    "ops": ("QOD_OPS_PASSWORD", "demo-ops-password", "admin", None),
    "analyst": ("QOD_ANALYST_PASSWORD", "demo-analyst-password", "user", ["analyst_reader"]),
    "support_lead": ("QOD_SUPPORT_LEAD_PASSWORD", "demo-support-lead-password", "user", ["support_reader"]),
    "agent": ("QOD_AGENT_PASSWORD", "demo-agent-password", "user", ["agent_writer"]),
    "svc_sink": ("QOD_SVC_SINK_PASSWORD", "demo-svc-sink-password", "user", ["sink_writer"]),
    "svc_starflow": ("QOD_SVC_STARFLOW_PASSWORD", "demo-svc-starflow-password", "user", ["starflow_writer"]),
}


def log(msg: str) -> None:
    print(f"[bootstrap] {msg}", flush=True)


def password(name: str) -> str:
    var, default, _, _ = USERS[name]
    return config.env(var, default)


def ensure_control_plane(rest: QoDRest) -> None:
    tenant_ids = {t["id"] for t in rest.get("/api/tenant/list")["tenants"]}
    if config.TENANT not in tenant_ids:
        rest.post("/api/tenant/create", {"id": config.TENANT, "displayName": "Acme (fictional)"})
        log(f"tenant {config.TENANT} created")
    db_names = {d["name"] for d in rest.get("/api/database/list", params={"tenant": config.TENANT})["tenantDbs"]}
    if C not in db_names:
        rest.post("/api/database/create", {"tenant": config.TENANT, "name": config.DATABASE, "kind": "ducklake",
                                           "initSql": "SET memory_limit = '1GB';"})
        log(f"database {C} created")
    if not _pool(rest):
        rest.post("/api/pool/create", {"tenant": config.TENANT, "tenantDb": C, "pool": config.POOL, "size": 1,
                                       "roleDistribution": {"writeonly": 0, "readonly": 0, "dual": 1}})
        log(f"pool {config.POOL} created")
    deadline = time.time() + 300
    while (_pool(rest) or {}).get("status") != "ready":
        if time.time() > deadline:
            raise TimeoutError(f"pool {config.POOL} not ready: {_pool(rest)}")
        time.sleep(3)
    log(f"pool {config.POOL} ready")


def _pool(rest: QoDRest) -> dict | None:
    for p in rest.get("/api/pool/list").get("pools", []):
        if p["tenant"] == config.TENANT and p["tenantDb"] == C and p["pool"] == config.POOL:
            return p
    return None


def show(conn, sql: str) -> list[tuple]:
    return flight.query(conn, sql)


def ensure_principals(admin_password: str) -> None:
    with flight.connect(config.env("QOD_ADMIN_USERNAME", "admin"), admin_password, superuser=True) as su:
        existing = {r[1] for r in show(su, "SHOW USERS")}
        if "ops" not in existing:
            show(su, f"CREATE USER ops PASSWORD '{password('ops')}' ADMIN")
            log("user ops created")
        else:
            show(su, f"ALTER USER ops PASSWORD '{password('ops')}'")

    with flight.connect("ops", password("ops")) as ops:
        flight.query(ops, f"CREATE SCHEMA IF NOT EXISTS {C}.{config.RAW_SCHEMA}", retry_for=180)
        for schema in (config.RAW_SCHEMA, config.MODEL_SCHEMA):
            show(ops, f"CREATE SCHEMA IF NOT EXISTS {C}.{schema}")
        roles = {r[0] if len(r) == 1 else r[1] for r in show(ops, "SHOW ROLES")}
        for role, grants in ROLES.items():
            if role not in roles:
                show(ops, f"CREATE ROLE {role}")
                log(f"role {role} created")
            ensure_grants(ops, role, grants)
        ensure_support_policies(ops)
        users = {r[1] for r in show(ops, "SHOW USERS")}
        for name, (_, _, kind, roles_) in USERS.items():
            if name == "ops":
                continue
            if name in users:
                show(ops, f"ALTER USER {name} PASSWORD '{password(name)}'")
                continue
            sql = f"CREATE USER {name} PASSWORD '{password(name)}'"
            if roles_:
                sql += f" ROLES {', '.join(roles_)} GROUPS qod_all_pools"
            show(ops, sql)
            log(f"user {name} created")


def grant_rows(conn, role: str) -> set[tuple[str, str, str]]:
    """(schema, table, verb) of each grant the role holds."""
    return {(r[2], r[3], r[4]) for r in show(conn, f"SHOW GRANTS FOR ROLE {role}") if len(r) >= 5}


VERB = {"SELECT": "RO", "ALL": "ALL", "INSERT": "RW"}


def ensure_grants(conn, role: str, grants) -> None:
    held = grant_rows(conn, role)
    for verb, target in grants:
        schema, table = target.split(".")
        if (schema, table, VERB[verb]) not in held:
            show(conn, f"GRANT {verb} ON {C}.{schema}.{table} TO ROLE {role}")
            log(f"granted {verb} on {target} to {role}")


def ensure_support_policies(conn) -> None:
    ensure_grants(conn, "support_reader", [("SELECT", t) for t in GOVERNED])
    policies = support_row_policies()
    for target in GOVERNED:
        if target not in policies:
            show(conn, f"CREATE ROW POLICY ON {C}.{target} FOR ROLE support_reader USING ({SUPPORT_PREDICATE})")
            log(f"row policy on {target} created")


def support_row_policies() -> set[str]:
    """schema.table of every row policy support_reader holds (SQL has no SHOW for them)."""
    rest = QoDRest()
    rest.login("ops", password("ops"), tenant=config.TENANT)
    role = next((r for r in rest.get("/api/role/list", params={"tenant": config.TENANT})["roles"]
                 if r["name"] == "support_reader"), None)
    if role is None:
        return set()
    policies = rest.get("/api/role/row-policy/list", params={"roleId": role["id"]})["policies"]
    return {f"{p['schemaName']}.{p['tableName']}" for p in policies}


def ensure_agent_token(path: str) -> str:
    stored = {}
    if os.path.exists(path):
        with open(path) as f:
            stored = json.load(f)
    pat = stored.get("agent", {}).get("pat")
    if pat:
        try:
            ok, _ = MCPClient(pat).call("run_sql", database=C, pool=config.POOL, sql="SELECT 1")
            if ok:
                log("agent token still valid, kept")
                return pat
        except Exception:  # noqa: BLE001 - any failure means the token must be replaced
            pass
    rest = QoDRest()
    rest.login("agent", password("agent"), tenant=config.TENANT)
    for row in rest.post("/api/auth/pat/list")["tokens"]:
        if row["name"] == "agent" and not row.get("revoked"):
            rest.post("/api/auth/pat/revoke", {"id": row["id"]})
    pat = rest.post("/api/auth/pat/create", {"name": "agent", "branchOnly": True})["token"]
    log("agent branch-only token minted")
    return pat


def write_credentials(path: str, pat: str) -> None:
    creds = {name: {"password": password(name)} for name in USERS}
    creds["agent"]["pat"] = pat
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(creds, f, indent=2)
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)
    log(f"credentials written to {path}")


def main() -> int:
    admin_password = config.env("QOD_ADMIN_PASSWORD", "demo-admin-password")
    rest = QoDRest()
    rest.wait_ready()
    rest.login(config.env("QOD_ADMIN_USERNAME", "admin"), admin_password)
    ensure_control_plane(rest)
    ensure_principals(admin_password)
    path = config.credentials_path()
    write_credentials(path, ensure_agent_token(path))
    log("done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
