"""The tools image is tagged with the QoD client version it installs: a version change gives a new
tag, so a plain `docker compose up -d` builds the new image instead of reusing the old one."""
import os
import re

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
REPOSITORY = "llm-gateway-ducklake/tools"


def services() -> dict:
    with open(os.path.join(ROOT, "compose.yaml")) as f:
        return yaml.safe_load(f)["services"]


def pinned_qod_version() -> str:
    with open(os.path.join(ROOT, "images", "tools", "requirements.txt")) as f:
        versions = re.findall(r"^qod==([^\s;\\]+)", f.read(), re.MULTILINE)
    assert len(versions) == 1, f"expected one qod pin in the tools requirements, found {versions}"
    return versions[0]


def test_every_tools_service_is_tagged_with_the_pinned_qod_version():
    expected = f"{REPOSITORY}:qod-{pinned_qod_version()}"
    images = {
        name: service["image"]
        for name, service in services().items()
        if service.get("image", "").startswith(f"{REPOSITORY}:")
        or service.get("build", {}).get("dockerfile") == "images/tools/Dockerfile"
    }
    assert images, "no service uses the tools image"
    assert images == dict.fromkeys(images, expected)
