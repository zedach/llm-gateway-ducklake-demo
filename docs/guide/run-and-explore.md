# Run it and explore

This chapter starts the stack on your machine and shows what each user sees in it. You need Docker with Compose v2. The models are mocked, so you need no provider API key.

## Run it

Requirements: Docker with Compose v2.20 or later (`docker compose wait` appeared in 2.20), about 8 GB of memory for Docker, 20 GB of free disk (the images total about 13 GB), and ports 4000, 8088, 8888, 9494, 20900 and 31338 free (9900 too for the optional Starflow UI). Every port is published on `127.0.0.1`, so the demo and its public default passwords are reachable from this machine only. For the tests and the notebook you also need [uv](https://docs.astral.sh/uv/), which installs the Python 3.12 they use. The notebook and the test helpers assume the default ports 31338, 9494 and 20900: changing them in `.env` breaks both. On Windows, run from a WSL2 shell with the repository on the WSL2 file system. No provider API key is needed.

```bash
docker compose up -d && docker compose wait superset-init
```

The first run builds three images and downloads the others; later runs start in about two minutes. `docker compose wait` returns when the last setup step has finished, with its exit code. Running `docker compose up -d` again is safe: the setup steps add what is missing, bring Superset's datasets and charts up to date with the dashboard template, and the seed tops up its days. After you update the repository, `docker compose up -d && docker compose wait superset-init` is enough for the dashboards: `superset-init` reads `bootstrap/`, `gateway_demo/` and `superset/` from your checkout. Keep the `wait`: `up -d` alone does not report a setup that failed.

| What | Where | Login (demo only) |
|---|---|---|
| Superset | http://localhost:8088 | `admin` / `admin` (every team), `support_lead` / `support-lead` (the support team), `ops` / `ops` (also the branch preview) |
| QoD admin console | http://localhost:20900/ui | `admin` / `demo-admin-password`, or tenant `acme` with a principal below |
| LiteLLM | http://localhost:4000 | master key `sk-demo-master-key` |
| SeaweedFS file browser | http://localhost:8888/buckets/ducklake/ | none (read-only, on this machine only) |
| Starflow web UI (optional, profile `ui`) | http://localhost:9900 | `admin@localhost.local` / `admin` |

QoD principals, all in tenant `acme` (passwords in `.env.example`; the bootstrap also writes them, with the agent's token, to `.demo/credentials.json`):

| Principal | Password (demo only) | What it may do |
|---|---|---|
| `ops` | `demo-ops-password` | tenant admin: reviews and merges branches, makes the human fix on main |
| `analyst` | `demo-analyst-password` | reads every table |
| `support_lead` | `demo-support-lead-password` | role `support_reader`: reads six tables, each filtered to `team_id = 'support'` |
| `agent` | `demo-agent-password` | plain user with a branch-only personal access token |
| `svc_sink` | `demo-svc-sink-password` | writes `telemetry.*` (the sink and the seed) |
| `svc_starflow` | `demo-svc-starflow-password` | reads its inputs, writes the three modeled tables only |

To stop: `docker compose down` (keeps the data) or `docker compose down -v` (removes it; the next `up` seeds again).

To move a stack that runs QoD 0.15.1 to 0.15.3, update the repository, remove the `QOD_VERSION=0.15.1` line from `.env` if there is one (it keeps the old version), and run `docker compose up -d`. The data stays. The recreated `qod` container restarts every node, as [QoD 0.15.3's release notes](https://github.com/starlake-ai/qod/blob/v0.15.3/CHANGELOG.md) require. The demo's tools image (`images/tools`, used by the setup steps, the traffic generator and the scripted agent) is tagged with its QoD Python client version, `qod-0.15.3`, so Compose builds it if your machine does not have that tag. The Superset image's tag changed too (`1.0.2`), so the same command builds it. If you set the `qod` alias of [A real agent](real-keys-and-agents.md#a-real-agent), change it to `uvx qod@0.15.3` too.

Starflow's web UI is optional and not started by default. `docker compose --profile ui up -d starflow-ui` serves it on http://localhost:9900 (login `admin@localhost.local` / `admin`) with this repository's project: the three transforms, their SQL and settings, and a profile of each table read through QoD as `svc_starflow`. With it running, stop with `docker compose --profile ui down`, since a plain `down` leaves a profile service in place.

Tests: `uv run pytest tests/unit` runs anywhere; `uv run pytest tests` also checks the running stack.

## What you see

Everyone opens the same dashboard, **LLM gateway**. Superset knows who is signed in; QoD decides which rows they get. Each Superset user is mapped to a QoD principal (`admin` to `analyst`, `support_lead` to `support_lead`, `ops` to `ops`), and Superset queries QoD as that principal. Superset itself holds no data permission and no row filter.

**As `admin`.** Spend of the month against each team's budget with the month-end projection (support is projected over budget), spend by team over the last 30 days including the unattributed share, requests and tokens per day by model, p95 latency and error rate by model, the top API keys by cost over the last 30 days, the cost anomalies of yesterday and today, and, from the raw table, rows per day split into seeded history and live traffic. The live bar is today's: every request the traffic generator sends goes through LiteLLM, the sink, QoD and DuckLake, and shows up there within seconds.

![The dashboard as admin](../screenshots/dashboard-admin.png)

**As `support_lead`.** The same dashboard, the same charts and the same SQL. Superset queries QoD as `support_lead`, and QoD adds the row policy of its role to every query on the server, so each chart holds only the support team's rows: one bar per chart, one anomaly, two API keys. Superset gives `support_lead` access to this dashboard only (a dashboard role); the branch preview is for `ops`.

![The dashboard as support_lead](../screenshots/dashboard-support-lead.png)

The data: about 31 000 seeded requests over the 30 days before the stack started, written with `client_source = 'seed'`, plus live rows whose `client_source` is the generator's User-Agent (`acme-traffic/1.0`). Two keys, `legacy-1` and `legacy-2`, were created before they were given a team; their spend is unattributed until [the agent scenario](agent-on-a-branch.md) fixes it.

**The lake's files.** SeaweedFS's file browser lists the Parquet files DuckLake writes, at http://localhost:8888/buckets/ducklake/. It needs no login and is read-only: it listens on this machine only and refuses writes that are not signed with the key in `config/seaweedfs/security.toml`. It reads the files directly, outside QoD's grants and row policies, so it shows every team's data. `telemetry.llm_requests` is partitioned by `request_day`: a folder `acme_gateway/telemetry/llm_requests/request_day=<date>/` holds Parquet files of that day, mostly the seed's. The generator's live rows arrive a few at a time, and DuckLake keeps such small inserts in its Postgres catalog (data inlining) instead of writing files, so recent days may have no folder.

![SeaweedFS file browser: one day's partition of telemetry.llm_requests](../screenshots/seaweedfs-parquet.png)

**The transforms in Starflow.** Starflow's web UI (optional, see [Run it](#run-it)) shows the project's three transforms in domain `analytics` with their SQL and settings. Its Summary tab profiles each table through QoD as `svc_starflow`; its lineage view does not work against QoD (see [Known limits](known-limits.md)).

![Starflow's web UI: the three transforms and budget_burn's SQL](../screenshots/starflow.png)
