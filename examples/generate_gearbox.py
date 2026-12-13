"""Generate a KG-grounded 3:1 gear-reduction sub-assembly as LDraw.

Every part is selected by SPARQL from data/spike_prime_45678.ttl (merged with
the ontology), so only parts present in SPIKE Prime 45678-1 are used, in kit
colours, and never more copies than the kit contains.

    uv run python examples/generate_gearbox.py

Layout (LDraw: 20 LDU = 1 stud, -Y is up): a straight beam lies flat with its
holes vertical; the input and output axles stand in two of its pin holes, one
gear-centre-distance apart. Each shaft stacks, bottom to top:
bush | beam | gear | bush, so both gears share one horizontal plane and mesh.
"""

import argparse
import math
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from rdflib import Graph, Literal, Namespace, URIRef
from rdflib.namespace import XSD

ROOT = Path(__file__).resolve().parents[1]
ONTOLOGY_PATH = ROOT / "ontology" / "robotics_ontology.ttl"
KIT_PATH = ROOT / "data" / "spike_prime_45678.ttl"
OUT_PATH = ROOT / "examples" / "3to1_gearbox.ldr"

LR = Namespace("https://rupam-tinkers.github.io/lego-robotics-kg/ontology#")
LRDATA = Namespace("https://rupam-tinkers.github.io/lego-robotics-kg/data/45678-1#")

TARGET_RATIO = 3
LDU_PER_STUD = 20
TEETH_PER_STUD_OF_CENTRE_DISTANCE = 16  # Technic gears: centre distance = (Ta + Tb) / 16 studs
MARGIN_HOLES = 1  # free beam holes beyond each shaft

# LDraw part geometry the KG does not record. Verified against the official
# library files (32524/32316 beams, 32270/32498 gears, 3705 axle, 3713 bush):
#   thick beams: length along Z, holes along Y, hole centres every 20 LDU, centred
#   gears and bushes: axis along Z, 20 LDU thick, centred
#   axles: axis along X, centred
MODULE_THICKNESS_LDU = 20
STACK_MODULES = 4  # bush + beam + gear + bush along each shaft
# Gear tooth phase: both 12T and 36T have a tooth on their native +Y axis, which
# faces the mating gear after rotation; turn the driven gear half a tooth.
HALF_TOOTH_DEG = 180 / 36

IDENTITY = ((1, 0, 0), (0, 1, 0), (0, 0, 1))
Z_TO_Y = ((1, 0, 0), (0, 0, 1), (0, -1, 0))   # native Z axis -> model Y (vertical)
X_TO_Y = ((0, -1, 0), (1, 0, 0), (0, 0, 1))   # native X axis -> model Y (vertical)

PREFIXES = f"""
PREFIX lr:   <{LR}>
PREFIX rdf:  <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX xsd:  <http://www.w3.org/2001/XMLSchema#>
"""

# Gear pairs in the kit giving exactly the target reduction with an integer
# stud centre distance, most compact first.
GEAR_PAIR_QUERY = PREFIXES + """
SELECT ?driver ?driven ?driverTeeth ?drivenTeeth ?centreStuds WHERE {
  VALUES ?driverClass { lr:SpurGear lr:BevelGear }
  VALUES ?drivenClass { lr:SpurGear lr:BevelGear }
  ?driverClass rdfs:subClassOf* lr:Transmission .
  ?drivenClass rdfs:subClassOf* lr:Transmission .
  ?driver a ?driverClass ; lr:hasToothCount ?driverTeeth ; lr:hasPortType lr:AxleHole .
  ?driven a ?drivenClass ; lr:hasToothCount ?drivenTeeth ; lr:hasPortType lr:AxleHole .
  FILTER (?drivenTeeth = ?ratio * ?driverTeeth)
  BIND ((?driverTeeth + ?drivenTeeth) / ?teethPerStud AS ?centreStuds)
  FILTER (?centreStuds = FLOOR(?centreStuds))
}
ORDER BY ?centreStuds ?driverTeeth
"""

