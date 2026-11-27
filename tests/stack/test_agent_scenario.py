"""The scripted agent scenario, end to end, against the running stack."""
import pytest

from agent.replay import EXPECTED_MAP, Scenario, replay
from agent.reset import reset
from tests.stack.test_superset import chart_by_prefix, chart_data, superset  # noqa: F401 (fixture)

C = "acme_gateway"
LIVE = f"SELECT count(*) FROM {C}.telemetry.llm_requests WHERE client_source <> 'seed'"


@pytest.fixture(scope="module", autouse=True)
def restore_seed_state(stack):
    """Leave the map as the seed left it, for the tests that expect unattributed spend."""
    yield
    reset()


def outcome(results):
    return [(r.step, r.ok) for r in results]


def legacy_map(stack):
    return dict(stack.sql("ops", f"SELECT api_key_alias, team_id FROM {C}.analytics.key_team_map WHERE api_key_alias LIKE 'legacy-%' ORDER BY 1"))


def test_replay_end_state(stack):
    reset()
    results = replay()
    assert len(results) == 9 and all(r.ok for r in results), [(r.step, r.detail) for r in results if not r.ok]
    assert legacy_map(stack) == EXPECTED_MAP
    assert "admin_required" in results[6].detail


def test_replay_twice_same_result(stack):
    reset()
    first = replay()
    map_one = legacy_map(stack)
    reset()
    second = replay()
    assert outcome(first) == outcome(second)
    assert map_one == legacy_map(stack) == EXPECTED_MAP


def test_reset_restores_the_seed_state(stack):
    reset()
    assert legacy_map(stack) == {"legacy-1": None, "legacy-2": None}


def test_merge_during_live_writes(stack):
    reset()
    scenario = Scenario()
    scenario.run(1, 2)
    live_before = stack.sql("ops", LIVE)[0][0]
    results = scenario.run(3, 9)
    assert all(r.ok for r in results), [(r.step, r.detail) for r in results if not r.ok]
    assert results[7].step.startswith("8") and results[7].ok
    # traffic sends a request every 10 s; the sink flushes every 5 s
    stack.eventually(lambda: stack.sql("ops", LIVE)[0][0] > live_before, timeout=60)


def test_branch_preview_shows_fix(stack, superset):  # noqa: F811
    reset()
    scenario = Scenario()
    results = scenario.run(1, 3)
    assert all(r.ok for r in results)
    try:
        def teams_by_key(title):
            return {r["api_key_alias"]: r["team_id"] for r in chart_data(superset, chart_by_prefix(superset, title, "Top 10 API keys"))}
        preview = stack.eventually(lambda: teams_by_key("LLM gateway (branch preview)"), timeout=60)
        main = teams_by_key("LLM gateway")
        assert preview["legacy-1"] == "support"
        assert main["legacy-1"] == "unattributed"
    finally:
        scenario.run(4, 9)
