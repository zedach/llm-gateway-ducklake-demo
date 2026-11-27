"""Create the demo's LiteLLM teams and virtual keys (idempotent).

Keys belong to teams, so every request LiteLLM logs carries `team_id` and `api_key_alias`
from the gateway itself.
"""
import sys
import time

import httpx

from gateway_demo import gateway


def log(msg: str) -> None:
    print(f"[litellm-bootstrap] {msg}", flush=True)


def wait_ready(client: httpx.Client, timeout: float = 300) -> None:
    deadline = time.time() + timeout
    while True:
        try:
            if client.get("/health/liveliness").status_code == 200:
                return
        except httpx.HTTPError:
            pass
        if time.time() > deadline:
            raise TimeoutError("LiteLLM did not become ready")
        time.sleep(2)


def main() -> int:
    client = httpx.Client(base_url=gateway.litellm_url(), timeout=60,
                          headers={"Authorization": f"Bearer {gateway.master_key()}"})
    wait_ready(client)
    for team in gateway.TEAMS:
        if client.get("/team/info", params={"team_id": team}).status_code == 200:
            continue
        r = client.post("/team/new", json={"team_id": team, "team_alias": team})
        r.raise_for_status()
        log(f"team {team} created")
    for alias, (team, models) in gateway.KEYS.items():
        key = gateway.key_value(alias)
        if client.get("/key/info", params={"key": key}).status_code == 200:
            continue
        r = client.post("/key/generate", json={"key": key, "key_alias": alias, "team_id": team, "models": list(models)})
        r.raise_for_status()
        log(f"key {alias} created for team {team}")
    log("done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