# Shortest kinematic link with a known row of pin holes long enough for both
# shafts plus margin (only straight beams carry lr:portCount).
BEAM_QUERY = PREFIXES + """
SELECT ?beam ?holes WHERE {
  ?beam a ?cls ; lr:portCount ?holes ; lr:hasPortType lr:PinHole ; lr:hasLengthStuds ?length .
  ?cls rdfs:subClassOf* lr:KinematicLink .
  FILTER (?holes >= ?minHoles)
}
ORDER BY ?holes ?beam
LIMIT 1
"""

# Shortest axle at least as long as the shaft stack.
AXLE_QUERY = PREFIXES + """
SELECT ?axle ?length WHERE {
  ?axle a ?cls ; lr:connectorFamily "Axle"^^xsd:string ; lr:hasLengthStuds ?length .
  ?cls rdfs:subClassOf* lr:Axle .
  FILTER (?length >= ?minLength)
}
ORDER BY ?length ?axle
LIMIT 1
"""

# A pure axle-family retainer: a joint connector named as a bush, gripping the axle.
BUSH_QUERY = PREFIXES + """
SELECT ?bush WHERE {
  ?bush a ?cls ; lr:connectorFamily "Axle"^^xsd:string ; lr:hasPortType lr:AxleHole ;
        lr:partName ?name .
  ?cls rdfs:subClassOf* lr:JointConnector .
  FILTER NOT EXISTS { ?bush lr:connectorFamily ?other . FILTER (str(?other) != "Axle") }
  FILTER (CONTAINS(LCASE(?name), "bush"))
}
ORDER BY ?bush
LIMIT 1
"""


@dataclass
class Selected:
    role: str
    uri: URIRef
    label: str
    ldraw_id: str
    color: int
    kit_qty: int
    used: int = 0

    @property
    def dat(self) -> str:
        return self.ldraw_id if self.ldraw_id.endswith(".dat") else f"{self.ldraw_id}.dat"


def load_graph() -> Graph:
    g = Graph()
    g.parse(ONTOLOGY_PATH, format="turtle")
    g.parse(KIT_PATH, format="turtle")
    return g


def first_row(g: Graph, query: str, what: str, **bindings):
    rows = list(g.query(query, initBindings={k: Literal(v) for k, v in bindings.items()}))
    if not rows:
        raise SystemExit(f"No {what} in the kit graph satisfies the constraints")
    return rows[0]


def describe(g: Graph, uri: URIRef, role: str) -> Selected:
    def value(prop):
        v = g.value(uri, prop)
        if v is None:
            raise SystemExit(f"{uri} lacks {prop}")
        return v.toPython()

    return Selected(role, uri, value(LR.partName), value(LR.ldrawId),
                    value(LR.ldrawColorCode), value(LR.inKitQuantity))


def select_parts(g: Graph) -> dict:
    pair = first_row(g, GEAR_PAIR_QUERY, f"{TARGET_RATIO}:1 gear pair",
                     ratio=TARGET_RATIO, teethPerStud=TEETH_PER_STUD_OF_CENTRE_DISTANCE)
    centre_studs = int(pair.centreStuds.toPython())
    beam = first_row(g, BEAM_QUERY, "beam", minHoles=centre_studs + 1 + 2 * MARGIN_HOLES)
    stack_studs = STACK_MODULES * MODULE_THICKNESS_LDU // LDU_PER_STUD
    axle = first_row(g, AXLE_QUERY, "axle", minLength=Decimal(stack_studs))
    bush = first_row(g, BUSH_QUERY, "bush")

    parts = {
        "driver": describe(g, pair.driver, "driver gear (input)"),
        "driven": describe(g, pair.driven, "driven gear (output)"),
        "beam": describe(g, beam.beam, "frame beam"),
        "axle": describe(g, axle.axle, "input + output shafts"),
        "bush": describe(g, bush.bush, "shaft retainers"),
    }
    return {
        "parts": parts,
        "driver_teeth": int(pair.driverTeeth),
        "driven_teeth": int(pair.drivenTeeth),
        "centre_studs": centre_studs,
        "beam_holes": int(beam.holes),
        "axle_studs": Decimal(axle.length.toPython()),
    }


