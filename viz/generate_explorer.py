"""Run the competency queries and build the interactive knowledge-graph explorer.

Loads ontology/robotics_ontology.ttl and data/spike_prime_45678.ttl into one
graph, then:
  * runs every queries/*.rq, prints a table for each, and writes viz/query_results.json
  * writes viz/kg_explorer.html, a self-contained PyVis network of the class
    hierarchy, port types and kit parts

    uv run python viz/generate_explorer.py

With --kit it draws only the network, for any set that etl/build_kg.py has written to data/, and
names the page after the data file (31313-1 -> viz/kg_explorer_ev3_31313.html):

    uv run python viz/generate_explorer.py --kit 31313-1
"""

import argparse
import html
import json
from decimal import Decimal
from pathlib import Path

from pyvis.network import Network
from rdflib import BNode, Graph, Literal, Namespace, URIRef
from rdflib.namespace import RDF, RDFS

ROOT = Path(__file__).resolve().parents[1]
ONTOLOGY_PATH = ROOT / "ontology" / "robotics_ontology.ttl"
DATA_DIR = ROOT / "data"
DEFAULT_KIT = "45678-1"
QUERY_DIR = ROOT / "queries"
OUT_DIR = ROOT / "viz"

LR = Namespace("https://rupam-tinkers.github.io/lego-robotics-kg/ontology#")
KIT_BASE = "https://rupam-tinkers.github.io/lego-robotics-kg/data/"

MAX_CELL_WIDTH = 34

# (root class, functional group); the first root found among a class's ancestors wins.
GROUP_ROOTS = (
    (LR.ControllerHub, "Controller Hub"),
    (LR.Actuator, "Actuators"),
    (LR.Sensor, "Sensors"),
    (LR.Transmission, "Transmission"),
    (LR.KinematicLink, "Kinematic Links"),
    (LR.JointConnector, "Joint Connectors"),
)
GROUP_COLORS = {
    "Controller Hub": "#d95f02",
    "Actuators": "#e7298a",
    "Sensors": "#1b9e77",
    "Transmission": "#e6ab02",
    "Kinematic Links": "#3b6fb6",
    "Joint Connectors": "#8e5fb5",
    "Other": "#8c8c8c",
}
PORT_COLOR = "#2b2b2b"
EDGE_COLORS = {"subclass": "#555555", "type": "#b8b8b8", "port": "#9fc3e8"}

# vis-network renders a string `title` as plain text; swap in DOM elements so the
# HTML in our tooltips displays as formatted markup.
TOOLTIP_FIX = """
                  nodes.update(nodes.get()
                      .filter(function (n) { return typeof n.title === "string"; })
                      .map(function (n) {
                          var el = document.createElement("div");
                          el.innerHTML = n.title;
                          return {id: n.id, title: el};
                      }));
"""
NETWORK_INIT = "network = new vis.Network(container, data, options);"


# --- loading and querying -------------------------------------------------------

def kit_path(set_num: str) -> Path:
    """The data file of a set, found by the set number inside it."""
    for path in sorted(DATA_DIR.glob("*.ttl")):
        if f'lr:setNumber "{set_num}"' in path.read_text(encoding="utf-8"):
            return path
    raise SystemExit(f"No data for set {set_num}. Build it first: "
                     f"uv run python etl/build_kg.py --kit {set_num}")


def load_graph(path: Path) -> Graph:
    g = Graph()
    g.bind("lr", LR)
    g.parse(ONTOLOGY_PATH, format="turtle")
    g.parse(path, format="turtle")
    return g


def curie(term) -> str:
    text = str(term)
    if text.startswith(str(LR)):
        return f"lr:{text[len(str(LR)):]}"
    if text.startswith(KIT_BASE):  # A graph holds one kit, so lrdata: is that kit.
        return f"lrdata:{text.partition('#')[2]}"
    return text


def to_json_value(term):
    if term is None:
        return None
    if isinstance(term, Literal):
        value = term.toPython()
        return float(round(value, 4)) if isinstance(value, Decimal) else value
    return str(term)


