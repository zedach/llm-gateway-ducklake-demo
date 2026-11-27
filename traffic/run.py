"""Live traffic through the gateway: a burst at startup, then one request every few seconds.

Every request goes LiteLLM -> litellm-ducklake-sink -> QoD -> DuckLake, and lands in
telemetry.llm_requests with client_source = this generator's User-Agent.
"""
import itertools
import random
import sys
import time

import httpx

from gateway_demo import config, gateway

USER_AGENT = "acme-traffic/1.0"
PROMPTS = (
    "Summarize this support ticket in two sentences.",
    "Write a SQL query that counts orders per day.",
    "Classify this message as billing, technical or other.",
    "Draft a short release note for the search feature.",
)


def send(client: httpx.Client, alias: str, model: str) -> int:
    r = client.post("/v1/chat/completions",
                    headers={"Authorization": f"Bearer {gateway.key_value(alias)}"},
                    json={"model": model, "messages": [{"role": "user", "content": random.choice(PROMPTS)}]})
    return r.status_code


def wait_for_gateway(client: httpx.Client) -> None:
    """After a restart the gateway may still be starting: wait instead of failing."""
    while True:
        try:
            if client.get("/health/liveliness").status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(2)


def main() -> int:
    interval = float(config.env("TRAFFIC_INTERVAL_SEC", "10"))
    burst = int(config.env("TRAFFIC_BURST", "36"))
    client = httpx.Client(base_url=gateway.litellm_url(), timeout=60, headers={"User-Agent": USER_AGENT})
    pairs = [(alias, model) for alias, (_, models) in gateway.KEYS.items() for model in models]
    wait_for_gateway(client)
    sent = 0
    for alias, model in itertools.islice(itertools.cycle(pairs), burst):
        try:
            status = send(client, alias, model)
        except httpx.HTTPError as e:
            status = e
        sent += 1
        if status != 200:
            print(f"[traffic] {alias} {model} -> {status}", flush=True)
    print(f"[traffic] startup burst sent: {sent} requests", flush=True)
    while True:
        time.sleep(interval)
        alias, model = random.choice(pairs)
        try:
            send(client, alias, model)
        except httpx.HTTPError as e:
            print(f"[traffic] {alias} {model} -> {e}", flush=True)


if __name__ == "__main__":
    sys.exit(main())
