# Architecture

This chapter shows the demo's services, the path from a gateway request to a dashboard, and the design choices behind them. It needs no running stack.

A runnable demo of a governed analytics path for an enterprise LLM gateway: every request that goes through LiteLLM lands in DuckLake through Quack on Demand (QoD), Starflow turns the raw telemetry into modeled tables, and Superset reads them over Arrow Flight SQL. QoD enforces row-level security, author stamping and branches on the server, for people, BI, the transforms and an AI agent alike. The company (`acme`), its teams (`data`, `support`, `product`), people and budgets are fictional.

## Terms

- [DuckLake](https://ducklake.select): an open table format that keeps its catalog in a SQL database (here Postgres) and its data as Parquet files in an object store (here SeaweedFS).
- [Quack on Demand](https://github.com/starlake-ai/qod) (QoD): a server that runs DuckDB nodes on a DuckLake catalog and serves them over Arrow Flight SQL and DuckDB's Quack protocol, with authentication, grants and row policies.
- [Starflow](https://github.com/starlake-ai/starflow): the transform engine that builds the modeled tables from SQL. Its Docker image is still published as `starlakeai/starlake`, the project's earlier name.
- [litellm-ducklake-sink](https://github.com/starlake-ai/litellm-ducklake-sink): a LiteLLM callback that writes each request to DuckLake through QoD.
- **Tenant**: QoD's top-level isolation unit; the demo has one, `acme`. A **pool** is a group of DuckDB nodes serving one database for one workload (`bi` here). A **principal** is a QoD user or service identity with its own grants. A **PAT** is a personal access token of a principal; the agent's is restricted to branches. A **branch** is a zero-copy fork of the database where writes are isolated until a person merges them.

## Components

![The demo's architecture: the clients of Quack on Demand on the left, grouped by what they do (LiteLLM and the seed write; Starflow and the scripted agent read and write; Superset and the marimo notebook read), QoD in the middle with its Flight SQL, Quack, MCP and REST entry points and its grants, row policies and author stamping, and DuckLake on the right, with a Postgres catalog and SeaweedFS S3 for the Parquet files](../diagrams/architecture.svg)

The arrows follow the data. The traffic generator sends OpenAI-style requests to LiteLLM with each team's virtual key, and LiteLLM's sink, `litellm-ducklake-sink`, writes them to QoD. QoD listens on Flight SQL (`:31338`) and Quack (`:9494`), where it applies grants, row policies and author stamping, and on MCP and REST (`:20900`), which serve branches and tokens. Every client connects as a named principal:

| Client | Protocol | Connects as |
|---|---|---|
| `litellm-ducklake-sink` | Flight SQL | `svc_sink` |
| `seed`, 30 days of history | Flight SQL | `svc_sink` and `ops` |
| Starflow runner, every 120 s | Flight SQL, over JDBC | `svc_starflow` |
| Superset | Flight SQL | the signed-in user's QoD principal, with a short-lived JWT |
| marimo notebook | Flight SQL and Quack, over ADBC | a principal's credentials |
| scripted agent | MCP | a branch-only token (PAT) |

The Compose services:

| Service | Image | Role |
|---|---|---|
| `postgres` | `postgres:16.16` | QoD control plane, DuckLake catalog, LiteLLM and Superset metadata |
| `seaweedfs` | `chrislusf/seaweedfs:4.54` | S3 store for DuckLake's Parquet files (bucket `ducklake`) |
| `qod` | `starlakeai/quack-on-demand:0.15.3` | Flight SQL edge, REST, MCP, the DuckDB nodes |
| `litellm` | `litellm/litellm:v1.110.0` + `litellm-ducklake-sink==0.2.0` | the gateway, with mock models and real model names |
| `starflow` | `starlakeai/starlake:1.9.1` | runs the three transforms on a fixed interval |
| `superset` | `apache/superset:6.1.0-py312` + a `qod` dialect | the dashboards |
| `bootstrap`, `seed`, `litellm-bootstrap`, `superset-init` | built from this repository | one-shot setup, idempotent |
| `traffic` | built from this repository | live requests: a burst at startup, then one every 10 s |
| `agent` (profile `agent`) | built from this repository | the scripted agent scenario |
| `starflow-ui` (profile `ui`) | `starlakeai/starlake:1.9.1` | Starflow's web UI on this project, optional |

## Why this design

- **Telemetry lands in storage you control.** The sink writes `llm_requests` into DuckLake, partitioned by `request_day`: large batches become Parquet files in your S3 bucket, and small ones stay in the catalog, a Postgres database (DuckLake's data inlining). There is no export job between the gateway and the lake.
- **Transforms are plain SQL and YAML.** Each Starflow task is a `.sql` file and a short `.sl.yml`; the three run in one process every two minutes. The SQL also runs unchanged in DuckDB, which is how `tests/unit/test_transforms.py` tests it.
- **Spend against budget is a join.** Budgets and the key-to-team map are small DuckLake tables next to the telemetry, so the projection and the attribution of unattributed keys are SQL in the same lake, with no second system.
- **One governed endpoint.** People, BI, the transforms and the agent all go through QoD's Flight SQL edge or its MCP server, as named principals. Grants, row policies, statement history and the DuckLake ledger (every snapshot carries `tenant:acme/user:<name>`) apply to all of them.
- **Row-level security lives in the server, once for every client.** Superset passes on who is signed in, as a short-lived token signed for that user's QoD principal; QoD applies the principal's grants and row policies. There is no row filter in Superset, so a notebook or a SQL client logged in as `support_lead` gets the same rows as the dashboard.
- **Agents write on branches.** The agent works on a zero-copy branch with a token that cannot write main, and a different person approves the three-way merge, so an agent can propose a data fix without being trusted with production.
