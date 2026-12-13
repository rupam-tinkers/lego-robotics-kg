from decimal import Decimal
from pathlib import Path

import pytest
from rdflib import Graph, Literal
from rdflib.namespace import OWL, RDF, RDFS, XSD

from test_ontology import LR, ONTOLOGY_PATH, domain_range_violations, named

KG_PATH = Path(__file__).resolve().parents[1] / "data" / "spike_prime_45678.ttl"

EXPECTED_ELECTRONICS = [
    (LR.ControllerHub, "45601", 1),
    (LR.LargeMotor, "54675", 1),
    (LR.MediumMotor, "54696", 2),
    (LR.ColorSensor, "37308", 1),
    (LR.DistanceSensor, "37316", 1),
    (LR.ForceSensor, "37312", 1),
]


@pytest.fixture(scope="module")
def onto() -> Graph:
    return Graph().parse(ONTOLOGY_PATH, format="turtle")


@pytest.fixture(scope="module")
def kg() -> Graph:
    return Graph().parse(KG_PATH, format="turtle")


@pytest.fixture(scope="module")
def parts(kg):
    return set(kg.subjects(LR.rebrickablePartNum, None))


def instances(kg: Graph, onto: Graph, cls) -> set:
    subclasses = set(onto.transitive_subjects(RDFS.subClassOf, cls))
    return {s for c in subclasses for s in kg.subjects(RDF.type, c)}


def test_kg_parses_with_ontology(onto, kg):
    merged = onto + kg
    assert len(merged) == len(onto) + len(kg)
    assert len(kg) > 0


def test_kg_conforms_to_ontology(onto, kg):
    assert domain_range_violations(onto, kg) == []


def test_every_part_typed_with_declared_class(onto, kg, parts):
    classes = named(onto, OWL.Class)
    for p in parts:
        types = set(kg.objects(p, RDF.type))
        assert len(types) == 1 and types <= classes, f"{p} has types {types}"


@pytest.mark.parametrize(
    "cls, part_num, quantity", EXPECTED_ELECTRONICS, ids=lambda v: getattr(v, "fragment", None)
)
def test_core_electronics_present(kg, cls, part_num, quantity):
    matches = list(kg.subjects(RDF.type, cls))
    assert len(matches) == 1, f"expected one {cls.fragment}, found {matches}"
    part = matches[0]
    assert kg.value(part, LR.rebrickablePartNum) == Literal(part_num, datatype=XSD.string)
    assert kg.value(part, LR.inKitQuantity).toPython() == quantity
    assert (part, LR.hasPortType, LR.LPF2Port) in kg


def test_hub_has_six_ports(kg):
    hub = kg.value(predicate=RDF.type, object=LR.ControllerHub)
    assert kg.value(hub, LR.portCount).toPython() == 6


def test_gears_have_integer_tooth_counts(onto, kg):
    gears = instances(kg, onto, LR.Gear)
    assert gears
    for gear in gears:
        teeth = kg.value(gear, LR.hasToothCount)
        assert teeth is not None and teeth.datatype == XSD.integer, gear
        assert teeth.toPython() > 0
    counts = {kg.value(g, LR.hasToothCount).toPython() for g in gears}
    assert {12, 20, 28, 36} <= counts


@pytest.mark.parametrize(
    "cls", [LR.Beam, LR.Frame, LR.Panel, LR.Axle, LR.Rack], ids=lambda c: c.fragment
)
def test_links_axles_and_racks_have_positive_length(onto, kg, cls):
    members = instances(kg, onto, cls)
    assert members
    for m in members:
        length = kg.value(m, LR.hasLengthStuds)
        assert length is not None and length.datatype == XSD.decimal, m
        assert length.toPython() > Decimal(0)


def test_every_part_has_ldraw_id(kg, parts):
    for p in parts:
        ldraw = kg.value(p, LR.ldrawId)
        assert ldraw is not None and str(ldraw).strip(), p
        assert not str(ldraw).endswith(".dat"), p


def test_every_part_has_core_attributes(kg, parts):
    for p in parts:
        for prop in (LR.partName, LR.colorName, LR.inKitQuantity):
            assert kg.value(p, prop) is not None, f"{p} lacks {prop.fragment}"
        assert kg.value(p, LR.inKitQuantity).toPython() > 0


def test_kit_totals(kg, parts):
    # Rebrickable inventory 109612 (45678-1 v2), spares excluded.
    assert len(parts) == 94
    assert sum(kg.value(p, LR.inKitQuantity).toPython() for p in parts) == 524


def test_every_joint_connector_has_a_family(onto, kg):
    connectors = instances(kg, onto, LR.JointConnector)
    assert connectors
    for c in connectors:
        assert set(kg.objects(c, LR.connectorFamily)), f"{c} has no lr:connectorFamily"
    families = {str(f) for f in kg.objects(None, LR.connectorFamily)}
    assert {"Stud", "Pin", "Axle", "Ball"} <= families


@pytest.mark.parametrize(
    "cls, expected",
    [(LR.ControllerHub, 1), (LR.Actuator, 2), (LR.Sensor, 3), (LR.Transmission, 11),
     (LR.KinematicLink, 24), (LR.JointConnector, 31), (LR.CableAndClip, 2), (LR.Part, 94)],
    ids=lambda v: getattr(v, "fragment", None),
)
def test_robotics_class_counts(onto, kg, cls, expected):
    # Unique part types per robotics role, subclasses included.
    assert len(instances(kg, onto, cls)) == expected


def test_holes_accept_inserted_connectors(onto, kg):
    pins = instances(kg, onto, LR.Pin) | instances(kg, onto, LR.BallJoint)
    axles = instances(kg, onto, LR.Axle) | instances(kg, onto, LR.AxlePin)
    assert pins and axles
    assert set(kg.objects(LR.PinHole, LR.acceptsConnector)) == pins
    assert set(kg.objects(LR.AxleHole, LR.acceptsConnector)) == axles
