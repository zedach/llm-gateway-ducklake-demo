"""Same policy at every door: QoD's row policy, reached from code through ADBC.

A marimo notebook. Open it with `uv run marimo edit notebooks/same_policy_every_door.py`, or run
it as a script with `uv run python notebooks/same_policy_every_door.py`. Needs the stack up.
"""

import marimo

__generated_with = "0.25.2"
app = marimo.App(width="medium")

with app.setup:
    import json
    import os
    import urllib.parse

    import adbc_driver_flightsql.dbapi as flightsql
    import altair as alt
    import marimo as mo
    import polars as pl
    from adbc_driver_flightsql import DatabaseOptions

    try:  # no wheel for macOS on Intel: the notebook then shows the Flight SQL door only
        from adbc_driver_quack import dbapi as quack
    except ImportError:
        quack = None

    HOST = os.environ.get("QOD_HOST", "localhost")
    TENANT, POOL = "acme", "bi"
    # The rows every door reads: complete days, so live traffic does not move the comparison.
    QUERY = (
        "SELECT request_day, team_id, model_group, requests, spend "
        "FROM acme_gateway.analytics.daily_team_spend WHERE request_day < current_date"
    )
    # The charts: daily spend per team, complete days only.
    SPEND_BY_DAY = (
        "SELECT request_day, team_id, sum(spend) AS spend "
        "FROM acme_gateway.analytics.daily_team_spend WHERE request_day < current_date "
        "GROUP BY ALL ORDER BY request_day, team_id"
    )
    # Team colors are the dashboard's (label_colors in the Superset dashboard template).
    TEMPLATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "superset", "dashboard_template.json")


@app.function
def password(user: str) -> str:
    """The demo password of a QoD principal: from QOD_<USER>_PASSWORD, else .demo/credentials.json."""
    from_env = os.environ.get(f"QOD_{user.upper()}_PASSWORD")
    if from_env:
        return from_env
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".demo", "credentials.json")
    with open(path) as f:
        return json.load(f)[user]["password"]


@app.function
def flight_sql_door(user: str, sql: str = QUERY) -> pl.DataFrame:
    """Arrow Flight SQL through ADBC (port 31338): user and password, plus the tenant and pool
    call headers QoD routes on."""
    header = DatabaseOptions.RPC_CALL_HEADER_PREFIX.value
    db_kwargs = {"username": user, "password": password(user), header + "tenant": TENANT, header + "pool": POOL}
    with flightsql.connect(f"grpc://{HOST}:31338", db_kwargs=db_kwargs, autocommit=True) as conn, conn.cursor() as cur:
        cur.execute(sql)
        return pl.from_arrow(cur.fetch_arrow_table())


@app.function
def quack_door(user: str, sql: str = QUERY) -> pl.DataFrame:
    """DuckDB's Quack protocol through ADBC (port 9494): the same tenant, pool, user and password,
    as QoD's Quack token."""
    if quack is None:
        raise RuntimeError("adbc-driver-quack is not installed on this platform")
    token = urllib.parse.urlencode({"tenant": TENANT, "pool": POOL, "user": user, "password": password(user)})
    with quack.connect(uri=f"quack://{HOST}:9494", db_kwargs={"adbc.quack.token": token}) as conn, conn.cursor() as cur:
        cur.execute(sql)
        return pl.from_arrow(cur.fetch_arrow_table())


@app.function
def doors() -> dict:
    """The doors available on this machine."""
    found = {"Flight SQL (ADBC)": flight_sql_door}
    if quack is not None:
        found["Quack (ADBC)"] = quack_door
    return found


@app.function
def teams(frame: pl.DataFrame) -> list:
    return sorted(frame["team_id"].unique().to_list(), key=str)


@app.function
def sample(frame: pl.DataFrame) -> pl.DataFrame:
    """The five latest rows, spend rounded to the cent."""
    return frame.sort(["request_day", "model_group"], descending=[True, False]).head(5).with_columns(
        pl.col("spend").round(2))


@app.function
def team_colors() -> dict:
    """The team colors of the Superset dashboards, so the notebook and the dashboards agree."""
    with open(TEMPLATE) as f:
        label_colors = json.load(f)["label_colors"]
    return {team: label_colors[team] for team in ("data", "product", "support", "unattributed")}


@app.function
def spend_by_day(user: str) -> pl.DataFrame:
    """Daily spend per team as `user`, through every door, with a `door` column."""
    return pl.concat([door(user, SPEND_BY_DAY).with_columns(pl.lit(name).alias("door"))
                      for name, door in doors().items()])


@app.function
def spend_chart(user: str) -> alt.FacetChart:
    """One panel per door, side by side, on the same y scale."""
    frame = spend_by_day(user)
    colors = {team: color for team, color in team_colors().items() if team in teams(frame)}
    return (
        alt.Chart(frame)
        .mark_line(point=alt.OverlayMarkDef(size=18))
        .encode(
            x=alt.X("request_day:T", title=None),
            y=alt.Y("spend:Q", title="Spend per day (USD)"),
            color=alt.Color("team_id:N", title="Team",
                            scale=alt.Scale(domain=list(colors), range=list(colors.values()))),
            tooltip=["door:N", "request_day:T", "team_id:N", alt.Tooltip("spend:Q", format="$,.2f")],
        )
        .properties(width=330, height=220)
        .facet(column=alt.Column("door:N", title=None))
        .resolve_scale(y="shared")
        .properties(title=f"Daily spend per team, as {user}")
    )


@app.cell
def _():
    mo.md(r"""
    # Same policy at every door

    The dashboards read QoD over Arrow Flight SQL; the agent works through QoD's MCP server.
    Here the same table, `analytics.daily_team_spend`, is read from code through
    [ADBC](https://arrow.apache.org/adbc/), by two of QoD's doors: Arrow Flight SQL and
    DuckDB's Quack protocol. Each door authenticates the principal and QoD applies that
    principal's grants and row policies on the server, so the rows depend only on who asks.
    """)
    return


@app.cell
def _():
    lead = {name: door("support_lead") for name, door in doors().items()}
    mo.vstack([mo.md("## As `support_lead`")]
              + [mo.md(f"**{name}**: {len(frame)} rows, teams {teams(frame)}") for name, frame in lead.items()]
              + [mo.accordion({f"Latest rows, {name}": sample(frame) for name, frame in lead.items()})])
    return (lead,)


@app.cell
def _():
    spend_chart("support_lead")
    return


@app.cell
def _(lead):
    frames = [f.sort(f.columns) for f in lead.values()]
    same = all(f.equals(frames[0]) for f in frames[1:])
    mo.md(f"Every door returns the same rows for `support_lead`: **{same}**, and only the support team: "
          f"**{all(teams(f) == ['support'] for f in frames)}**.")
    return


@app.cell
def _():
    analyst = {name: door("analyst") for name, door in doors().items()}
    mo.vstack([mo.md("## As `analyst`")] + [
        mo.md(f"**{name}**: {len(frame)} rows, teams {teams(frame)}") for name, frame in analyst.items()
    ])
    return


@app.cell
def _():
    spend_chart("analyst")
    return


if __name__ == "__main__":
    app.run()
