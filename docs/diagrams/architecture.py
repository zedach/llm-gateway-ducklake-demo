"""Draw the demo's architecture diagram: `python3 docs/diagrams/architecture.py` writes `architecture.svg` next to it.

No dependency, no Docker: the SVG is built from the code below, so two runs give the same bytes. The docs embed the SVG
instead of a Mermaid block because GitHub's mobile app shows those as code. The SVG's first line carries the sha256 of
this file; `tests/unit/test_diagrams.py` fails when this file changed and the SVG was not drawn again.
"""
import hashlib
import os

HERE = os.path.dirname(os.path.abspath(__file__))
TARGET = os.path.join(HERE, "architecture.svg")

BG, GRID, TEXT, SUB, EDGE, ZONE = "#f8fafc", "#e2e8f0", "#0f172a", "#475569", "#94a3b8", "#94a3b8"
# category: (fill, stroke)
CAT = {
    "client": ("#ecfeff", "#06b6d4"),
    "service": ("#ecfdf5", "#10b981"),
    "gateway": ("#fffbeb", "#f59e0b"),
    "db": ("#f5f3ff", "#8b5cf6"),
    "sec": ("#fff1f2", "#f43f5e"),
    "store": ("#fffbeb", "#f59e0b"),
}
FONT = "ui-monospace,SFMono-Regular,Menlo,monospace"
WIDTH, HEIGHT = 1240, 700
TITLE = "LLM gateway analytics on DuckLake"
SUBTITLE = "Every client goes through Quack on Demand; DuckLake keeps the data"


def fingerprint() -> str:
    """sha256 of this file."""
    with open(os.path.abspath(__file__), "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def header() -> str:
    return f"<!-- rendered by architecture.py, fingerprint {fingerprint()} -->\n"


def node(x, y, w, h, title, sub, cat, size=15):
    fill, stroke = CAT[cat]
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="9" fill="{fill}" stroke="{stroke}" stroke-width="1.6"/>'
            f'<text x="{x + w / 2}" y="{y + h / 2 - 3}" text-anchor="middle" font-size="{size}" font-weight="700" '
            f'fill="{TEXT}">{title}</text>'
            f'<text x="{x + w / 2}" y="{y + h / 2 + 15}" text-anchor="middle" font-size="12" fill="{SUB}">{sub}</text>')


def zone(x, y, w, h, label, color=ZONE):
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" fill="none" stroke="{color}" stroke-width="1.4" '
            f'stroke-dasharray="6 5"/><text x="{x + 14}" y="{y + 20}" font-size="12" font-weight="700" '
            f'fill="{color}">{label}</text>')


def arrow(x1, y1, x2, y2, label=None, both=False, lx=None):
    out = (f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{EDGE}" stroke-width="1.6" marker-end="url(#ah)"'
           + (' marker-start="url(#ah)"' if both else '') + '/>')
    if label:
        out += (f'<text x="{lx if lx is not None else (x1 + x2) / 2}" y="{(y1 + y2) / 2 - 6}" '
                f'text-anchor="middle" font-size="11" fill="{SUB}">{label}</text>')
    return out


def section(x, y, label):
    return f'<text x="{x}" y="{y}" font-size="11" font-weight="700" fill="{SUB}">{label}</text>'


def legend(x, y):
    items = [("client", "Client"), ("service", "Gateway, transforms"), ("gateway", "QoD entry points"),
             ("sec", "Policy"), ("db", "Catalog"), ("store", "Object storage")]
    out = f'<text x="{x}" y="{y}" font-size="12" font-weight="700" fill="{TEXT}">Legend</text>'
    for i, (cat, label) in enumerate(items):
        fill, stroke = CAT[cat]
        yy = y + 14 + i * 18
        out += (f'<rect x="{x}" y="{yy}" width="18" height="11" rx="3" fill="{fill}" stroke="{stroke}"/>'
                f'<text x="{x + 26}" y="{yy + 10}" font-size="11" fill="{SUB}">{label}</text>')
    return out


def frame(body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" '
            f'viewBox="0 0 {WIDTH} {HEIGHT}" font-family="{FONT}">'
            f'<defs><pattern id="g" width="24" height="24" patternUnits="userSpaceOnUse">'
            f'<path d="M24 0H0V24" fill="none" stroke="{GRID}" stroke-width="0.8"/></pattern>'
            f'<marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
            f'orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="{EDGE}"/></marker></defs>'
            f'<rect width="{WIDTH}" height="{HEIGHT}" fill="{BG}"/><rect width="{WIDTH}" height="{HEIGHT}" fill="url(#g)"/>'
            f'<circle cx="34" cy="36" r="6" fill="#06b6d4"/>'
            f'<text x="50" y="42" font-size="22" font-weight="700" fill="{TEXT}">{TITLE}</text>'
            f'<text x="50" y="64" font-size="13" fill="{SUB}">{SUBTITLE}</text>{body}</svg>')


def body() -> str:
    b = zone(30, 95, 430, 575, "Clients of Quack on Demand")
    b += section(50, 140, "WRITE")
    b += node(50, 150, 170, 58, "Traffic", "generator", "client")
    b += node(270, 150, 170, 58, "LiteLLM", "+ ducklake sink", "service")
    b += arrow(220, 179, 268, 179)
    b += node(270, 226, 170, 58, "Seed", "30 days of history", "client")
    b += section(50, 320, "READ AND WRITE")
    b += node(270, 330, 170, 58, "Starflow", "transforms, 120 s", "service")
    b += node(270, 406, 170, 58, "Agent", "MCP, branch only", "client")
    b += section(50, 500, "READ")
    b += node(270, 510, 170, 58, "Superset", "dashboards", "client")
    b += node(270, 586, 170, 58, "marimo", "notebook, ADBC", "client")
    # The arrows follow the data: writers point at QoD, readers are pointed at, read-and-write goes both ways.
    for y, label, flow in [(179, "Flight SQL", "write"), (255, "Flight SQL", "write"), (359, "Flight SQL", "both"),
                           (435, "MCP", "both"), (539, "Flight SQL", "read"), (615, "Flight SQL · Quack", "read")]:
        if flow == "read":
            b += arrow(566, y, 442, y, label, lx=505)
        else:
            b += arrow(442, y, 566, y, label, both=flow == "both", lx=505)
    b += zone(570, 130, 300, 500, "Quack on Demand", CAT["gateway"][1])
    b += node(595, 175, 250, 62, "Flight SQL · Quack", ":31338 · :9494", "gateway")
    b += node(595, 255, 250, 62, "MCP · REST", ":20900 · branches, PATs", "gateway")
    b += node(595, 345, 250, 70, "Grants · row policies", "decided per statement", "sec", 14)
    b += node(595, 433, 250, 62, "Author stamping", "who wrote each commit", "sec", 14)
    b += node(595, 513, 250, 62, "DuckDB nodes", "pool bi, tenant acme", "service")
    b += arrow(872, 380, 968, 380, "read · write", both=True, lx=920)
    b += zone(970, 250, 240, 260, "DuckLake", CAT["db"][1])
    b += node(990, 290, 200, 66, "Postgres", "catalog, snapshots", "db")
    b += node(990, 400, 200, 66, "SeaweedFS S3", "Parquet files", "store")
    b += legend(990, 560)
    return b


def render() -> str:
    return header() + frame(body())


if __name__ == "__main__":
    with open(TARGET, "w") as f:
        f.write(render())
    print(os.path.relpath(TARGET))
