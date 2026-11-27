"""Deterministic history and reference tables for the demo.

Thirty days of synthetic gateway traffic, ending yesterday, are written straight into
`telemetry.llm_requests` with `client_source = 'seed'`. Live traffic that goes through
LiteLLM and the sink keeps the sink's own `client_source` (the caller's User-Agent), so the
two stay distinguishable. The company, teams, people and budgets are fictional.
"""
import calendar
import hashlib
import math
import random
import sys
import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta

from gateway_demo import config, flight

# Same columns, order and DDL as litellm-ducklake-sink 0.2.0 (litellm_ducklake_sink/sql.py), so
# the sink finds the table it would have created.
REQUEST_COLUMNS = (
    "request_id", "request_day", "request_ts", "api_key_hash", "api_key_alias", "team_id",
    "end_user_id", "model_group", "deployment_model", "provider", "prompt_tokens",
    "completion_tokens", "cached_tokens", "spend", "latency_ms", "time_to_first_token_ms",
    "cache_hit", "status", "error_type", "client_source",
)
REQUESTS_DDL = (
    "CREATE TABLE IF NOT EXISTS {schema}.llm_requests ("
    "request_id VARCHAR, request_day DATE, request_ts TIMESTAMP, api_key_hash VARCHAR, "
    "api_key_alias VARCHAR, team_id VARCHAR, end_user_id VARCHAR, model_group VARCHAR, "
    "deployment_model VARCHAR, provider VARCHAR, prompt_tokens BIGINT, completion_tokens BIGINT, "
    "cached_tokens BIGINT, spend DOUBLE, latency_ms DOUBLE, time_to_first_token_ms DOUBLE, "
    "cache_hit BOOLEAN, status VARCHAR, error_type VARCHAR, client_source VARCHAR)"
)
PARTITION_DDL = "ALTER TABLE {schema}.llm_requests SET PARTITIONED BY (request_day)"

# USD per token, copied from the model_cost table of litellm 1.110.0 (the version the gateway
# runs), so seeded spend is priced like live spend.
PRICES = {
    "claude-sonnet-4-5": ("anthropic", 3e-06, 1.5e-05),
    "claude-haiku-4-5": ("anthropic", 1e-06, 5e-06),
    "gpt-4o-mini": ("openai", 1.5e-07, 6e-07),
}

# API key alias -> (team, {model: share}, requests per weekday, mean prompt tokens, mean completion tokens)
KEYS = {
    "data-app-1": ("data", {"claude-sonnet-4-5": 0.6, "claude-haiku-4-5": 0.4}, 120, 3000, 600),
    "data-batch-1": ("data", {"claude-haiku-4-5": 0.7, "gpt-4o-mini": 0.3}, 200, 4000, 500),
    "support-bot-1": ("support", {"claude-haiku-4-5": 1.0}, 300, 2500, 350),
    "support-agent-1": ("support", {"claude-sonnet-4-5": 1.0}, 150, 6000, 800),
    "product-search-1": ("product", {"gpt-4o-mini": 1.0}, 200, 1500, 200),
    "product-ui-1": ("product", {"claude-sonnet-4-5": 0.5, "gpt-4o-mini": 0.5}, 100, 2000, 400),
    # Created before they were assigned to a team: their spend shows as unattributed.
    "legacy-1": (None, {"claude-haiku-4-5": 1.0}, 40, 2500, 350),
    "legacy-2": (None, {"gpt-4o-mini": 1.0}, 30, 1500, 300),
}

# Yesterday's incidents: a runaway batch job and a support agent stuck in a retry loop.
ANOMALIES = {"data-batch-1": 7.0, "support-agent-1": 4.5}

LATENCY_MS = {"claude-sonnet-4-5": 2400, "claude-haiku-4-5": 900, "gpt-4o-mini": 700}
ERRORS = (("RateLimitError", 0.012), ("Timeout", 0.006), ("InternalServerError", 0.004))

TEAMS = ("data", "support", "product")
BUDGET_FACTOR = {"data": 1.4, "support": 0.8, "product": 1.6}

PEOPLE = [
    ("ana@acme.example", "support"), ("ben@acme.example", "product"), ("chloe@acme.example", "data"),
    ("dev@acme.example", "data"), ("eli@acme.example", "support"), ("fay@acme.example", "product"),
]
KEY_OWNERS = {
    "data-app-1": "chloe@acme.example", "data-batch-1": "dev@acme.example",
    "support-bot-1": "eli@acme.example", "support-agent-1": "eli@acme.example",
    "product-search-1": "fay@acme.example", "product-ui-1": "fay@acme.example",
    "legacy-1": "ana@acme.example", "legacy-2": "ben@acme.example",
}

ID_NAMESPACE = uuid.UUID("7d1d5a8e-3f0b-4c7a-9b4e-2a6f1c0d9e11")


