"""The optional browsers on the stack (SeaweedFS's file browser, Starflow's web UI) listen on this
machine only; SeaweedFS's filer refuses unsigned writes and cross-origin pages; Starflow's web UI
gets the project read-only and is not started by default."""
import os
import re
import tomllib

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def compose() -> dict:
    with open(os.path.join(ROOT, "compose.yaml")) as f:
        return yaml.safe_load(f)


def host_ips(service: str) -> list[str]:
    """The host address of every port the service publishes, short or long Compose syntax."""
    ips = []
    for port in compose()["services"][service].get("ports", []):
        if isinstance(port, dict):
            ips.append(port.get("host_ip", "0.0.0.0"))
        else:
            # "[host_ip:]host_port:container_port", where a port may be a ${VAR:-default} expression
            parts = re.sub(r"\$\{[^}]*\}", "PORT", str(port)).split(":")
            ips.append(parts[0] if len(parts) == 3 else "0.0.0.0")
    return ips


def test_seaweedfs_filer_on_loopback_only():
    assert host_ips("seaweedfs") == ["127.0.0.1"]


def test_seaweedfs_filer_is_read_only_for_unsigned_clients():
    service = compose()["services"]["seaweedfs"]
    assert "./config/seaweedfs/security.toml:/etc/seaweedfs/security.toml:ro" in service["volumes"]
    with open(os.path.join(ROOT, "config", "seaweedfs", "security.toml"), "rb") as f:
        security = tomllib.load(f)
    assert security["jwt"]["filer_signing"]["key"], "filer writes need a signed token"
    assert "*" not in security["cors"]["allowed_origins"]["values"]


def test_starflow_ui_is_optional_local_and_read_only():
    service = compose()["services"]["starflow-ui"]
    assert service["profiles"] == ["ui"]
    assert host_ips("starflow-ui") == ["127.0.0.1"]
    assert "./starflow:/project-src:ro" in service["volumes"]
