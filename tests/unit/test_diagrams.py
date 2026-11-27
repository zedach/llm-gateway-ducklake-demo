"""The docs embed diagrams as SVG rendered from `docs/diagrams/*.mmd`, never as Mermaid blocks: GitHub's mobile
app shows those as code. Each SVG must come from its current source, and read the same in any viewer."""
import glob
import importlib.util
import os
import re

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DIAGRAMS = os.path.join(ROOT, "docs", "diagrams")
DOCS = [os.path.join(ROOT, "README.md"), *sorted(glob.glob(os.path.join(ROOT, "docs", "guide", "*.md")))]
SOURCES = sorted(glob.glob(os.path.join(DIAGRAMS, "*.mmd")))

spec = importlib.util.spec_from_file_location("render", os.path.join(DIAGRAMS, "render.py"))
render = importlib.util.module_from_spec(spec)
spec.loader.exec_module(render)


def read(path):
    with open(path) as f:
        return f.read()


def svg_of(source):
    return os.path.splitext(source)[0] + ".svg"


def test_there_is_a_diagram():
    assert [os.path.basename(s) for s in SOURCES] == ["architecture.mmd"]


@pytest.mark.parametrize("source", SOURCES, ids=os.path.basename)
def test_svg_was_rendered_from_the_current_source(source):
    first_line = read(svg_of(source)).split("\n", 1)[0] + "\n"
    assert first_line == render.header(source), \
        f"{os.path.basename(source)} changed since its SVG was rendered: run python3 docs/diagrams/render.py"


@pytest.mark.parametrize("source", SOURCES, ids=os.path.basename)
def test_svg_reads_the_same_in_any_viewer(source):
    svg = read(svg_of(source))
    assert "<foreignObject" not in svg, "labels as HTML: some viewers drop them (set htmlLabels to false)"
    assert "@font-face" not in svg, "an embedded font: GitHub's image policy can block it"
    assert re.search(r'<svg [^>]*\bwidth="[\d.]+"', svg), "no fixed width: GitHub would stretch it to the page"


def test_fingerprint_follows_source_config_and_image(tmp_path, monkeypatch):
    source = tmp_path / "d.mmd"
    source.write_text("flowchart TB\n  a --> b\n")
    (tmp_path / render.CONFIG).write_text("{}")
    monkeypatch.setattr(render, "HERE", str(tmp_path))
    before = render.fingerprint(str(source))
    source.write_text("flowchart TB\n  a --> c\n")
    after_source = render.fingerprint(str(source))
    (tmp_path / render.CONFIG).write_text('{"look": "classic"}')
    after_config = render.fingerprint(str(source))
    monkeypatch.setattr(render, "IMAGE", "minlag/mermaid-cli:0.0.0")
    after_image = render.fingerprint(str(source))
    assert len({before, after_source, after_config, after_image}) == 4


@pytest.mark.parametrize("doc", DOCS, ids=lambda p: os.path.relpath(p, ROOT))
def test_no_mermaid_block_in_the_docs(doc):
    assert "```mermaid" not in read(doc), "embed the rendered SVG from docs/diagrams/ instead"
