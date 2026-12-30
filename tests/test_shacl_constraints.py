"""SHACL guardrails for candidate robot designs (ontology/constraints.shacl.ttl).

Each design is validated with pyshacl against ontology + kit graph + design.
The negative fixtures are the valid rover with one minimal edit each, so every
one must trip exactly its own shape.

    uv run pytest tests/test_shacl_constraints.py
    uv run python tests/test_shacl_constraints.py   # prints a validation summary table
"""

from pathlib import Path

import pytest
from pyshacl import validate
from rdflib import Graph, Namespace
from rdflib.namespace import RDF, RDFS

from test_ontology import LR, ONTOLOGY_PATH, domain_range_violations

ROOT = Path(__file__).resolve().parents[1]
KG_PATH = ROOT / "data" / "spike_prime_45678.ttl"
SHAPES_PATH = ROOT / "ontology" / "constraints.shacl.ttl"
ROVER_PATH = Path(__file__).resolve().parent / "fixtures" / "valid_spike_prime_rover.ttl"

SH = Namespace("http://www.w3.org/ns/shacl#")
LRSH = Namespace("https://rupam-tinkers.github.io/lego-robotics-kg/shapes#")
ROVER = Namespace("https://rupam-tinkers.github.io/lego-robotics-kg/designs/rover#")

UPDATE_PREFIXES = f"""
PREFIX lr:    <{LR}>
PREFIX rover: <{ROVER}>
"""

# shape -> (SPARQL Update applied to the valid rover, expected message fragment)
NEGATIVE_FIXTURES = {
    "InventoryCapShape": (
        # 7 x Technic Beam 1 x 15 Thick; the kit has 6.
        """DELETE { rover:beams lr:usedQuantity ?q }
           INSERT { rover:beams lr:usedQuantity 7 }
           WHERE  { rover:beams lr:usedQuantity ?q }""",
        "is used 7 times but the SPIKE Prime 45678-1 kit provides 6",
    ),
    "HubPortBudgetShape": (
        # The kit holds exactly 6 motors + sensors, so exceeding the hub's ports
        # without also exceeding inventory needs extra stock: a test-only
        # expansion part with its own quantity, so InventoryCapShape stays quiet.
        """INSERT DATA {
             rover:expansionSensor a lr:DistanceSensor ;
                 lr:partName "Test-only expansion distance sensor" ;
                 lr:inKitQuantity 3 .
             rover:expansionSensors a lr:PartUsage ;
                 lr:usesPart rover:expansionSensor ; lr:usedQuantity 3 .
             rover:design lr:hasPartUsage rover:expansionSensors .
           }""",
        "Design uses 7 motors and sensors",
    ),
    "ProtocolCompatibilityShape": (
        # A sensor with an EV3 plug: a test-only part, so InventoryCapShape stays quiet.
        """INSERT DATA {
             rover:rj12Sensor a lr:TouchSensor ;
                 lr:partName "Test-only RJ12 touch sensor" ;
                 lr:hasPortType lr:RJ12Port ;
                 lr:inKitQuantity 1 .
             rover:rj12Usage a lr:PartUsage ;
                 lr:usesPart rover:rj12Sensor ; lr:usedQuantity 1 .
             rover:design lr:hasPartUsage rover:rj12Usage .
           }""",
        "has an RJ12 plug, but no hub in the design has RJ12 ports",
    ),
    "ConnectorCompatibilityShape": (
        # A pin pushed into the 12T gear's axle hole.
        """DELETE { rover:motorAxleToDriver lr:connectorFamily ?f }
           INSERT { rover:motorAxleToDriver lr:connectorFamily "Pin" }
           WHERE  { rover:motorAxleToDriver lr:connectorFamily ?f }""",
        "family Pin into a socket that only accepts Axle",
    ),
    "GearMeshDistanceShape": (
        # 12T + 36T need 60 LDU; placed 50 LDU apart.
        """DELETE { rover:leftMesh lr:centerDistanceLDU ?d }
           INSERT { rover:leftMesh lr:centerDistanceLDU 50.0 }
           WHERE  { rover:leftMesh lr:centerDistanceLDU ?d }""",
        "50.0 LDU apart, but their tooth counts require 60",
    ),
    "MotorDualAnchorShape": (
        # Right motor held by a single pin.
        """DELETE { rover:rightMount lr:anchorCount ?n }
           INSERT { rover:rightMount lr:anchorCount 1 }
           WHERE  { rover:rightMount lr:anchorCount ?n }""",
        "is anchored by 1 point(s)",
    ),
    "SymmetricDriveWheelShape": (
        # Right side geared 12T:28T while the left is 12T:36T.
        """DELETE { rover:rightWheel lr:effectiveGearRatio ?r }
           INSERT { rover:rightWheel lr:effectiveGearRatio 2.333 }
           WHERE  { rover:rightWheel lr:effectiveGearRatio ?r }""",
        "at ratio 2.333",
    ),
    "UsageQuantityShape": (
        "DELETE { rover:bushes lr:usedQuantity ?q } WHERE { rover:bushes lr:usedQuantity ?q }",
        "has the quantity missing",
    ),
}


