# Key snippets

This chapter shows the few lines of configuration and code that carry the demo's behaviour: the sink settings, a transform, the row policy, the branch-only token and the Superset identity mapping. It needs no running stack.

These are excerpts of the repository's files, each explained; they are not meant to be retyped. `tests/unit/test_readme_snippets.py` checks that each one still matches its file.

**The sink settings.** The LiteLLM container loads `litellm_ducklake_sink.callback.instance` (in `config/litellm/config.yaml`) and the sink reads its settings from the environment. It writes through QoD's Flight SQL edge as `svc_sink`, routed to tenant `acme` and pool `bi`, into the `telemetry` schema, flushing every 5 seconds.

<!-- excerpt: compose.yaml -->
```yaml
      DUCKLAKE_SINK_ENDPOINT: grpc://qod:31338
      DUCKLAKE_SINK_USERNAME: svc_sink
      DUCKLAKE_SINK_PASSWORD: ${QOD_SVC_SINK_PASSWORD:-demo-svc-sink-password}
      DUCKLAKE_SINK_TENANT: acme
      DUCKLAKE_SINK_POOL: bi
      DUCKLAKE_SINK_SCHEMA_NAME: telemetry
      DUCKLAKE_SINK_BATCH_INTERVAL: "5"
```

**A Starflow transform.** A task is a YAML file and a SQL file. `OVERWRITE` on an existing table is a `TRUNCATE` followed by an `INSERT`, so the table, its grants and its row policies stay in place across refreshes.

<!-- excerpt: starflow/metadata/transform/analytics/budget_burn.sl.yml -->
```yaml
task:
  name: "budget_burn"
  domain: "analytics"
  table: "budget_burn"
  tags: ["modeled"]
  writeStrategy:
    # On an existing table: TRUNCATE then INSERT, so grants and row policies stay in place.
    type: "OVERWRITE"
```

The projection in `budget_burn.sql` takes the run date as `{{ref_date}}` (the runner passes the current UTC date; the unit tests pass the 1st, the 3rd and the last day of a month). The daily rate is the month's own from the 3rd on, and the average of the previous 7 days on the 1st and 2nd. A team's budget is its latest one up to that month, so a month with no budget written yet takes the previous amount ([Known limits](known-limits.md)). The overrun day is the first day on which that rate reaches the budget:

<!-- excerpt: starflow/metadata/transform/analytics/budget_burn.sql -->
```sql
    CASE
        WHEN daily_rate <= 0 OR daily_rate * days_in_month < budget_usd THEN NULL
        ELSE (month + (greatest(ceil(budget_usd / daily_rate), 1) - 1)::INTEGER)::DATE
    END AS projected_overrun_day
```

**The row-level policy.** The bootstrap gives role `support_reader` a read grant and a row policy on each table the support lead reads, as SQL over Flight SQL:

<!-- excerpt: bootstrap/qod.py -->
```python
SUPPORT_PREDICATE = "team_id = 'support'"
```

<!-- excerpt: bootstrap/qod.py -->
```python
            show(conn, f"CREATE ROW POLICY ON {C}.{target} FOR ROLE support_reader USING ({SUPPORT_PREDICATE})")
```

For the budget table that is `CREATE ROW POLICY ON acme_gateway.analytics.team_budgets FOR ROLE support_reader USING (team_id = 'support');`. QoD applies the predicate to every query of that role, on the server. QoD documents that the node applies it to the query's bound plan, so it also holds through views over the table, and that a write to a table covered by a policy is refused for that role. The demo exercises neither: it has no such view, and `support_reader` only reads.

**The branch-only token.** The agent's personal access token is minted from the agent's own session, so it carries the agent's grants and nothing more; `branchOnly` makes every write on the live database fail with `write_requires_branch`, and every token it mints inherits the flag.

<!-- excerpt: bootstrap/qod.py -->
```python
    pat = rest.post("/api/auth/pat/create", {"name": "agent", "branchOnly": True})["token"]
```

**Superset users as QoD principals.** Every Superset user goes through the same connection, `QoD` (`qod://qod:31338?tenant=acme&pool=bi`), which holds no password; a second one, `QoD (branch preview)`, adds `&branch=agent-attribution-fix`. Before each connection Superset calls `DB_CONNECTION_MUTATOR` with the signed-in user's name; the demo's mutator signs a token for the mapped QoD principal, and the `qod` dialect sends it as `Authorization: Bearer`. QoD verifies it with the same secret (`JWT_SECRET_KEY`) and applies that principal's grants and row policies.

<!-- excerpt: images/superset/superset_config.py -->
```python
DB_CONNECTION_MUTATOR = make_mutator(
    parse_principals(os.environ.get("QOD_SUPERSET_PRINCIPALS", "admin:analyst,support_lead:support_lead,ops:ops")),
    os.environ["QOD_JWT_SECRET"],
)
```

<!-- excerpt: images/superset/qod_superset/qod_superset/identity.py -->
```python
        principal = principals.get(username or "")
        if principal is None:
            raise PermissionError(f"Superset user {username!r} has no QoD principal")
        return url.update_query_dict({"token": sign_token(principal, secret, ttl)}), params
```

The token lives five minutes and carries only the principal's name (`sub`); a role claim in it would grant nothing, since QoD looks the principal up in its own users. Whoever holds the secret can sign for any principal of the tenant, so it stays on the servers (QoD and Superset) and, in production, comes from a secret store. The user-to-principal mapping is configuration (`QOD_SUPERSET_PRINCIPALS`); with single sign-on it would come from the identity provider instead. Superset caches no query result, so one user's rows are never served to another.

Why a dialect of our own: Superset 6.1.0 ships SQLAlchemy 1.4, and the ADBC dialect `sqlalchemy-adbc` requires SQLAlchemy 2. So Superset connects over Arrow Flight SQL through `flightsql-dbapi`, with a small subclass that passes QoD's routing headers (`tenant`, `pool`, `branch`) and the bearer token. The image installs `flightsql-dbapi` 0.2.2 from PyPI, unmodified. Its upstream project, `influxdata/flightsql-dbapi`, is archived, so no further fixes are expected from it. The `qod` dialect works with a token only: 0.2.2 sends the password (Basic-auth) handshake without the routing headers, and QoD refuses it, so a `qod://user:password@...` URL does not work. The image also adds an engine spec that gives Superset DuckDB's SQL and time grains.
