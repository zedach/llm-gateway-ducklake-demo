# Going to production

This chapter lists what the demo simplifies and what a production deployment changes. It needs no running stack.

- **Single sign-on.** Put Superset, LiteLLM and QoD behind your identity provider: Superset's OAuth/OIDC login, LiteLLM's SSO for its admin UI, and QoD's OIDC and JWT authentication for its console, REST and Flight SQL. With single sign-on, the Superset user's identity comes from the identity provider, and the mapping to QoD principals can follow the provider's claims instead of `QOD_SUPERSET_PRINCIPALS`.
- **Signing keys.** The demo shares one HMAC secret between Superset (signs) and QoD (verifies), so anyone who reads QoD's configuration can sign for any principal. In production, use an asymmetric key: Superset keeps the private key, and QoD gets only the public key (`JWT_PUBLIC_KEY_PATH`), which can verify tokens but not sign them.
- **TLS.** QoD runs with TLS off inside Compose. Turn on TLS on the Flight SQL edge and the Quack port with real certificates, and use `grpc+tls://` in the sink and `tls=true` in the Superset URI. The `qod` dialect then verifies the server certificate; `tls_verify=false` turns that off and is meant only for a self-signed certificate you trust.
- **Tenants.** This demo uses one tenant with row-level security on `team_id`. Giving each team its own QoD tenant (and database) is the alternative when teams must not share a catalog at all.
- **Orchestration.** The Starflow runner is a loop with a sleep. A real deployment schedules the same tasks with an orchestrator (Starflow generates DAGs for Airflow and others), with retries and alerts.
- **Refresh cadence.** The demo refreshes the three modeled tables every 120 s and rewrites them at each refresh. Measured on one machine with the default interval: a cycle takes about 5 s, and after 17 hours the lake held 2 598 snapshots for 6 MB of files. In production, schedule the transforms at the cadence the dashboards need (hourly or daily), and write incrementally where a model allows it instead of rewriting whole tables.
- **Lake maintenance.** Nothing maintains the lake in the demo: snapshots are never expired, and the sink's small batches stay inlined in the Postgres catalog ([Architecture](architecture.md#why-this-design)), so the catalog database grows with the live traffic. QoD has a managed maintenance policy per database, and it is opt-in: on this stack `GET /api/maintenance/policy?tenant=acme&tenantDb=acme_gateway` returns `enabled: false`, a retention of 7 days and the schedule `0 3 * * *`. In production, enable it per database, schema or table with `POST /api/maintenance/policy/upsert`.
  - A run is a chain of steps: flush the inlined rows to Parquet, expire snapshots past the retention, merge small files, rewrite files with many deletes, clean up old files and remove orphans. The console's **Maintenance** page lists them as `flush`, `expire`, `merge`, `rewrite`, `cleanup` and `orphans`.
  - Pinned snapshots, and anything at or after the fork of an open branch, are kept. These retention rules come from reading QoD's source; they were not re-checked against QoD 0.15.1's behaviour, nor against 0.15.3, which the demo now runs.
  - The steps call DuckLake's own functions, which QoD reserves to its `superuser` class.
  - The page can also start a run by hand (*Advanced: run maintenance now*): a run limited to `flush`, started there as `ops`, succeeded in under a second on this stack.

  ![QoD console, Maintenance page: the policy is off, and one manual run, limited to flush, succeeded](../screenshots/qod-maintenance.png)

- **State and secrets.** Use a managed Postgres with backups, an object store with lifecycle rules, secrets from a secret manager instead of `.env` defaults, and a persistent spool directory for the sink (`DUCKLAKE_SINK_SPOOL_DIR`). Expire old telemetry on the QoD side.
- **Exact spend.** The sink delivers at least once; the transforms deduplicate by `request_id`.