def rot_z(deg: float) -> tuple:
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return ((c, -s, 0), (s, c, 0), (0, 0, 1))


def matmul(a: tuple, b: tuple) -> tuple:
    return tuple(tuple(sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)) for i in range(3))


def fmt(x: float) -> str:
    x = round(x, 6) + 0.0  # also folds -0.0 into 0.0
    return str(int(x)) if x == int(x) else f"{x:.6f}".rstrip("0")


def type1(part: Selected, pos: tuple, rot: tuple) -> str:
    part.used += 1
    nums = [*pos, *rot[0], *rot[1], *rot[2]]
    return f"1 {part.color} " + " ".join(fmt(n) for n in nums) + f" {part.dat}"


def shaft_lines(parts: dict, gear: Selected, z: float, axle_studs: Decimal, gear_rot: tuple) -> list:
    m = MODULE_THICKNESS_LDU
    # Beam occupies y in [-m/2, m/2]; stack from the bottom bush up to the top bush.
    bottom = m / 2 + m            # lower face of the bottom bush
    axle_len = float(axle_studs) * LDU_PER_STUD
    return [
        type1(parts["axle"], (0, bottom - axle_len / 2, z), X_TO_Y),
        type1(parts["bush"], (0, m, z), Z_TO_Y),
        type1(gear, (0, -m, z), gear_rot),
        type1(parts["bush"], (0, -2 * m, z), Z_TO_Y),
    ]


def build_ldr(sel: dict) -> str:
    parts, holes = sel["parts"], sel["beam_holes"]
    k = sel["centre_studs"]
    first = (holes - 1 - k) // 2      # centre the shaft pair on the beam
    hole_z = [(i - (holes - 1) / 2) * LDU_PER_STUD for i in range(holes)]
    z_in, z_out = hole_z[first], hole_z[first + k]
    ratio = Decimal(sel["driven_teeth"]) / Decimal(sel["driver_teeth"])
    d, n = parts["driver"], parts["driven"]

    lines = [
        f"0 {ratio:g}:1 Gear Reduction Sub-assembly (LEGO SPIKE Prime 45678-1)",
        "0 Name: 3to1_gearbox.ldr",
        "0 Author: rupam-tinkers",
        "0 !LDRAW_ORG Unofficial_Model",
        "",
        "0 // Generated by examples/generate_gearbox.py from data/spike_prime_45678.ttl",
        f"0 // {sel['driver_teeth']}T {d.ldraw_id} drives {sel['driven_teeth']}T {n.ldraw_id}: "
        f"ratio {ratio:g}:1, centre distance {k * LDU_PER_STUD} LDU ({k} studs)",
        "",
        "0 // Step 1: frame beam",
        type1(parts["beam"], (0, 0, 0), IDENTITY),
        "0 STEP",
        "",
        f"0 // Step 2: input shaft with {sel['driver_teeth']}T driver gear",
        *shaft_lines(parts, d, z_in, sel["axle_studs"], Z_TO_Y),
        "0 STEP",
        "",
        f"0 // Step 3: output shaft with {sel['driven_teeth']}T driven gear",
        *shaft_lines(parts, n, z_out, sel["axle_studs"], matmul(Z_TO_Y, rot_z(HALF_TOOTH_DEG))),
        "",
    ]
    return "\n".join(lines)