def price(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    _, per_in, per_out = PRICES[model]
    return prompt_tokens * per_in + completion_tokens * per_out


def _lognormal(rng: random.Random, mean: float, sigma: float = 0.5) -> float:
    return rng.lognormvariate(math.log(mean) - sigma * sigma / 2, sigma)


def generate_history(today: date, days: int = 30, rng_seed: int = 42) -> list[dict]:
    """Rows for the `days` days before `today`; yesterday carries the incidents (ANOMALIES).
    Each day and key draws from its own random stream, so a day's rows are the same whichever
    day the seed runs (except on the incident day)."""
    rows = []
    for offset in range(days, 0, -1):
        day = today - timedelta(offset)
        # Weekends are quieter, except on the incident day: an incident is measured against the
        # key's 14-day average and must stand out whatever weekday yesterday is.
        weekend = day.weekday() >= 5 and offset != 1
        for alias, (team, models, per_day, mean_in, mean_out) in KEYS.items():
            rng = random.Random(f"{rng_seed}:{day.isoformat()}:{alias}")
            volume = per_day * (0.45 if weekend else 1.0) * rng.uniform(0.85, 1.15)
            if offset == 1:
                volume *= ANOMALIES.get(alias, 1.0)
            for n in range(round(volume)):
                model = rng.choices(list(models), weights=list(models.values()))[0]
                provider = PRICES[model][0]
                prompt = max(50, round(_lognormal(rng, mean_in)))
                status, error_type = "success", None
                roll = rng.random()
                for name, rate in ERRORS:
                    if roll < rate:
                        status, error_type = "failure", name
                        break
                    roll -= rate
                completion = max(10, round(_lognormal(rng, mean_out))) if status == "success" else 0
                cached = round(prompt * rng.uniform(0.2, 0.6)) if provider == "anthropic" and rng.random() < 0.3 else 0
                latency = _lognormal(rng, LATENCY_MS[model] * (1 + completion / 2000), 0.35)
                ts = datetime(day.year, day.month, day.day) + timedelta(seconds=rng.uniform(0, 86399))
                rows.append({
                    "request_id": str(uuid.uuid5(ID_NAMESPACE, f"{day.isoformat()}/{alias}/{n}")),
                    "request_day": day,
                    "request_ts": ts.replace(microsecond=0),
                    "api_key_hash": hashlib.sha256(alias.encode()).hexdigest(),
                    "api_key_alias": alias,
                    "team_id": team,
                    "end_user_id": f"user-{rng.randint(1, 40):02d}",
                    "model_group": model,
                    "deployment_model": f"{provider}/{model}",
                    "provider": provider,
                    "prompt_tokens": prompt,
                    "completion_tokens": completion,
                    "cached_tokens": cached,
                    "spend": price(model, prompt, completion),
                    "latency_ms": round(latency, 1),
                    "time_to_first_token_ms": round(latency * rng.uniform(0.15, 0.35), 1),
                    "cache_hit": False,
                    "status": status,
                    "error_type": error_type,
                    "client_source": "seed",
                })
    return rows


def missing_days(seeded_days: set[date], today: date, days: int = 30) -> list[date]:
    """The days of [today - days, today - 1] that hold no seed row yet, oldest first."""
    return [today - timedelta(d) for d in range(days, 0, -1) if today - timedelta(d) not in seeded_days]


def days_to_seed(seeded_counts: dict[date, int], history: list[dict]) -> list[date]:
    """Days of `history` whose stored seed rows are missing or differ in number from what the
    generator now produces: missing days, a partly written day, and the previous incident day
    (no longer yesterday, so its volume is an ordinary day's again)."""
    expected = defaultdict(int)
    for r in history:
        expected[r["request_day"]] += 1
    return sorted(day for day, n in expected.items() if seeded_counts.get(day, 0) != n)


def missing_budgets(existing: set[tuple[str, date]], today: date) -> list[dict]:
    """Budget rows for the month of `today` that are not stored yet (one per team)."""
    return [b for b in reference_rows(today)["team_budgets"] if (b["team_id"], b["month"]) not in existing]


def month_projection(history: list[dict], today: date) -> dict[str, float]:
    """Projected month-end spend per team, as budget_burn computes it from these rows: the
    month's daily rate (spend so far / day of month) from the 3rd on, the average of the
    7 days before on the 1st and 2nd; times the days in the month."""
    first = today.replace(day=1)
    days_in_month = calendar.monthrange(today.year, today.month)[1]
    spend = defaultdict(float)
    for r in history:
        if not r["team_id"]:
            continue
        if today.day >= 3 and first <= r["request_day"] <= today:
            spend[r["team_id"]] += r["spend"] / today.day
        elif today.day < 3 and today - timedelta(7) <= r["request_day"] <= today - timedelta(1):
            spend[r["team_id"]] += r["spend"] / 7
    return {t: spend[t] * days_in_month for t in TEAMS}


def reference_rows(today: date) -> dict[str, list[dict]]:
    history = generate_history(today)
    projected = month_projection(history, today)
    if not any(projected.values()):
        # No history to project from: size on the last 30 days.
        days_in_month = calendar.monthrange(today.year, today.month)[1]
        totals = defaultdict(float)
        for r in history:
            if r["team_id"]:
                totals[r["team_id"]] += r["spend"]
        projected = {t: totals[t] / 30 * days_in_month for t in TEAMS}
    budgets = [{"team_id": t, "month": today.replace(day=1),
                "budget_usd": float(math.ceil(projected[t] * BUDGET_FACTOR[t] / 10) * 10)} for t in TEAMS]
    people = [{"email": e, "team_id": t} for e, t in PEOPLE]
    key_map = [{"api_key_alias": k, "owner_email": KEY_OWNERS[k], "team_id": KEYS[k][0]} for k in KEYS]
    return {"team_budgets": budgets, "people": people, "key_team_map": key_map}


REFERENCE_DDL = {
    "team_budgets": "CREATE TABLE IF NOT EXISTS {c}.analytics.team_budgets (team_id VARCHAR, month DATE, budget_usd DOUBLE)",
    "people": "CREATE TABLE IF NOT EXISTS {c}.analytics.people (email VARCHAR, team_id VARCHAR)",
    "key_team_map": "CREATE TABLE IF NOT EXISTS {c}.analytics.key_team_map (api_key_alias VARCHAR, owner_email VARCHAR, team_id VARCHAR)",
}


def sql_literal(value) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, datetime):
        return f"TIMESTAMP '{value.isoformat(sep=' ')}'"
    if isinstance(value, date):
        return f"DATE '{value.isoformat()}'"
    return "'" + str(value).replace("'", "''") + "'"


