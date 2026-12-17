# LLM gateway analytics on DuckLake

[![CI](https://github.com/zedach/llm-gateway-ducklake-demo/actions/workflows/smoke.yml/badge.svg)](https://github.com/zedach/llm-gateway-ducklake-demo/actions/workflows/smoke.yml) [![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE) [![Quack on Demand 0.15.3](https://img.shields.io/badge/Quack_on_Demand-0.15.3-orange)](https://github.com/starlake-ai/qod) [![DuckDB 2.0](https://img.shields.io/badge/DuckDB-2.0-yellow)](https://duckdb.org)

acme, a fictional company, sends its LLM calls through one gateway, LiteLLM, and follows what each team spends against a monthly budget. Two API keys, `legacy-1` and `legacy-2`, were created before they were given a team: their spend is logged, but charged to no team. The dashboard shows that spend as `unattributed`.

The fix is two team names in a reference table that the spend figures read. In this demo, an AI agent prepares the change without writing to main, which is the production data. It works on a branch (a zero-copy fork of the database), a preview dashboard shows the branch, and a person merges.

Everything runs on your machine, with mock model answers and no provider key. Requests land in DuckLake through Quack on Demand (QoD). Starflow turns them into spend per team, budget burn and cost anomalies, and Superset shows the results. QoD decides on the server who reads and writes what.

**[Quick start](#quick-start)**, then **[replay the story](#replay-the-story)**.

The blog post [An AI agent proposes, a person merges: a data fix with QoD](https://blog.starlake.ai/agent-writes-on-a-branch) tells this story step by step and explains what QoD does at each one. An earlier post, [LiteLLM telemetry in DuckLake, without an export pipeline](https://blog.starlake.ai/litellm-ducklake-sink), covers how the requests reach DuckLake.

The demo is built with three open source Starlake projects: litellm-ducklake-sink, Quack on Demand and Starflow.

![The LLM gateway dashboard signed in to Superset as admin: the spend by team chart has an unattributed bar, and the keys legacy-1 and legacy-2 are listed as unattributed](docs/screenshots/dashboard-admin.png)

The starting point, signed in to Superset as `admin`: the `unattributed` bar, and the two keys in the top keys table.

## Who is who

The people are fictional; the principals and their rights are the ones the demo creates in QoD.

| Who | Job | Door, and why | What QoD allows |
|---|---|---|---|
| `analyst` (Superset login `admin`) | follows spend across teams | Superset for the charts; a marimo notebook (Flight SQL or Quack) for dataframes | reads every table |
| `support_lead` | answers for the support budget | Superset: a ready dashboard, no SQL to write | reads support rows only |
| `ops` | decides what reaches main | Superset's branch preview to check figures; SQL over Flight SQL to correct main by hand; the QoD console to merge | tenant admin |
| `agent` | prepares the data fix | QoD's MCP server, tools a program can call; scripted, or Claude Code | its token writes on a branch only; cannot merge |
| `svc_sink` | records gateway requests | Flight SQL, from the LiteLLM callback | writes `telemetry.*` |
| `svc_starflow` | rebuilds the modeled tables | Flight SQL over JDBC | writes three modeled tables |

Superset reaches QoD over Arrow Flight SQL, as the principal of the signed-in user. The Superset login `admin` is not QoD's superuser `admin`, which only the setup and the console use. Terms such as tenant, pool and principal: [Architecture](docs/guide/architecture.md#terms).

## The story

**1. The gap shows.** Reading all teams, `analyst` sees spend that no team pays, and reports it to `ops`. `support_lead` cannot see it: the gateway recorded no team for these keys.

**2. The agent prepares the fix on a branch.** `ops` asks for it. The agent's token is branch-only: its `UPDATE` on main is refused (`write_requires_branch`). On the branch `agent-attribution-fix`, it takes each key owner's team from `analytics.people`: `legacy-1` goes to `support`, `legacy-2` to `product`.

**3. Meanwhile, `ops` corrects one key on main.** `ops` learns that Ben, who owns `legacy-2`, has moved to the data team, and that `analytics.people` is not up to date yet. `ops` sets `legacy-2` to `data` by hand.

**4. The agent proposes the merge.** With main winning conflicts, the proposal reports one cell conflict, on `legacy-2`. The agent cannot merge it (`403 admin_required`). `ops` checks the branch's figures on **LLM gateway (branch preview)**, where the `unattributed` bar is gone.

![The branch preview dashboard signed in as ops: no unattributed bar, legacy-1 under support and legacy-2 under product](docs/screenshots/dashboard-branch-preview.png)

**5. `ops` merges knowingly.** The QoD console shows `ops` the changed rows, the proposer and the conflict. The agent did right with what the tables say, `ops` knows something they do not, and QoD reports the disagreement before the merge.

![The QoD console's Branches tab as ops: the branch, its two updated rows, one cell conflict and the merge request by agent](docs/screenshots/qod-branches.png)

**6. Main changes.** The merge is one snapshot, authored by `ops`, whose message names `agent`. On reload, **LLM gateway** has no `unattributed` bar: `legacy-1` counts for `support`, `legacy-2` for `data`. The budget chart, which is monthly, follows after Starflow's next run (every two minutes).

Chart by chart, with a real agent's chat, the row diff and the ledger: [An agent writes on a branch](docs/guide/agent-on-a-branch.md).

## Quick start

You need Docker with Compose v2.20 or later, about 8 GB of memory for Docker, 20 GB of free disk, and ports 4000, 8088, 8888, 9494, 20900 and 31338 free. No provider API key is needed. [Run it](docs/guide/run-and-explore.md#run-it) covers Windows, `uv` for the tests and the notebook, and changing ports.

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

## Replay the story

A scripted agent makes the same MCP calls with its own token. It needs no model and no key. It stops where you look at the dashboard and where you merge.

```bash
docker compose run --rm agent reset
# steps 1 to 3 of the replay: write on main refused, branch, fix on the branch
docker compose run --rm --entrypoint python agent -c "from agent.replay import replay; replay(1, 3)"
```

Open **LLM gateway (branch preview)** at http://localhost:8088 as `ops` / `ops`; if its charts fail at first, reload within a minute. Then:

```bash
# steps 4 to 7: ops changes legacy-2 on main, the agent proposes, its merge is refused
docker compose run --rm --entrypoint python agent -c "from agent.replay import replay; replay(4, 7)"
```

Now merge: http://localhost:20900/ui, tenant `acme`, `ops` / `demo-ops-password`, **Branches**, **merge**. Reload **LLM gateway**. `docker compose run --rm agent reset` puts the two keys back, and `docker compose run --rm agent replay` runs all nine steps at once, merge included.

## Same rows whatever the door

QoD filters the rows on the server, so `support_lead` gets the support team only, in Superset and in code: [Same policy at every door](docs/guide/same-policy-every-door.md).

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/dashboard-support-lead.png" alt="The LLM gateway dashboard signed in as support_lead: the support team only"></td>
    <td width="50%"><img src="docs/screenshots/notebook-every-door.png" alt="The every-door notebook in app mode: the same rows at both doors, as support_lead then as analyst"></td>
  </tr>
  <tr>
    <td>The same dashboard as <code>support_lead</code>.</td>
    <td>The notebook: daily spend per team at both doors.</td>
  </tr>
</table>

## How it works

![The demo's architecture: the clients of Quack on Demand on the left, grouped by what they do (LiteLLM and the seed write; Starflow and the scripted agent read and write; Superset and the marimo notebook read), QoD in the middle with its Flight SQL, Quack, MCP and REST entry points and its grants, row policies and author stamping, and DuckLake on the right, with a Postgres catalog and SeaweedFS S3 for the Parquet files](docs/diagrams/architecture.svg)

The arrows follow the data. Ports, services and the design choices: [Architecture](docs/guide/architecture.md). What the dashboard holds and what each user sees: [Run it and explore](docs/guide/run-and-explore.md#what-you-see).

## What this is not

This is a demo. LiteLLM answers with mock responses by default, and one fictional company, `acme`, lives in one QoD tenant with row-level security per team.

It is not set up for production: TLS is off inside Compose, every password is a demo default, and the transforms run in a loop every two minutes. Every published port is bound to `127.0.0.1`, so the demo is reachable from this machine only. See [Known limits](docs/guide/known-limits.md) and [Going to production](docs/guide/production.md).

## Also in the stack

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/seaweedfs-parquet.png" alt="The SeaweedFS file browser"></td>
    <td width="50%"><img src="docs/screenshots/starflow.png" alt="Starflow's web UI"></td>
  </tr>
  <tr>
    <td>The lake's Parquet files in SeaweedFS: one day's partition of <code>telemetry.llm_requests</code>.</td>
    <td>Starflow's web UI (optional): the three transforms, <code>budget_burn</code>'s SQL and its table profile.</td>
  </tr>
</table>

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

To contribute, see [CONTRIBUTING.md](CONTRIBUTING.md). To report a vulnerability, see [SECURITY.md](SECURITY.md).
