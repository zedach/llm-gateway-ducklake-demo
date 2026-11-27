"""Take the README screenshots against the running stack: `uv run python docs/screenshots/take_all.py`.

The chat screenshots (agent-chat-*.png) and qod-merged.png come from a manual Claude Code session,
and qod-maintenance.png from `node docs/screenshots/capture.js --qod-maintenance`; this script does not take them.

Needs Node and Playwright for capture.js. Runs the agent scenario (it resets it first and last).
"""
import json
import os
import subprocess
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

from agent.replay import Scenario  # noqa: E402
from agent.reset import reset  # noqa: E402


FILER = os.environ.get("SEAWEEDFS_FILER_URL", "http://localhost:8888")


def newest_partition(folder: str) -> str:
    """The newest `request_day=` subfolder of `folder` in the SeaweedFS file browser."""
    request = urllib.request.Request(f"{FILER}{folder}?limit=1000", headers={"Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=10) as response:
        entries = json.load(response).get("Entries") or []
    days = sorted(e["FullPath"].rsplit("/", 1)[-1] for e in entries if "/request_day=" in e["FullPath"])
    if not days:
        raise RuntimeError(f"no request_day= folder under {FILER}{folder}")
    return f"{folder}{days[-1]}/"


def capture(*args: str) -> None:
    subprocess.run(["node", os.path.join(HERE, "capture.js"), *args], check=True, timeout=300)


def out(name: str) -> str:
    return os.path.join(HERE, name)


def reachable(url: str) -> bool:
    try:
        urllib.request.urlopen(url, timeout=2)
        return True
    except OSError:
        return False


def wait_for(url: str, seconds: int) -> None:
    for _ in range(seconds):
        if reachable(url):
            return
        time.sleep(1)
    raise TimeoutError(url)


def notebook(name: str) -> None:
    """Serve the every-door notebook in app mode, capture it once its charts render, stop it."""
    port = "2718"
    root = os.path.dirname(os.path.dirname(HERE))
    server = subprocess.Popen(["marimo", "run", os.path.join(root, "notebooks", "same_policy_every_door.py"),
                               "--headless", "--no-token", "--port", port],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        wait_for(f"http://127.0.0.1:{port}/", 60)
        capture("--marimo", out(name), f"http://127.0.0.1:{port}/")
    finally:
        server.terminate()
        server.wait(timeout=30)


def starflow(name: str) -> None:
    """Starflow's web UI (Compose profile ui): started for the capture if it is not up, then stopped."""
    health = f"http://127.0.0.1:{os.environ.get('STARFLOW_UI_PORT', '9900')}/api/v1/health"
    started = not reachable(health)
    if started:
        subprocess.run(["docker", "compose", "--profile", "ui", "up", "-d", "starflow-ui"], check=True, timeout=900)
    try:
        wait_for(health, 300)
        capture("--starflow", out(name))
    finally:
        if started:
            subprocess.run(["docker", "compose", "--profile", "ui", "stop", "starflow-ui"], timeout=120)


def main() -> int:
    # one partition of telemetry.llm_requests in the SeaweedFS file browser: the newest folder
    # (the generator's live rows are inlined in the catalog, so recent days can have none)
    capture("--seaweedfs", out("seaweedfs-parquet.png"),
            newest_partition("/buckets/ducklake/acme_gateway/telemetry/llm_requests/"))
    notebook("notebook-every-door.png")
    starflow("starflow.png")
    reset()
    capture("LLM gateway", out("dashboard-admin.png"))
    capture("LLM gateway", out("dashboard-support-lead.png"), "support_lead",
            os.environ.get("SUPERSET_SUPPORT_LEAD_PASSWORD", "support-lead"))
    scenario = Scenario()
    try:
        scenario.run(1, 3)
        capture("LLM gateway (branch preview)", out("dashboard-branch-preview.png"), "ops",
                os.environ.get("SUPERSET_OPS_PASSWORD", "ops"))
        scenario.run(4, 6)
        capture("--qod-branches", out("qod-branches.png"), out("qod-branch-diff.png"))
        scenario.run(7, 9)
    finally:
        reset()
    return 0


if __name__ == "__main__":
    sys.exit(main())