def insert_sql(table: str, rows: list[dict]) -> str:
    cols = list(rows[0])
    values = ", ".join("(" + ", ".join(sql_literal(r[c]) for c in cols) + ")" for r in rows)
    return f"INSERT INTO {table} ({', '.join(cols)}) VALUES {values}"


def log(msg: str) -> None:
    print(f"[seed] {msg}", flush=True)


def main() -> int:
    """Top up the history (missing or changed days of the last 30) and the reference tables
    (people and the key map once, budgets for the current month). Safe to run at every start."""
    today = date.today()
    c = config.CATALOG
    sink_pw = config.env("QOD_SVC_SINK_PASSWORD", "demo-svc-sink-password")
    ops_pw = config.env("QOD_OPS_PASSWORD", "demo-ops-password")
    table = f"{c}.telemetry.llm_requests"

    with flight.connect("svc_sink", sink_pw) as conn:
        flight.query(conn, REQUESTS_DDL.format(schema=f"{c}.telemetry"), retry_for=120)
        flight.query(conn, PARTITION_DDL.format(schema=f"{c}.telemetry"))
        history = generate_history(today)
        counts = dict(flight.query(conn, f"SELECT request_day, count(*) FROM {table} WHERE client_source = 'seed' "
                                         f"AND request_day >= DATE '{today - timedelta(30)}' GROUP BY 1"))
        todo = days_to_seed(counts, history)
        for day in todo:
            if counts.get(day):
                flight.query(conn, f"DELETE FROM {table} WHERE client_source = 'seed' AND request_day = DATE '{day}'",
                             retry_for=120)
            rows = [r for r in history if r["request_day"] == day]
            for i in range(0, len(rows), 2000):
                # the sink writes to the same table: a commit it wins is retried
                flight.query(conn, insert_sql(table, rows[i:i + 2000]), retry_for=120)
        if todo:
            log(f"history topped up: {len(todo)} day(s) written, {todo[0]} to {todo[-1]}")
        else:
            log("history already seeded for the last 30 days, skipped")

    with flight.connect("ops", ops_pw) as conn:
        reference = reference_rows(today)
        for name in ("people", "key_team_map", "team_budgets"):
            flight.query(conn, REFERENCE_DDL[name].format(c=c))
        for name in ("people", "key_team_map"):
            if flight.query(conn, f"SELECT count(*) FROM {c}.analytics.{name}")[0][0]:
                log(f"analytics.{name} already seeded, skipped")
                continue
            flight.query(conn, insert_sql(f"{c}.analytics.{name}", reference[name]))
            log(f"analytics.{name} seeded: {len(reference[name])} rows")
        existing = set(flight.query(conn, f"SELECT team_id, month FROM {c}.analytics.team_budgets"))
        budgets = missing_budgets(existing, today)
        if budgets:
            flight.query(conn, insert_sql(f"{c}.analytics.team_budgets", budgets))
            log(f"analytics.team_budgets seeded for {today.replace(day=1)}: {len(budgets)} rows")
        else:
            log("analytics.team_budgets already seeded for this month, skipped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