def run_query(g: Graph, path: Path) -> dict:
    result = g.query(path.read_text(encoding="utf-8"))
    variables = [str(v) for v in result.vars]
    rows = [{v: to_json_value(row[v]) for v in variables} for row in result]
    return {
        "file": f"queries/{path.name}",
        "description": path.read_text(encoding="utf-8").splitlines()[0].lstrip("# ").strip(),
        "variables": variables,
        "row_count": len(rows),
        "rows": rows,
    }


def format_cell(value) -> str:
    if value is None:
        return ""
    text = curie(value) if isinstance(value, str) else str(value)
    return text if len(text) <= MAX_CELL_WIDTH else text[: MAX_CELL_WIDTH - 1] + "…"


def render_table(variables: list[str], rows: list[dict]) -> str:
    cells = [[format_cell(r[v]) for v in variables] for r in rows]
    widths = [max(len(v), *(len(c[i]) for c in cells), 1) for i, v in enumerate(variables)]
    line = "  ".join("-" * w for w in widths)
    out = ["  ".join(v.ljust(w) for v, w in zip(variables, widths)), line]
    out += ["  ".join(c.ljust(w) for c, w in zip(row, widths)) for row in cells]
    return "\n".join(x.rstrip() for x in out)


# --- network graph --------------------------------------------------------------

def group_of(g: Graph, cls) -> str:
    ancestors = set(g.transitive_objects(cls, RDFS.subClassOf))
    return next((name for root, name in GROUP_ROOTS if root in ancestors), "Other")


def label_of(g: Graph, term) -> str:
    label = g.value(term, RDFS.label)
    return str(label) if label is not None else curie(term)


def fmt_number(value: Literal) -> str:
    python = value.toPython()
    return format(python.normalize(), "f") if isinstance(python, Decimal) else str(python)


def tooltip(rows: list[tuple[str, str]], title: str, subtitle: str) -> str:
    body = "".join(
        f"<tr><td style='padding-right:10px;color:#666'>{html.escape(k)}</td>"
        f"<td>{html.escape(v)}</td></tr>"
        for k, v in rows
    )
    return (
        "<div style='font:12px sans-serif;max-width:340px;white-space:normal'>"
        f"<b>{html.escape(title)}</b><br><i>{html.escape(subtitle)}</i>"
        f"<table style='margin-top:4px'>{body}</table></div>"
    )


def instance_tooltip(g: Graph, part, cls_label: str) -> str:
    def value(prop):
        return g.value(part, prop)

    rows = [
        ("LDraw ID", str(value(LR.ldrawId))),
        ("Rebrickable #", str(value(LR.rebrickablePartNum))),
        ("In kit", f"{fmt_number(value(LR.inKitQuantity))} pcs"),
    ]
    if value(LR.hasToothCount) is not None:
        rows.append(("Teeth", fmt_number(value(LR.hasToothCount))))
    if value(LR.hasLengthStuds) is not None:
        rows.append(("Length", f"{fmt_number(value(LR.hasLengthStuds))} studs"))
    if value(LR.portCount) is not None:
        rows.append(("Ports", fmt_number(value(LR.portCount))))
    color = value(LR.colorName)
    if color is not None:
        code = value(LR.ldrawColorCode)
        rows.append(("Colour", f"{color} (LDraw {code})" if code is not None else str(color)))
    return tooltip(rows, str(value(LR.partName)), cls_label)


def class_tooltip(g: Graph, cls) -> str:
    comment = g.value(cls, RDFS.comment)
    n = sum(1 for _ in g.subjects(RDF.type, cls))
    rows = [("Kit parts (direct)", str(n))] if n else []
    if comment is not None:
        rows.append(("About", str(comment)))
    return tooltip(rows, label_of(g, cls), f"class {curie(cls)}")


