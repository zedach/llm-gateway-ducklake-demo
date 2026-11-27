"""Render every `.mmd` diagram of this folder to an SVG next to it: `python3 docs/diagrams/render.py`.

Needs Docker. GitHub's mobile app shows a Mermaid block as code, so the docs embed these SVGs instead.
Each SVG starts with a fingerprint of its source, the Mermaid config and the image;
`tests/unit/test_diagrams.py` fails when a source changed and its SVG was not rendered again.
"""
import glob
import hashlib
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
IMAGE = "minlag/mermaid-cli:12.0.1"
CONFIG = "mermaid.json"


def fingerprint(source: str) -> str:
    """sha256 of the diagram source, the Mermaid config and the image tag."""
    digest = hashlib.sha256()
    for path in (source, os.path.join(HERE, CONFIG)):
        with open(path, "rb") as f:
            digest.update(f.read())
    digest.update(IMAGE.encode())
    return digest.hexdigest()


def header(source: str) -> str:
    return f"<!-- rendered by render.py from {os.path.basename(source)}, fingerprint {fingerprint(source)} -->\n"


def render(source: str) -> str:
    name = os.path.splitext(os.path.basename(source))[0]
    target = os.path.join(HERE, f"{name}.svg")
    user = ["-u", f"{os.getuid()}:{os.getgid()}"] if hasattr(os, "getuid") else []
    subprocess.run(["docker", "run", "--rm", *user, "-v", f"{HERE}:/data", IMAGE,
                    "-i", f"/data/{name}.mmd", "-o", f"/data/{name}.svg", "-c", f"/data/{CONFIG}", "-b", "white"],
                   check=True)
    with open(target) as f:
        svg = f.read()
    with open(target, "w") as f:
        f.write(header(source) + svg + ("" if svg.endswith("\n") else "\n"))
    return target


def main() -> int:
    sources = sorted(glob.glob(os.path.join(HERE, "*.mmd")))
    if not sources:
        print(f"no .mmd file in {HERE}", file=sys.stderr)
        return 1
    for source in sources:
        print(os.path.relpath(render(source)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
