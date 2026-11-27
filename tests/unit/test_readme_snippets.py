"""Every block marked `<!-- excerpt: <path> -->` in the README or a guide chapter must still appear in that file."""
import glob
import os
import re

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DOCS = [os.path.join(ROOT, "README.md"), *sorted(glob.glob(os.path.join(ROOT, "docs", "guide", "*.md")))]
EXCERPT = re.compile(r"<!-- excerpt: (\S+) -->\n```[a-z]*\n(.*?)\n```", re.S)
MARKER = re.compile(r"<!-- excerpt: ")


def read(path):
    with open(path) as f:
        return f.read()


def excerpts():
    return [found for doc in DOCS for found in EXCERPT.findall(read(doc))]


def lines(text):
    return [line.strip() for line in text.splitlines() if line.strip()]


def test_readme_has_the_five_snippets():
    paths = {p for p, _ in excerpts()}
    assert {"compose.yaml", "bootstrap/qod.py", "starflow/metadata/transform/analytics/budget_burn.sl.yml",
            "starflow/metadata/transform/analytics/budget_burn.sql"} <= paths
    assert len(excerpts()) >= 6


@pytest.mark.parametrize("doc", DOCS, ids=lambda p: os.path.relpath(p, ROOT))
def test_every_marker_is_followed_by_its_block(doc):
    """A marker separated from its code block would drop out of the check silently."""
    text = read(doc)
    assert len(MARKER.findall(text)) == len(EXCERPT.findall(text))


@pytest.mark.parametrize("path,snippet", excerpts())
def test_snippets_match_files(path, snippet):
    source = lines(read(os.path.join(ROOT, path)))
    wanted = lines(snippet)
    found = any(source[i:i + len(wanted)] == wanted for i in range(len(source) - len(wanted) + 1))
    assert found, f"excerpt of {path} no longer matches the file:\n{snippet}"