def direct_parents(g: Graph, cls) -> list:
    """Direct superclasses, dropping any that are implied by a more specific one."""
    parents = [p for p in g.objects(cls, RDFS.subClassOf) if isinstance(p, URIRef)]
    return sorted(
        (p for p in parents if not any(q != p and p in g.transitive_objects(q, RDFS.subClassOf)
                                       for q in parents)),
        key=str,
    )


def build_network(g: Graph) -> Network:
    net = Network(
        height="750px", width="100%", directed=True, cdn_resources="in_line",
        bgcolor="#ffffff", font_color="#222222",
    )
    # pyvis strips whitespace from this string, so it must not contain spaced values.
    net.set_options(json.dumps({
        "layout": {"randomSeed": 7},
        "interaction": {"hover": True, "tooltipDelay": 80},
        "edges": {"smooth": False, "arrows": {"to": {"scaleFactor": 0.5}}},
        "nodes": {"font": {"size": 12}},
        "physics": {
            "solver": "barnesHut",
            "barnesHut": {"gravitationalConstant": -9000, "springLength": 130,
                          "springConstant": 0.03, "avoidOverlap": 0.4},
            "stabilization": {"iterations": 400},
        },
    }, separators=(",", ":")))

    classes = sorted(g.transitive_subjects(RDFS.subClassOf, LR.Part), key=str)
    for cls in classes:
        group = group_of(g, cls)
        net.add_node(
            curie(cls), label=label_of(g, cls), shape="box", title=class_tooltip(g, cls),
            color={"background": "#ffffff", "border": GROUP_COLORS[group]},
            borderWidth=3, font={"size": 14, "color": "#222222"},
        )
    for cls in classes:
        for parent in direct_parents(g, cls):
            net.add_edge(curie(cls), curie(parent), color=EDGE_COLORS["subclass"],
                         width=2, title="rdfs:subClassOf")

    net.add_node(curie(LR.PortType), label="Port Type", shape="box", title=class_tooltip(g, LR.PortType),
                 color={"background": "#ffffff", "border": PORT_COLOR}, borderWidth=3,
                 font={"size": 14, "color": "#222222"})
    for port in sorted(set(g.objects(None, LR.hasPortType)), key=str):  # Only those this kit uses.
        net.add_node(curie(port), label=label_of(g, port), shape="diamond", size=18,
                     color=PORT_COLOR, title=tooltip([("About", str(g.value(port, RDFS.comment)))],
                                                     label_of(g, port), "port type"))
        net.add_edge(curie(port), curie(LR.PortType), color=EDGE_COLORS["type"], dashes=True,
                     title="rdf:type")

    parts = sorted(g.subjects(LR.rebrickablePartNum, None), key=str)
    for part in parts:
        cls = next(c for c in g.objects(part, RDF.type) if c in classes)
        qty = g.value(part, LR.inKitQuantity).toPython()
        net.add_node(
            curie(part), label=str(g.value(part, LR.ldrawId)), shape="dot",
            size=7 + 2.5 * qty ** 0.5, color=GROUP_COLORS[group_of(g, cls)],
            title=instance_tooltip(g, part, label_of(g, cls)), font={"size": 10},
        )
        net.add_edge(curie(part), curie(cls), color=EDGE_COLORS["type"], dashes=True, title="rdf:type")
        for port in sorted(g.objects(part, LR.hasPortType), key=str):
            net.add_edge(curie(part), curie(port), color=EDGE_COLORS["port"], width=1,
                         title="lr:hasPortType")
    return net


def header_html(kit_name: str) -> str:
    swatches = "".join(
        f"<span style='display:inline-block;margin-right:16px'>"
        f"<span style='display:inline-block;width:12px;height:12px;border-radius:50%;"
        f"background:{color};margin-right:5px;vertical-align:middle'></span>{html.escape(name)}</span>"
        for name, color in GROUP_COLORS.items()
    )
    return (
        "<div style='font:13px sans-serif;margin:8px 12px;color:#222'>"
        f"<h1 style='font-size:20px;margin:4px 0 10px'>{html.escape(kit_name)} Knowledge Graph</h1>"
        f"{swatches}"
        "<br><span style='color:#666'>Boxes are classes (outline = group), dots are kit parts "
        "(sized by quantity), diamonds are port types. Hover for details.</span></div>"
    )


