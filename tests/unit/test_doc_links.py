"""Every relative link and image in the README and the guide chapters points to an existing file, and every
`#anchor` to a heading of its target."""
import glob
import os
import re

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DOCS = [os.path.join(ROOT, "README.md"), *sorted(glob.glob(os.path.join(ROOT, "docs", "guide", "*.md")))]
MARKDOWN_LINK = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)\)")
HTML_LINK = re.compile(r"""(?:src|href)=["']([^"']+)["']""")


def read(path):
    with open(path) as f:
        return f.read()


def prose(text):
    """The text a reader sees as links: no fenced code, no inline code, no HTML comments."""
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    return re.sub(r"`[^`\n]*`", "", text)


def slug(heading):
    """GitHub's anchor for a heading: lower case, punctuation dropped, spaces to hyphens."""
    heading = re.sub(r"[`*]", "", heading.strip().lower())
    return re.sub(r"[^\w\- ]", "", heading).replace(" ", "-")


def anchors(path):
    text = re.sub(r"```.*?```", "", read(path), flags=re.S)
    return {slug(h) for h in re.findall(r"^#{1,6} (.+)$", text, re.M)}


def links():
    found = []
    for doc in DOCS:
        text = prose(read(doc))
        for target in MARKDOWN_LINK.findall(text) + HTML_LINK.findall(text):
            if not re.match(r"[a-z][a-z0-9+.-]*:", target):  # http:, https:, mailto: and the like
                found.append((os.path.relpath(doc, ROOT), target))
    return found


def test_the_docs_have_links():
    assert len(DOCS) == 9, [os.path.relpath(d, ROOT) for d in DOCS]
    assert len(links()) >= 30


@pytest.mark.parametrize("doc,target", links())
def test_link_target_exists(doc, target):
    path, _, anchor = target.partition("#")
    resolved = os.path.normpath(os.path.join(ROOT, os.path.dirname(doc), path)) if path else os.path.join(ROOT, doc)
    assert os.path.exists(resolved), f"{doc}: {target} points to a missing file"
    if anchor:
        assert resolved.endswith(".md"), f"{doc}: {target} has an anchor on a file that is not Markdown"
        assert anchor in anchors(resolved), f"{doc}: {target} names no heading of {os.path.relpath(resolved, ROOT)}"


def test_anchor_keeps_code_and_underscores(tmp_path):
    """GitHub keeps a heading's inline code and underscores in its anchor."""
    doc = tmp_path / "doc.md"
    doc.write_text("# The `key_team_map` table\n")
    assert anchors(str(doc)) == {"the-key_team_map-table"}
