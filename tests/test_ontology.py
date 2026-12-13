from decimal import Decimal
from pathlib import Path

import pytest
from rdflib import BNode, Graph, Literal, Namespace, URIRef
from rdflib.namespace import OWL, RDF, RDFS, XSD

ONTOLOGY_PATH = Path(__file__).resolve().parents[1] / "ontology" / "robotics_ontology.ttl"

LR = Namespace("https://rupam-tinkers.github.io/lego-robotics-kg/ontology#")
LRDATA = Namespace("https://rupam-tinkers.github.io/lego-robotics-kg/data/45678-1#")

ANNOTATED_TYPES = (OWL.Class, OWL.ObjectProperty, OWL.DatatypeProperty)


@pytest.fixture(scope="module")
def onto() -> Graph:
    g = Graph()
    g.parse(ONTOLOGY_PATH, format="turtle")
    return g


def named(g: Graph, rdf_type: URIRef) -> set[URIRef]:
    # Anonymous class expressions (e.g. owl:unionOf) are excluded on purpose.
    return {s for s in g.subjects(RDF.type, rdf_type) if isinstance(s, URIRef)}


def superclasses(onto: Graph, cls: URIRef) -> set[URIRef]:
    return set(onto.transitive_objects(cls, RDFS.subClassOf))


def domain_range_violations(onto: Graph, data: Graph) -> list[str]:
    """Check every lr: triple in `data` against the ontology's declarations,
    rdfs:domain and rdfs:range (closed-world, no inference beyond subClassOf*)."""
    object_props = named(onto, OWL.ObjectProperty)
    datatype_props = named(onto, OWL.DatatypeProperty)
    classes = named(onto, OWL.Class)

    def types_of(node) -> set[URIRef]:
        found: set[URIRef] = set()
        for t in data.objects(node, RDF.type):
            found |= superclasses(onto, t)
        for t in onto.objects(node, RDF.type):  # named individuals, e.g. lr:PinHole
            found |= superclasses(onto, t)
        return found

    errors = []
    for s, p, o in data:
        if p == RDF.type:
            if str(o).startswith(str(LR)) and o not in classes:
                errors.append(f"undeclared class {o}")
            continue
        if not str(p).startswith(str(LR)):
            continue
        if p not in object_props | datatype_props:
            errors.append(f"undeclared property {p}")
            continue
        for dom in onto.objects(p, RDFS.domain):
            if dom not in types_of(s):
                errors.append(f"{s} {p}: subject not a {dom}")
        for rng in onto.objects(p, RDFS.range):
            if p in datatype_props:
                if not isinstance(o, Literal) or o.datatype != rng:
                    errors.append(f"{s} {p} {o!r}: expected literal of {rng}")
            elif rng not in types_of(o):
                errors.append(f"{s} {p} {o}: object not a {rng}")
    return errors


def mock_gear_mesh() -> Graph:
    """A 12T -> 36T spur-gear reduction (3:1), centre distance (12+36)/16 = 3 studs."""
    g = Graph()
    g.bind("lr", LR)
    g.bind("lrdata", LRDATA)

    gear12, gear36 = LRDATA["part_32270"], LRDATA["part_32498"]
    g.add((gear12, RDF.type, LR.SpurGear))
    g.add((gear12, LR.rebrickablePartNum, Literal("32270", datatype=XSD.string)))
    g.add((gear12, LR.hasToothCount, Literal(12, datatype=XSD.integer)))
    g.add((gear12, LR.hasPortType, LR.AxleHole))
    g.add((gear36, RDF.type, LR.SpurGear))
    g.add((gear36, LR.rebrickablePartNum, Literal("32498", datatype=XSD.string)))
    g.add((gear36, LR.hasToothCount, Literal(36, datatype=XSD.integer)))
    g.add((gear36, LR.hasPortType, LR.AxleHole))
    g.add((gear12, LR.meshesWith, gear36))

    design, mesh = LRDATA["design_reduction"], LRDATA["mesh_12_36"]
    g.add((design, RDF.type, LR.RobotDesign))
    g.add((design, LR.hasGearMesh, mesh))
    g.add((mesh, RDF.type, LR.GearMeshPair))
    g.add((mesh, LR.driverGear, gear12))
    g.add((mesh, LR.drivenGear, gear36))
    g.add((mesh, LR.centerDistanceStuds, Literal(Decimal("3.0"), datatype=XSD.decimal)))

    for gear in (gear12, gear36):
        usage = BNode()
        g.add((design, LR.hasPartUsage, usage))
        g.add((usage, RDF.type, LR.PartUsage))
        g.add((usage, LR.usesPart, gear))
        g.add((usage, LR.usedQuantity, Literal(1, datatype=XSD.integer)))
    return g


