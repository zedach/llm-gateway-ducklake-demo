# LLM gateway analytics on DuckLake

[![CI](https://github.com/zedach/llm-gateway-ducklake-demo/actions/workflows/smoke.yml/badge.svg)](https://github.com/zedach/llm-gateway-ducklake-demo/actions/workflows/smoke.yml) [![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE) [![Quack on Demand 0.15.1](https://img.shields.io/badge/Quack_on_Demand-0.15.1-orange)](https://github.com/starlake-ai/qod) [![DuckDB 2.0](https://img.shields.io/badge/DuckDB-2.0-yellow)](https://duckdb.org)

A runnable demo of a governed analytics path for an enterprise LLM gateway: every request that goes through LiteLLM lands in DuckLake through Quack on Demand (QoD), Starflow turns the raw telemetry into modeled tables, and Superset reads them over Arrow Flight SQL. QoD enforces row-level security, author stamping and branches on the server, for people, BI, the transforms and an AI agent alike.

Inspired by the Starlake blog post [LiteLLM telemetry in DuckLake, without an export pipeline](https://docs.starlake.ai/blog/litellm-ducklake-sink); built with three open source Starlake projects: litellm-ducklake-sink, Quack on Demand and Starflow.

![The LLM gateway dashboard in Superset, signed in as support_lead: spend, budget, requests and tokens of the support team only](docs/screenshots/dashboard-support-lead.png)

Signed in as `support_lead`, Superset shows the support team only: QoD filters the rows on the server, whatever the client.

![The demo's architecture: the clients of Quack on Demand on the left, grouped by what they do (LiteLLM and the seed write; Starflow and the scripted agent read and write; Superset and the marimo notebook read), QoD in the middle with its Flight SQL, Quack, MCP and REST entry points and its grants, row policies and author stamping, and DuckLake on the right, with a Postgres catalog and SeaweedFS S3 for the Parquet files](docs/diagrams/architecture.svg)

The arrows follow the data. Ports, principals, services and the design choices: [Architecture](docs/guide/architecture.md).

## What the demo shows

- **Cost per team from the gateway's own telemetry.** The sink writes every LiteLLM request into DuckLake, and three Starflow transforms turn it into spend per team, budget burn and cost anomalies on one Superset dashboard. See [Run it and explore](docs/guide/run-and-explore.md).
- **Row-level security decided by QoD for every client, Superset users included.** Superset queries QoD as the signed-in user's principal, and QoD filters the rows on the server: `admin` sees every team, `support_lead` only support. See [What you see](docs/guide/run-and-explore.md#what-you-see).
- **An agent writes on a branch, a person merges.** The agent's token can write only on a branch; it fixes a reference table there and proposes the merge, and `ops` merges. See [An agent writes on a branch](docs/guide/agent-on-a-branch.md).
- **The same policy at every door.** A notebook reads the same table over Arrow Flight SQL and over DuckDB's Quack protocol, as two principals, and gets the same rows at both doors. See [Same policy at every door](docs/guide/same-policy-every-door.md).

## Terms

- [DuckLake](https://ducklake.select): an open table format that keeps its catalog in a SQL database (here Postgres) and its data as Parquet files in an object store (here SeaweedFS).
- [Quack on Demand](https://github.com/starlake-ai/qod) (QoD): a server that runs DuckDB nodes on a DuckLake catalog and serves them over Arrow Flight SQL and DuckDB's Quack protocol, with authentication, grants and row policies.
- [Starflow](https://github.com/starlake-ai/starflow): the transform engine that builds the modeled tables from SQL. Its Docker image is still published as `starlakeai/starlake`, the project's earlier name.
- [litellm-ducklake-sink](https://github.com/starlake-ai/litellm-ducklake-sink): a LiteLLM callback that writes each request to DuckLake through QoD.
- **Tenant**: QoD's top-level isolation unit; the demo has one, `acme`. A **pool** is a group of DuckDB nodes serving one database for one workload (`bi` here). A **principal** is a QoD user or service identity with its own grants. A **PAT** is a personal access token of a principal; the agent's is restricted to branches. A **branch** is a zero-copy fork of the database where writes are isolated until a person merges them.

## What this is not

This is a demo. LiteLLM answers with mock responses by default, and one fictional company, `acme`, lives in one QoD tenant with row-level security per team.

It is not set up for production: TLS is off inside Compose, every password is a demo default, and the transforms run in a loop every two minutes. Every published port is bound to `127.0.0.1`, so the demo is reachable from this machine only. See [Known limits](docs/guide/known-limits.md) and [Going to production](docs/guide/production.md).

## Quick start

You need Docker with Compose v2.20 or later (`docker compose wait` appeared in 2.20), about 8 GB of memory for Docker, 20 GB of free disk, and ports 4000, 8088, 8888, 9494, 20900 and 31338 free. For the tests and the notebook you also need [uv](https://docs.astral.sh/uv/), which installs the Python 3.12 they run on. The notebook and the test helpers assume the default ports 31338, 9494 and 20900: changing them in `.env` breaks both. On Windows, run from a WSL2 shell with the repository on the WSL2 file system. No provider API key is needed.

From a clone of this repository:

```bash
docker compose up -d && docker compose wait superset-init
```

The first run builds three images and downloads the others; later runs start in about two minutes. `docker compose wait` returns when the last setup step has finished, with its exit code.

| What | Where | Demo login |
|---|---|---|
| Superset | http://localhost:8088 | `admin` / `admin` (every team), `support_lead` / `support-lead` (the support team), `ops` / `ops` (also the branch preview) |
| QoD console | http://localhost:20900/ui | `admin` / `demo-admin-password`, or tenant `acme` with `ops` / `demo-ops-password` |
| SeaweedFS file browser | http://localhost:8888/buckets/ducklake/ | none (read-only, on this machine only) |

To stop: `docker compose down` keeps the data, `docker compose down -v` removes it. The bootstrap writes `.demo/` (credentials) through a bind mount; on Linux the Docker daemon creates it as root, so removing it needs `sudo`. Every QoD principal, the other URLs and the optional Starflow UI are in [Run it and explore](docs/guide/run-and-explore.md).

## Screenshots

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/dashboard-admin.png" alt="The LLM gateway dashboard signed in as admin"></td>
    <td width="50%"><img src="docs/screenshots/dashboard-support-lead.png" alt="The same dashboard signed in as support_lead"></td>
  </tr>
  <tr>
    <td>The dashboard as <code>admin</code>: every team.</td>
    <td>The same dashboard as <code>support_lead</code>: only the support team's rows, filtered by QoD.</td>
  </tr>
</table>

![The branch preview dashboard signed in as ops](docs/screenshots/dashboard-branch-preview.png)

The branch preview dashboard as `ops`: the agent's branch, before anyone merges it.

![The QoD console's Branches tab](docs/screenshots/qod-branches.png)

The QoD console as `ops`: the agent's change set and its merge proposal.

![The every-door notebook in app mode](docs/screenshots/notebook-every-door.png)

The notebook: daily spend per team at both doors, as `support_lead` and as `analyst`.

![The SeaweedFS file browser](docs/screenshots/seaweedfs-parquet.png)

The lake's Parquet files in SeaweedFS: one day's partition of `telemetry.llm_requests`.

![Starflow's web UI](docs/screenshots/starflow.png)

Starflow's web UI on this project: the three transforms, `budget_burn`'s SQL and its table profile.

## The guide

| Chapter | What it covers |
|---|---|
| [Architecture](docs/guide/architecture.md) | the services, the request path, the design choices |
| [Run it and explore](docs/guide/run-and-explore.md) | requirements, URLs, every principal, what each user sees |
| [An agent writes on a branch](docs/guide/agent-on-a-branch.md) | the agent scenario as a storyboard, and its scripted replay |
| [Same policy at every door](docs/guide/same-policy-every-door.md) | the clients, their protocols, and the notebook that compares two doors |
| [Key snippets](docs/guide/key-snippets.md) | the sink settings, a transform, the row policy, the branch-only token, the identity mapping |
| [Going to production](docs/guide/production.md) | single sign-on, signing keys, TLS, tenants, scheduling, lake maintenance, state |
| [Real keys and a real agent](docs/guide/real-keys-and-agents.md) | real provider calls, and Claude Code on QoD's MCP endpoint |
| [Known limits](docs/guide/known-limits.md) | what the demo does not do, or does only in part |

## License

Apache 2.0, see [LICENSE](LICENSE).
