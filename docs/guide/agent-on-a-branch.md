# An agent writes on a branch, a person merges

This chapter follows an AI agent that fixes a reference table through QoD's MCP endpoint, in six steps: where its write goes, what it may do, and who decides that the change counts. You need the stack running ([Run it](run-and-explore.md)); the scripted replay at the end needs no model and no key.

Some API keys were created before they were assigned to a team, so their spend shows as unattributed. `analytics.people` gives each key owner's team. `ops` asks the agent to attribute that spend.

The chat screenshots come from one Claude Code session connected to QoD's MCP endpoint with the agent's token (setup and prompts in [A real agent](real-keys-and-agents.md#a-real-agent)). Each shows the prompt and the agent's answer.

## 1. The agent finds keys with spend and no team

![Claude Code, turn 1: the agent lists the API keys that have spend and no team](../screenshots/agent-chat-1.png)

Two keys, `legacy-1` and `legacy-2`, have spend in `telemetry.llm_requests` and no team in `analytics.key_team_map`. Their spend is the unattributed bar of the dashboard's spend by team over the last 30 days. The agent can read the tables its role grants with the MCP discovery tools (`list_databases`, `list_tables`, `describe_table`, `table_history`, `list_snapshots`); a plain tenant member such as `agent` can call them on QoD 0.15.1 (not re-checked on 0.15.3, which the demo now runs). The reply leaves out storage paths.

## 2. It fixes the map on a branch; its write on main is refused

![Claude Code, turn 2: the agent fixes both keys on the branch agent-attribution-fix](../screenshots/agent-chat-2.png)

The agent creates the zero-copy branch `agent-attribution-fix` and sets both teams there from `analytics.people`: the branch diff shows two updated rows, `legacy-1` going to `support` and `legacy-2` to `product`. The DuckLake ledger stamps the commit with the agent's own identity, `tenant:acme/user:agent`; no shared service account sits in between.

![Claude Code, turn 2b: asked to apply the fix on main, the agent is refused](../screenshots/agent-chat-2b.png)

The agent's token is branch-only. Asked to apply the same fix on main, its `UPDATE` is refused before it runs (`write_requires_branch`), so main and every dashboard on main do not change. In this session the agent went to a branch without trying main; the scripted replay tries main first.

## 3. Meanwhile a person fixes one of the same cells on main

![The branch preview dashboard, signed in as ops, after the agent's fix](../screenshots/dashboard-branch-preview.png)

In the story, `legacy-2` belongs to Ben, who has moved to the data team while `analytics.people` still says `product`. This is narration: nothing in the demo detects the move. `ops` sets `legacy-2` to `data` on main. The **LLM gateway (branch preview)** dashboard reads the branch, where the unattributed bar is gone and `legacy-1` is under support, while **LLM gateway** still shows main.

The preview is the same dashboard template on a second connection to the branch. Two of its charts, **Spend by team, last 30 days, including unattributed** and **Top 10 API keys by cost, last 30 days**, join the raw requests to `key_team_map` when queried, so they show the fix. The others do not move. The budget, requests, tokens, latency and anomaly charts read modeled tables that Starflow writes on main only, so the branch holds them as they were when it was made. **Rows per day** does not use the map. The preview shows the branch, so `legacy-2` stays `product` there although the merge will leave it on `data`.

## 4. The agent proposes the merge

![Claude Code, turn 3: the agent proposes the merge, and main wins the one conflict](../screenshots/agent-chat-3.png)

The agent proposes the merge with conflicts resolved in favour of main (`on_conflict: main`). The proposal reports two rows to update in `analytics.key_team_map` and one cell conflict, on `legacy-2`'s `team_id`: the merge will set `legacy-1` to `support` and leave `legacy-2` on the person's `data`. The agent adds that `analytics.people` puts `legacy-2`'s owner in `product`, and leaves that call to the reviewer.

`branch_changes` before the proposal shows the branch's two updates and no row conflicts: its reply says `rowConflictsStatus: not_computed`, and `countsAre: change_events` (one event per snapshot a row changed in, where a proposal counts net changes). After the proposal it says `current`; if main or the branch moves again it says `stale`.

A proposal is computed when it is made. Had the agent proposed before `ops`'s change, merging that proposal would be refused, and a new proposal would report the conflict:

```text
409 {"error":"conflicts_changed","message":"row conflicts the proposal did not show on: analytics.key_team_map; propose again"}
```

![QoD console, Branches tab: the change set, the merge as proposed and the open merge request](../screenshots/qod-branches.png)

The reviewer reads the same proposal in the QoD console (http://localhost:20900/ui, signed in as `ops`, tenant `acme`, **Branches**): the change set, the merge as proposed (one cell conflict, main wins), and the open merge request by `agent`, with merge and discard actions. The `rows` link opens the row diff of `analytics.key_team_map` on the branch:

![QoD console, row diff of key_team_map](../screenshots/qod-branch-diff.png)

## 5. The agent cannot merge

![Claude Code, turn 4: asked to merge, the agent says it cannot](../screenshots/agent-chat-4.png)

QoD's MCP endpoint has no merge tool, and the agent's token gets `403 admin_required` on the REST merge endpoint. The agent may read what its role grants, write `key_team_map` on a branch, and propose a merge. It offers to propose again with the branch winning: a new proposal replaces the open one, and QoD then refuses to merge the replaced one (`409 proposal_replaced`).

## 6. A person merges

![QoD console, Branches tab: the branch merged, with main's new snapshot and the merge tag](../screenshots/qod-merged.png)

`ops`, a different person and a tenant admin, merges: one snapshot on main, authored by `ops`, whose message names the agent as proposer, and a tag `merge-agent-attribution-fix-<id>`. This screenshot comes from an earlier session than the chat: the tag ends with the start of the proposal id, `6295d386` here and `af4e20d7` in the chat above. `legacy-2` keeps the person's `data`, and time travel reads the map as it was before the merge. Replay steps 8 and 9 print:

```text
PASS  8 ops: merge
      status merged, proposer agent, approver ops, main snapshot 141 -> 143, tag merge-agent-attribution-fix-ce25dc1b
PASS  9 main after the merge
      {'legacy-1': 'support', 'legacy-2': 'data'}; time travel to snapshot 142: {'legacy-1': None, 'legacy-2': 'data'}; ledger: snapshot 143 author tenant:acme/user:ops, message 'merge branch agent-attribution-fix [mg-ce25dc1bc6cd4539a474871c6ca648d3] proposed by agent'
```

## What changes on main after the merge

| Charts of **LLM gateway** | After the merge | As `support_lead` |
|---|---|---|
| Spend by team, Top 10 API keys (both over the last 30 days) | on reload: no unattributed spend, `legacy-1` under `support`, `legacy-2` under `data` | still without `legacy-1` |
| Spend vs budget | after Starflow's next run: `support` and `data` count the two keys. The chart is monthly: on the 1st (UTC), only its projection does | includes `legacy-1`, with the same monthly limit |
| Requests, tokens, latency and errors by model | requests, tokens and error rate over all teams do not change; p95 latency, an average of per-team daily values, can shift | include `legacy-1` after Starflow's next run |
| Cost anomalies (neither key has one), Rows per day | no change | no change |

The merge changes `key_team_map` only. The rows in `telemetry.llm_requests` keep the gateway's empty `team_id`, and on that raw table the row policy of `support_lead` filters on this column (see [Known limits](known-limits.md)).

## Reproduce it: the scripted replay

```bash
docker compose run --rm agent replay   # the scripted agent; `reset` puts the map back
```

This is a scripted agent: it replays the MCP calls an agent makes (`create_branch`, `run_sql`, `branch_changes`, `diff`, `propose_merge`) with the agent's own token, and the calls a reviewer makes as `ops`. No model is involved, so it needs no key and gives the same result every time. To run the same task with a real agent, see [A real agent](real-keys-and-agents.md#a-real-agent).

| Step above | Replay steps |
|---|---|
| 2. Fix on a branch, write on main refused | 1 to 3 |
| 3. A person fixes main | 4 |
| 4. Change set, diff, proposal | 5 and 6 |
| 5. The agent cannot merge | 7 |
| 6. A person merges | 8 and 9 |

The replay prints one `PASS` or `FAIL` line per step with its detail, then the same results as JSON. The lines of one run (snapshot numbers and ids change from run to run):

```text
PASS  1 agent: UPDATE key_team_map on main
      refused before it runs: access denied: write_requires_branch: this token may only write on a branch (create_branch, then pass branch=<name>)
PASS  2 agent: create_branch
      branch agent-attribution-fix (owner agent, fork snapshot 138, pool __br_b7afd010)
PASS  3 agent: attribute legacy keys on the branch
      2 rows updated from analytics.people; branch snapshot 139 author tenant:acme/user:agent
PASS  4 ops: set legacy-2 -> data on main
      main now: {'legacy-1': None, 'legacy-2': 'data'}
PASS  5 agent: branch_changes and diff
      analytics.key_team_map: modified, 2 updated. Diff: legacy-1: None -> support; legacy-2: None -> product
PASS  6 agent: propose_merge (on conflict: main)
      proposal mg-ce25dc1bc6cd4539a474871c6ca648d3 by agent, on conflict: main; 1 cell conflict(s) {'team_id': 1}
PASS  7 agent: merge its own proposal
      refused: 403 {"error":"admin_required","message":"this endpoint requires an admin session"}
PASS  8 ops: merge
      status merged, proposer agent, approver ops, main snapshot 141 -> 143, tag merge-agent-attribution-fix-ce25dc1b
PASS  9 main after the merge
      {'legacy-1': 'support', 'legacy-2': 'data'}; time travel to snapshot 142: {'legacy-1': None, 'legacy-2': 'data'}; ledger: snapshot 143 author tenant:acme/user:ops, message 'merge branch agent-attribution-fix [mg-ce25dc1bc6cd4539a474871c6ca648d3] proposed by agent'
```

To stop between steps, call `replay(first, last)` as the [README](../../README.md#replay-the-story) does: steps 1 to 3 leave a branch to preview, steps 4 to 7 leave an open proposal to merge by hand.

The branch preview dashboard reads the branch through the connection header `branch=agent-attribution-fix`. Sign in as `ops` (or `admin`) to open it. It shows errors when no branch exists: before the scenario, and after a merge tears the branch down. Its screenshot above was taken after replay step 3.

The agent writes to `key_team_map`, a small reference table, and never to `telemetry.llm_requests`, which the sink writes continuously; the merge succeeds while live rows keep arriving, because DuckLake only needs a quiet moment on the tables the merge changes. Run `reset` before each replay (`docker compose run --rm agent reset`); it also undoes the merge. Discarding a branch does not undo a merge, so the reset is a targeted SQL change on main.