def test_ontology_parses(onto):
    assert len(onto) > 0
    assert (None, RDF.type, OWL.Ontology) in onto


@pytest.mark.parametrize("rdf_type", ANNOTATED_TYPES, ids=lambda t: t.fragment)
def test_every_term_has_label_and_comment(onto, rdf_type):
    terms = named(onto, rdf_type)
    assert terms, f"no {rdf_type} declared"
    missing = [
        f"{t} lacks {a.fragment}"
        for t in sorted(terms)
        for a in (RDFS.label, RDFS.comment)
        if onto.value(t, a) is None
    ]
    assert not missing, "\n".join(missing)


def test_every_property_has_domain_and_range(onto):
    props = named(onto, OWL.ObjectProperty) | named(onto, OWL.DatatypeProperty)
    missing = [
        f"{p} lacks {a.fragment}"
        for p in sorted(props)
        for a in (RDFS.domain, RDFS.range)
        if onto.value(p, a) is None
    ]
    assert not missing, "\n".join(missing)


@pytest.mark.parametrize(
    "parent, children",
    [
        (LR.Part, [LR.Hub, LR.Actuator, LR.Sensor, LR.TorqueTransmitter,
                   LR.StructuralElement, LR.Connector, LR.CableAndClip]),
        (LR.Hub, [LR.ProgrammableHub]),
        (LR.Actuator, [LR.LargeMotor, LR.MediumMotor]),
        (LR.Sensor, [LR.ColorSensor, LR.DistanceSensor, LR.ForceSensor]),
        (LR.TorqueTransmitter, [LR.SpurGear, LR.BevelGear, LR.WormGear, LR.Axle, LR.Wheel]),
        (LR.StructuralElement, [LR.StraightBeam, LR.AngularBeam, LR.Frame]),
        (LR.Connector, [LR.FrictionPin, LR.FrictionlessPin, LR.AxlePin, LR.Bush]),
    ],
    ids=lambda v: v.fragment if isinstance(v, URIRef) else None,
)
def test_part_hierarchy(onto, parent, children):
    for child in children:
        assert (child, RDFS.subClassOf, parent) in onto, f"{child} not subClassOf {parent}"


def test_port_type_individuals(onto):
    for port in (LR.PinHole, LR.AxleHole, LR.Stud, LR.LPF2Port):
        assert (port, RDF.type, LR.PortType) in onto
        assert (port, RDF.type, OWL.NamedIndividual) in onto


def test_mock_gear_mesh_conforms_to_ontology(onto):
    assert domain_range_violations(onto, mock_gear_mesh()) == []


def test_mock_gear_mesh_is_queryable(onto):
    g = mock_gear_mesh() + onto
    rows = list(g.query(
        """
        SELECT ?ratio ?expected ?actual WHERE {
            ?design lr:hasGearMesh ?mesh .
            ?mesh lr:driverGear/lr:hasToothCount ?a ;
                  lr:drivenGear/lr:hasToothCount ?b ;
                  lr:centerDistanceStuds ?actual .
            BIND(?b / ?a AS ?ratio)
            BIND((?a + ?b) / 16 AS ?expected)
        }
        """,
        initNs={"lr": LR},
    ))
    assert len(rows) == 1
    ratio, expected, actual = (r.toPython() for r in rows[0])
    assert ratio == 3
    assert expected == actual == Decimal("3.0")


def test_checker_flags_bad_gear_mesh(onto):
    # Guard against a vacuous checker: an axle is not a gear, and teeth must be integers.
    g = mock_gear_mesh()
    axle = LRDATA["part_3706"]
    g.add((axle, RDF.type, LR.Axle))
    g.add((LRDATA["mesh_12_36"], LR.drivenGear, axle))
    g.add((axle, LR.hasToothCount, Literal("12")))
    errors = domain_range_violations(onto, g)
    assert any("drivenGear" in e and "object not a" in e for e in errors)
    assert any("hasToothCount" in e and "subject not a" in e for e in errors)
    assert any("hasToothCount" in e and "expected literal" in e for e in errors)
