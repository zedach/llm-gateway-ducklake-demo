import pytest

from seed.generate import price
from tests.stack.conftest import compose

C = "acme_gateway"
LIVE = f"FROM {C}.telemetry.llm_requests WHERE client_source <> 'seed' AND team_id IS NOT NULL"


def test_live_rows_arrive(stack):
    def check():
        count, min_spend = stack.sql("ops", f"SELECT count(*), min(spend) {LIVE}")[0]
        assert count >= 30, count
        assert min_spend > 0
    stack.eventually(check, timeout=90)
    providers = {r[0] for r in stack.sql("ops", f"SELECT DISTINCT provider {LIVE}")}
    assert {"anthropic", "openai"} <= providers


def test_live_spend_matches_seed_prices(stack):
    """The seed's copied price table agrees with what LiteLLM charges for the same models."""
    rows = stack.sql("ops", f"SELECT model_group, prompt_tokens, completion_tokens, spend {LIVE} AND status = 'success' LIMIT 50")
    assert rows
    for model, p, c, spend in rows:
        assert spend == pytest.approx(price(model, p, c), rel=1e-9), model


def test_live_rows_carry_gateway_identity(stack):
    rows = stack.sql("ops", f"SELECT DISTINCT team_id, api_key_alias {LIVE}")
    teams = {t for t, _ in rows}
    assert teams == {"data", "support", "product"}
    assert all(alias for _, alias in rows)


def test_litellm_bootstrap_idempotent():
    for _ in range(2):
        result = compose("run", "--rm", "litellm-bootstrap")
        assert result.returncode == 0, result.stdout[-2000:] + result.stderr[-2000:]
        assert "created" not in result.stdout, result.stdout