def validate_ldr(text: str) -> dict:
    """Check header, STEP markers and Type-1 line syntax (colour, position, proper rotation, .dat)."""
    lines = text.splitlines()
    for header in ("0 Name: 3to1_gearbox.ldr", "0 Author: rupam-tinkers", "0 !LDRAW_ORG Unofficial_Model"):
        assert header in lines, f"missing header {header!r}"
    type1_count = 0
    for no, line in enumerate(lines, 1):
        tokens = line.split()
        if not tokens or tokens[0] == "0":
            continue
        assert tokens[0] == "1", f"line {no}: only type-0/1 lines expected: {line!r}"
        assert len(tokens) == 15, f"line {no}: type-1 needs 15 fields, got {len(tokens)}"
        assert tokens[1].isdigit(), f"line {no}: colour must be an LDraw code"
        a = [float(t) for t in tokens[2:14]]
        rot = (a[3:6], a[6:9], a[9:12])
        det = (rot[0][0] * (rot[1][1] * rot[2][2] - rot[1][2] * rot[2][1])
               - rot[0][1] * (rot[1][0] * rot[2][2] - rot[1][2] * rot[2][0])
               + rot[0][2] * (rot[1][0] * rot[2][1] - rot[1][1] * rot[2][0]))
        assert abs(det - 1) < 1e-4, f"line {no}: rotation determinant {det}, expected 1"
        assert tokens[14].endswith(".dat"), f"line {no}: part file must end in .dat"
        type1_count += 1
    steps = sum(1 for line in lines if line.strip() == "0 STEP")
    assert steps == 2, f"expected 2 STEP markers between 3 stages, found {steps}"
    return {"type1_lines": type1_count, "steps": steps + 1}


def curie(uri: URIRef) -> str:
    return "lrdata:" + str(uri)[len(str(LRDATA)):] if str(uri).startswith(str(LRDATA)) else str(uri)


def print_summary(sel: dict) -> None:
    rows = [(p.role, curie(p.uri), p.label, p.ldraw_id, str(p.color), f"{p.used} / {p.kit_qty}")
            for p in sel["parts"].values()]
    head = ("role", "part", "label", "ldrawId", "colour", "used / kit")
    widths = [max(len(r[i]) for r in rows + [head]) for i in range(len(head))]
    for r in [head, tuple("-" * w for w in widths), *rows]:
        print("  ".join(c.ljust(w) for c, w in zip(r, widths)).rstrip())
    ratio = Decimal(sel["driven_teeth"]) / Decimal(sel["driver_teeth"])
    centre = (sel["driver_teeth"] + sel["driven_teeth"]) / TEETH_PER_STUD_OF_CENTRE_DISTANCE * LDU_PER_STUD
    print(f"\nGear ratio  {sel['driven_teeth']}T / {sel['driver_teeth']}T = {ratio:g}:1")
    print(f"Centre distance  ({sel['driven_teeth']} + {sel['driver_teeth']}) / 16 * 20 = {centre:g} LDU "
          f"({centre / LDU_PER_STUD:g} studs, integer: {centre % LDU_PER_STUD == 0})")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=OUT_PATH)
    args = parser.parse_args()

    sel = select_parts(load_graph())
    text = build_ldr(sel)

    assert sel["driven_teeth"] == TARGET_RATIO * sel["driver_teeth"]
    assert (sel["driver_teeth"] + sel["driven_teeth"]) * LDU_PER_STUD % (
        TEETH_PER_STUD_OF_CENTRE_DISTANCE * LDU_PER_STUD) == 0, "centre distance not a whole stud"
    for p in sel["parts"].values():
        assert p.used <= p.kit_qty, f"{p.label}: uses {p.used} but kit has {p.kit_qty}"

    report = validate_ldr(text)
    args.out.write_text(text, encoding="utf-8")
    print_summary(sel)
    print(f"\nWrote {args.out.relative_to(ROOT) if args.out.is_relative_to(ROOT) else args.out}: "
          f"{report['type1_lines']} parts in {report['steps']} steps, LDraw syntax OK")


if __name__ == "__main__":
    main()
