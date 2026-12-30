"""Hub profiles and kits: every kit file in data/ against the ontology."""

from pathlib import Path

import pytest
from rdflib import Graph, Literal
from rdflib.namespace import OWL, RDF, RDFS, XSD

from test_ontology import LR, ONTOLOGY_PATH, domain_range_violations, named

DATA_DIR = Path(__file__).resolve().parents[1] / "data"

# file, set number, part kinds, pieces (Rebrickable, spares excluded), protocol
KITS = [
    ("spike_prime_45678.ttl", "45678-1", 94, 524, LR.LPF2),
    ("ev3_31313.ttl", "31313-1", 101, 601, LR.RJ12),
]
EV3_ELECTRONICS = [
    (LR.ControllerHub, "95646c01", 1),
    (LR.LargeMotor, "95658", 2),
    (LR.MediumMotor, "99455", 1),
    (LR.ColorSensor, "95650", 1),
    (LR.TouchSensor, "95648", 1),
    (LR.InfraredSensor, "95654", 1),
]


@pytest.fixture(scope="module")
def onto() -> Graph:
    return Graph().parse(ONTOLOGY_PATH, format="turtle")


@pytest.fixture(scope="module", params=KITS, ids=lambda k: k[1])
def kit(request):
    return Graph().parse(DATA_DIR / request.param[0], format="turtle"), *request.param[1:]


@pytest.fixture(scope="module")
def ev3() -> Graph:
    return Graph().parse(DATA_DIR / "ev3_31313.ttl", format="turtle")


def instances(onto: Graph, g: Graph, cls) -> set:
    return {s for c in onto.transitive_subjects(RDFS.subClassOf, cls) for s in g.subjects(RDF.type, c)}


def port_labels(onto: Graph, profile, device) -> set[str]:
    return {str(label) for group in onto.objects(profile, LR.hasPortGroup)
            if (group, LR.acceptsDevice, device) in onto for label in onto.objects(group, LR.portLabel)}


def protocols(onto: Graph, g: Graph, part) -> set:
    return {p for port in g.objects(part, LR.hasPortType) for p in onto.objects(port, LR.portProtocol)}


@pytest.mark.parametrize("profile, motors, sensors, total", [
    (LR.SpikePrimeHubProfile, set("ABCDEF"), set("ABCDEF"), 6),
    (LR.EV3BrickProfile, set("ABCD"), set("1234"), 8),
], ids=["SPIKE", "EV3"])
def test_hub_profiles(onto, profile, motors, sensors, total):
    assert port_labels(onto, profile, LR.Motor) == motors
    assert port_labels(onto, profile, LR.Sensor) == sensors
    assert len(motors | sensors) == total


def test_profiles_follow_their_own_vocabulary(onto):
    individuals = Graph()
    for cls in (LR.HubProfile, LR.PortGroup, LR.PortType):
        for s in onto.subjects(RDF.type, cls):
            for triple in onto.triples((s, None, None)):
                individuals.add(triple)
    assert domain_range_violations(onto, individuals) == []


def test_kit_conforms_to_ontology(onto, kit):
    g = kit[0]
    assert domain_range_violations(onto, g) == []
    classes = named(onto, OWL.Class)
    for part in g.subjects(LR.rebrickablePartNum, None):
        types = set(g.objects(part, RDF.type))
        assert len(types) == 1 and types <= classes


def test_kit_totals_and_identity(kit):
    g, set_num, kinds, pieces, _ = kit
    node = g.value(predicate=RDF.type, object=LR.Kit)
    assert g.value(node, LR.setNumber) == Literal(set_num, datatype=XSD.string)
    parts = set(g.subjects(LR.rebrickablePartNum, None))
    assert parts == set(g.subjects(LR.inKit, node)) and len(parts) == kinds
    assert sum(g.value(p, LR.inKitQuantity).toPython() for p in parts) == pieces


def test_electronics_share_the_protocol_of_their_hub(onto, kit):
    g, protocol = kit[0], kit[4]
    hub = g.value(predicate=RDF.type, object=LR.ControllerHub)
    profile = g.value(hub, LR.hasHubProfile)
    labels = [label for group in onto.objects(profile, LR.hasPortGroup) for label in onto.objects(group, LR.portLabel)]
    assert g.value(hub, LR.portCount).toPython() == len(labels)
    for part in {hub} | instances(onto, g, LR.Motor) | instances(onto, g, LR.Sensor):
        assert protocols(onto, g, part) == {protocol}, part


@pytest.mark.parametrize("cls, part_num, quantity", EV3_ELECTRONICS, ids=lambda v: getattr(v, "fragment", None))
def test_ev3_electronics(ev3, cls, part_num, quantity):
    [part] = ev3.subjects(RDF.type, cls)
    assert str(ev3.value(part, LR.rebrickablePartNum)) == part_num
    assert ev3.value(part, LR.inKitQuantity).toPython() == quantity


def test_links_and_connectors_are_described(onto, kit):
    g = kit[0]
    for part in instances(onto, g, LR.KinematicLink) | instances(onto, g, LR.Axle):
        assert g.value(part, LR.hasLengthStuds) is not None, part
    for part in instances(onto, g, LR.JointConnector):
        assert g.value(part, LR.connectorFamily) is not None, part


def test_ev3_names_that_need_care(ev3):
    def part(num):
        return ev3.value(predicate=LR.rebrickablePartNum, object=Literal(num, datatype=XSD.string))
    assert float(ev3.value(part("59426"), LR.hasLengthStuds)) == 5.5
    assert ev3.value(part("6632"), RDF.type) == LR.StraightBeam
    assert ev3.value(part("32905"), RDF.type) == LR.WormGear
    assert ev3.value(part("53992"), RDF.type) == LR.Transmission
