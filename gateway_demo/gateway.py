"""The LiteLLM side of the demo: teams, virtual keys and the models each key calls."""
from gateway_demo import config

TEAMS = ("data", "support", "product")

# Virtual key alias -> (team, models it calls). The seed history uses the same keys.
KEYS = {
    "data-app-1": ("data", ("claude-sonnet-4-5", "claude-haiku-4-5")),
    "data-batch-1": ("data", ("claude-haiku-4-5", "gpt-4o-mini")),
    "support-bot-1": ("support", ("claude-haiku-4-5",)),
    "support-agent-1": ("support", ("claude-sonnet-4-5",)),
    "product-search-1": ("product", ("gpt-4o-mini",)),
    "product-ui-1": ("product", ("claude-sonnet-4-5", "gpt-4o-mini")),
}


def litellm_url() -> str:
    return config.env("LITELLM_URL", "http://localhost:4000")


def master_key() -> str:
    return config.env("LITELLM_MASTER_KEY", "sk-demo-master-key")


def key_value(alias: str) -> str:
    """Demo-only: virtual keys get a fixed value so the traffic generator can use them."""
    return f"sk-demo-{alias}"