def class_counts(g: Graph) -> list[dict]:
    """Depth-first walk of the lr:Part hierarchy with kit instance and piece counts."""
    def subtree(cls) -> set:
        return set(g.transitive_subjects(RDFS.subClassOf, cls))

    def pieces(classes: set) -> int:
        return sum(g.value(p, LR.inKitQuantity).toPython()
                   for c in classes for p in g.subjects(RDF.type, c))

    rows = []

    def visit(cls, depth: int) -> None:
        classes = subtree(cls)
        rows.append({
            "class": curie(cls),
            "label": label_of(g, cls),
            "depth": depth,
            "direct": sum(1 for _ in g.subjects(RDF.type, cls)),
            "total": sum(1 for c in classes for _ in g.subjects(RDF.type, c)),
            "pieces": pieces(classes),
        })
        children = [c for c in g.subjects(RDFS.subClassOf, cls)
                    if isinstance(c, URIRef) and cls in direct_parents(g, c)]
        for child in sorted(children, key=lambda c: label_of(g, c)):
            visit(child, depth + 1)

    visit(LR.Part, 0)
    return rows


def render_explorer(g: Graph) -> str:
    page = build_network(g).generate_html(notebook=False)
    assert NETWORK_INIT in page, "pyvis template changed; tooltip fix cannot be injected"
    page = page.replace(NETWORK_INIT, TOOLTIP_FIX + "                  " + NETWORK_INIT, 1)
    assert "<body>" in page, "pyvis template changed; header cannot be injected"
    return page.replace("<body>", "<body>" + header_html(label_of(g, g.value(None, RDF.type, LR.Kit))), 1)


# --- entry point ----------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--kit", default=DEFAULT_KIT, metavar="SET", help="set number, such as 31313-1")
    parser.add_argument("--out-dir", type=Path, default=OUT_DIR)
    args = parser.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)

    set_num = args.kit if "-" in args.kit else f"{args.kit}-1"
    data_path = kit_path(set_num)
    g = load_graph(data_path)
    if set_num != DEFAULT_KIT:
        page_path = args.out_dir / f"kg_explorer_{data_path.stem}.html"
        page_path.write_text(render_explorer(g), encoding="utf-8")
        print(f"Wrote {page_path} ({page_path.stat().st_size // 1024} KB)")
        return

    results, failures = {}, {}
    for path in sorted(QUERY_DIR.glob("*.rq")):
        try:
            result = run_query(g, path)
        except Exception as exc:  # report every broken query, not just the first
            failures[path.name] = f"{type(exc).__name__}: {exc}"
            print(f"\n== {path.name} FAILED\n   {failures[path.name]}")
            continue
        results[path.stem] = result
        print(f"\n== {path.name} ({result['row_count']} rows)\n   {result['description']}\n")
        print(render_table(result["variables"], result["rows"]))

    counts = class_counts(g)
    print("\n== Instance counts per robotics class (direct = typed exactly; total includes subclasses)\n")
    print(render_table(
        ["class", "direct", "total", "pieces"],
        [{"class": "  " * c["depth"] + c["label"], "direct": c["direct"],
          "total": c["total"], "pieces": c["pieces"]} for c in counts],
    ))

    payload = {
        "meta": {"set_num": DEFAULT_KIT, "triples": len(g), "class_counts": counts},
        "queries": results,
    }
    json_path = args.out_dir / "query_results.json"
    json_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    html_path = args.out_dir / "kg_explorer.html"
    html_path.write_text(render_explorer(g), encoding="utf-8")

    print(f"\nWrote {json_path}\nWrote {html_path} ({html_path.stat().st_size // 1024} KB)")
    print(f"Queries: {len(results) + len(failures)} run, {len(failures)} failed")
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
