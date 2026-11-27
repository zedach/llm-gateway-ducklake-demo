from datetime import date, timedelta

from seed.generate import generate_history
from tests.stack.conftest import compose
from tests.stack.test_modeled_tables import run_cycle

C = "acme_gateway"
SEED = f"{C}.telemetry.llm_requests WHERE client_source = 'seed'"


def run_seed():
    result = compose("run", "--rm", "seed")
    assert result.returncode == 0, result.stdout[-2000:] + result.stderr[-2000:]
    return result.stdout


def seed_day(stack):
    """The day the seed last ran: the day after its newest history day (robust after midnight)."""
    return stack.sql("ops", f"SELECT max(request_day) FROM {SEED}")[0][0] + timedelta(1)


def window_count(stack, today: date) -> int:
    return stack.sql("ops", f"SELECT count(*) FROM {SEED} AND request_day >= DATE '{today - timedelta(30)}'")[0][0]


def test_seed_once(stack):
    run_seed()
    out = run_seed()
    assert "skipped" in out and "topped up" not in out, out
    today = seed_day(stack)
    assert window_count(stack, today) == len(generate_history(today))


def test_seed_tops_up(stack):
    run_seed()
    today = seed_day(stack)
    yesterday = today - timedelta(1)
    expected = len([r for r in generate_history(today) if r["request_day"] == yesterday])
    stack.sql("ops", f"DELETE FROM {SEED} AND request_day = DATE '{yesterday}'")
    assert stack.sql("ops", f"SELECT count(*) FROM {SEED} AND request_day = DATE '{yesterday}'") == [(0,)]
    out = run_seed()
    assert "topped up: 1 day(s)" in out, out
    assert stack.sql("ops", f"SELECT count(*) FROM {SEED} AND request_day = DATE '{yesterday}'") == [(expected,)]
    before = window_count(stack, today)
    out = run_seed()
    assert "topped up" not in out and window_count(stack, today) == before, out
    # a Starflow cycle may have run while yesterday was missing: rebuild the modeled tables now,
    # so later tests do not see yesterday's anomalies gone until the next cycle
    run_cycle()


def test_budgets_for_the_current_month(stack):
    run_seed()
    month = seed_day(stack).replace(day=1)
    rows = stack.sql("ops", f"SELECT team_id FROM {C}.analytics.team_budgets WHERE month = DATE '{month}' ORDER BY 1")
    assert rows == [("data",), ("product",), ("support",)]


def test_reference_tables_seeded_once(stack):
    for table, expected in (("people", 6), ("key_team_map", 8)):
        assert stack.sql("ops", f"SELECT count(*) FROM {C}.analytics.{table}") == [(expected,)], table


def test_unattributed_keys_have_no_team(stack):
    rows = stack.sql("ops", f"SELECT api_key_alias FROM {C}.analytics.key_team_map WHERE team_id IS NULL ORDER BY 1")
    assert rows == [("legacy-1",), ("legacy-2",)]
