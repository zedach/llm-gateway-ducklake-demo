"""The docs embed the architecture diagram as a versioned SVG drawn by `docs/diagrams/architecture.py`, never as a
Mermaid block: GitHub's mobile app shows those as code. The SVG must come from the current generator, and read the
same in any viewer."""
import glob
import importlib.util
import os
import re
import shutil

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DIAGRAMS = os.path.join(ROOT, "docs", "diagrams")
GENERATOR = os.path.join(DIAGRAMS, "architecture.py")
SVG = os.path.join(DIAGRAMS, "architecture.svg")
DOCS = [os.path.join(ROOT, "README.md"), *sorted(glob.glob(os.path.join(ROOT, "docs", "guide", "*.md")))]
RERUN = "run python3 docs/diagrams/architecture.py"


def load(path):
    spec = importlib.util.spec_from_file_location("architecture", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read(path):
    with open(path) as f:
        return f.read()


architecture = load(GENERATOR)


def test_one_generator_and_its_svg_and_nothing_from_mermaid():
    names = sorted(os.path.basename(p) for p in glob.glob(os.path.join(DIAGRAMS, "*")) if os.path.isfile(p))
    assert names == ["architecture.py", "architecture.svg"]


def test_svg_was_drawn_by_the_current_generator():
    first_line = read(SVG).split("\n", 1)[0] + "\n"
    assert first_line == architecture.header(), f"architecture.py changed since its SVG was drawn: {RERUN}"


def test_fingerprint_follows_the_generator(tmp_path):
    copy = tmp_path / "architecture.py"
    shutil.copy(GENERATOR, copy)
    with open(copy, "a") as f:
        f.write("# one more line\n")
    assert load(str(copy)).header() != architecture.header()


def test_generator_draws_exactly_the_committed_svg():
    assert architecture.render() == read(SVG), f"architecture.svg is not what the generator draws: {RERUN}"


def test_svg_reads_the_same_in_any_viewer():
    svg = read(SVG)
    assert "<foreignObject" not in svg, "labels as HTML: some viewers drop them"
    assert "@font-face" not in svg, "an embedded font: GitHub's image policy can block it"
    tag = re.search(r"<svg\b[^>]*>", svg)
    assert tag, "no <svg> tag"
    assert re.search(r'\bwidth="[\d.]+"', tag.group(0)), "no fixed width: GitHub would stretch it to the page"
    assert re.search(r'\bheight="[\d.]+"', tag.group(0)), "no fixed height"
    assert re.search(r'\bviewBox="[^"]+"', tag.group(0)), "no viewBox: the drawing would not scale"


@pytest.mark.parametrize("doc", DOCS, ids=lambda p: os.path.relpath(p, ROOT))
def test_no_mermaid_block_in_the_docs(doc):
    assert "```mermaid" not in read(doc), "embed docs/diagrams/architecture.svg instead"


@pytest.mark.parametrize("doc, path", [
    ("README.md", "docs/diagrams/architecture.svg"),
    ("docs/guide/architecture.md", "../diagrams/architecture.svg"),
])
def test_doc_embeds_the_svg_with_alt_text(doc, path):
    images = re.findall(r"!\[([^\]]*)\]\(" + re.escape(path) + r"\)", read(os.path.join(ROOT, doc)))
    assert images, f"{doc} does not embed {path}"
    assert all(alt.strip() for alt in images), f"{doc} embeds {path} without alt text"