def load(path: Path) -> Graph:
    return Graph().parse(path, format="turtle")


@pytest.fixture(scope="module")
def onto() -> Graph:
    return load(ONTOLOGY_PATH)


@pytest.fixture(scope="module")
def kit() -> Graph:
    return load(KG_PATH)


@pytest.fixture(scope="module")
def shapes() -> Graph:
    return load(SHAPES_PATH)


def rover_design(update: str | None = None) -> Graph:
    g = load(ROVER_PATH)
    if update:
        g.update(UPDATE_PREFIXES + update)
    return g


def run_shacl(onto: Graph, kit: Graph, shapes: Graph, design: Graph) -> tuple[bool, list[dict]]:
    data = onto + kit + design
    conforms, report, _ = validate(data, shacl_graph=shapes, advanced=True, inference="none")
    results = [
        {
            "shape": report.value(r, SH.sourceShape),
            "focus": report.value(r, SH.focusNode),
            "message": str(report.value(r, SH.resultMessage)),
        }
        for r in report.subjects(RDF.type, SH.ValidationResult)
    ]
    return conforms, results


# --- shapes graph -----------------------------------------------------------------

def test_shapes_graph_declares_the_design_shapes(shapes):
    node_shapes = set(shapes.subjects(RDF.type, SH.NodeShape))
    assert node_shapes == {LRSH[name] for name in NEGATIVE_FIXTURES}
    for shape in node_shapes:
        assert (shape, SH.targetClass, LR.RobotDesign) in shapes
        assert shapes.value(shape, RDFS.label) and shapes.value(shape, RDFS.comment)
        constraint = shapes.value(shape, SH.sparql)
        assert shapes.value(constraint, SH.message), f"{shape} lacks sh:message"
        assert "$this" in str(shapes.value(constraint, SH.select))
        prefixes = shapes.value(constraint, SH.prefixes)
        declared = {str(shapes.value(d, SH.prefix)) for d in shapes.objects(prefixes, SH.declare)}
        assert {"lr", "rdf", "rdfs", "xsd"} <= declared


def test_design_vocabulary_is_declared(onto):
    for cls in (LR.RobotDesign, LR.PartUsage, LR.PortConnection, LR.GearMesh,
                LR.MotorMount, LR.DriveWheel):
        assert (cls, RDF.type, None) in onto and onto.value(cls, RDFS.label)
    assert (LR.PortConnection, RDFS.subClassOf, LR.Connection) in onto
    assert (LR.GearMesh, RDFS.subClassOf, LR.GearMeshPair) in onto


# --- valid design -----------------------------------------------------------------

def test_valid_spike_prime_rover(onto, kit, shapes):
    conforms, results = run_shacl(onto, kit, shapes, rover_design())
    assert conforms, "\n".join(r["message"] for r in results)
    assert results == []


def test_valid_rover_uses_ontology_vocabulary_correctly(onto, kit):
    assert domain_range_violations(onto, kit + rover_design()) == []


def test_valid_rover_uses_two_motors_and_geared_drive(kit):
    design = rover_design()
    motors = [u for u in design.subjects(LR.usesPart, None)
              if (design.value(u, LR.usesPart), RDF.type, LR.MediumMotor) in kit]
    assert len(motors) == 2
    assert len(set(design.objects(ROVER.design, LR.hasGearMesh))) == 2


# --- one violation per shape ------------------------------------------------------

