# Same policy at every door

This chapter shows that a principal gets the same rows whatever client and protocol it uses, with a notebook that compares two doors. You need the stack running, and `uv` for the notebook.

Every client in the demo reaches the data through QoD, each as a named principal, and QoD applies that principal's grants and row policies on the server. Which door or tool is used does not change the rows.

| Client | Door | Authenticates as |
|---|---|---|
| Superset dashboards | Arrow Flight SQL, through `flightsql-dbapi` (a fork) and the `qod` dialect | the signed-in Superset user's QoD principal (short-lived token) |
| The notebook | Arrow Flight SQL through ADBC (`adbc-driver-flightsql`) | a principal's user and password |
| The notebook | DuckDB's Quack protocol through ADBC (`adbc-driver-quack`) | the same, as QoD's Quack token |
| The agent | QoD's MCP server | its branch-only personal access token |
| Starflow, the sink | Arrow Flight SQL (JDBC, and the sink's own client) | `svc_starflow`, `svc_sink` |

`notebooks/same_policy_every_door.py` is a [marimo](https://marimo.io) notebook that reads `analytics.daily_team_spend` into Polars through both ADBC doors, first as `support_lead`, then as `analyst`. As `support_lead`, both doors return the same rows, all of the support team; as `analyst`, every team. A query on a table outside the principal's grants is refused the same way at both doors; `tests/stack/test_every_door.py` checks it.

```bash
uv run marimo edit notebooks/same_policy_every_door.py   # interactive
uv run python notebooks/same_policy_every_door.py         # as a script
```

In app mode (`uv run marimo run notebooks/same_policy_every_door.py`) the notebook also draws daily spend per team over complete days, one panel per door with a shared y scale and the dashboard's team colors: one series as `support_lead`, four as `analyst`.

![The notebook in app mode: daily spend per team at each door, as support_lead then as analyst](../screenshots/notebook-every-door.png)

The ADBC drivers are pinned from PyPI (`adbc-driver-quack` has no wheel for macOS on Intel; there the notebook shows the Flight SQL door only).