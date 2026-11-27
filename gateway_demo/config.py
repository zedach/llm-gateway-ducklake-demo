"""Names and settings shared by every script. Values come from the environment, with the
demo defaults that compose.yaml and .env.example also use."""
import os

TENANT = "acme"
DATABASE = "gateway"
CATALOG = f"{TENANT}_{DATABASE}"  # QoD names a tenant database <tenant>_<name>
POOL = "bi"
RAW_SCHEMA = "telemetry"
MODEL_SCHEMA = "analytics"
BRANCH = "agent-attribution-fix"

PRINCIPALS = ("ops", "analyst", "support_lead", "agent", "svc_sink", "svc_starflow")


def env(name: str, default: str) -> str:
    value = os.environ.get(name)
    return value if value else default


def qod_host() -> str:
    return env("QOD_HOST", "localhost")


def flight_port() -> int:
    return int(env("QOD_FLIGHT_PORT", "31338"))


def manager_url() -> str:
    return env("QOD_MANAGER_URL", f"http://{qod_host()}:20900")


def credentials_path() -> str:
    return env("DEMO_CREDENTIALS", os.path.join(os.path.dirname(__file__), "..", ".demo", "credentials.json"))