@pytest.mark.parametrize("shape_name", list(NEGATIVE_FIXTURES))
def test_negative_fixture_trips_only_its_shape(onto, kit, shapes, shape_name):
    update, fragment = NEGATIVE_FIXTURES[shape_name]
    conforms, results = run_shacl(onto, kit, shapes, rover_design(update))
    assert not conforms
    assert {r["shape"] for r in results} == {LRSH[shape_name]}, results
    assert all(r["focus"] == ROVER.design for r in results)
    assert any(fragment in r["message"] for r in results), [r["message"] for r in results]


def test_part_missing_from_kit_counts_as_zero_stock(onto, kit, shapes):
    update = """INSERT DATA {
                  rover:design lr:hasPartUsage rover:foreign .
                  rover:foreign a lr:PartUsage ;
                      lr:usesPart <https://example.org/part/88013> ; lr:usedQuantity 1 .
                }"""
    conforms, results = run_shacl(onto, kit, shapes, rover_design(update))
    assert not conforms
    assert {r["shape"] for r in results} == {LRSH.InventoryCapShape}
    assert any("a part not in the kit" in r["message"] and "provides 0" in r["message"]
               for r in results)


@pytest.mark.parametrize("quantity", ["0", "-4", "0.5", '"two"', '"two"^^xsd:integer'])
def test_quantity_must_be_a_whole_number_of_one_or_more(onto, kit, shapes, quantity):
    update = f"""PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
                DELETE {{ rover:bushes lr:usedQuantity ?q }} INSERT {{ rover:bushes lr:usedQuantity {quantity} }}
                WHERE  {{ rover:bushes lr:usedQuantity ?q }}"""
    conforms, results = run_shacl(onto, kit, shapes, rover_design(update))
    assert not conforms
    assert {r["shape"] for r in results} == {LRSH.UsageQuantityShape}, results


def test_negative_quantity_cannot_hide_extra_motors(onto, kit, shapes):
    """Six motors and two sensors on six ports, with a usage of -4 motors to cancel some."""
    update = """INSERT DATA {
        rover:design lr:hasPartUsage rover:extra , rover:minus ;
            lr:hasMotorMount rover:extraMount , rover:minusMount .
        rover:extra a lr:PartUsage ; lr:usesPart lrdata:part_54696 ; lr:usedQuantity 4 .
        rover:minus a lr:PartUsage ; lr:usesPart lrdata:part_54696 ; lr:usedQuantity -4 .
        rover:extraMount a lr:MotorMount ; lr:motorUsage rover:extra ; lr:anchorCount 2 .
        rover:minusMount a lr:MotorMount ; lr:motorUsage rover:minus ; lr:anchorCount 2 .
    }"""
    conforms, results = run_shacl(onto, kit, shapes, rover_design(
        "PREFIX lrdata: <https://rupam-tinkers.github.io/lego-robotics-kg/data/45678-1#>" + update))
    assert not conforms
    messages = {r["shape"]: r["message"] for r in results}
    assert set(messages) == {LRSH.UsageQuantityShape, LRSH.HubPortBudgetShape, LRSH.InventoryCapShape}
    assert "has the quantity -4" in messages[LRSH.UsageQuantityShape]
    assert "uses 8 motors and sensors" in messages[LRSH.HubPortBudgetShape]


# --- summary table ----------------------------------------------------------------

def summary() -> None:
    onto, kit, shapes = load(ONTOLOGY_PATH), load(KG_PATH), load(SHAPES_PATH)
    cases = [("valid_spike_prime_rover", None, "(none)")]
    cases += [(f"violates {name}", update, name) for name, (update, _) in NEGATIVE_FIXTURES.items()]
    rows = []
    for label, update, expected in cases:
        conforms, results = run_shacl(onto, kit, shapes, rover_design(update))
        fired = sorted({r["shape"].split("#")[-1] for r in results}) or ["(none)"]
        message = results[0]["message"] if results else ""
        ok = fired == [expected]
        rows.append((label, str(conforms), ", ".join(fired), "PASS" if ok else "FAIL",
                     message[:90] + ("…" if len(message) > 90 else "")))
    head = ("fixture", "conforms", "shapes fired", "check", "first message")
    widths = [max(len(r[i]) for r in rows + [head]) for i in range(len(head))]
    for r in [head, tuple("-" * w for w in widths), *rows]:
        print("  ".join(c.ljust(w) for c, w in zip(r, widths)).rstrip())


if __name__ == "__main__":
    summary()
