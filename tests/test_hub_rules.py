"""Hub ports, plug types and inventory mode across kits (ontology/constraints.shacl.ttl).

BOOST is not in data/ yet. A made-up hub with two free LPF2 ports, like the BOOST
Move Hub, shows that the rules read any hub from its profile.
"""

from pathlib import Path

import pytest
from rdflib import Graph

from test_ontology import ONTOLOGY_PATH, domain_range_violations
from test_shacl_constraints import KG_PATH, LRSH, SHAPES_PATH, load, run_shacl

EV3_PATH = KG_PATH.with_name("ev3_31313.ttl")
EV3_ROVER = Path(__file__).resolve().parent / "fixtures" / "valid_ev3_rover.ttl"

SPIKE = {"hub": "s:part_45601", "motor": "s:part_54696", "sensor": "s:part_37308"}
EV3 = {"hub": "e:part_95646c01", "motor": "e:part_95658", "sensor": "e:part_95648"}
TWO_PORT = {"hub": "t:hub", "motor": "s:part_54696", "sensor": "s:part_37308"}

PREFIXES = """
@prefix lr: <https://rupam-tinkers.github.io/lego-robotics-kg/ontology#> .
@prefix s: <https://rupam-tinkers.github.io/lego-robotics-kg/data/45678-1#> .
@prefix e: <https://rupam-tinkers.github.io/lego-robotics-kg/data/31313-1#> .
@prefix t: <urn:test#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
"""
TWO_PORT_HUB = PREFIXES + """
t:hub a lr:ControllerHub ; lr:partName "Two-port hub" ; lr:inKitQuantity 1 ; lr:hasHubProfile t:profile .
t:profile a lr:HubProfile ; rdfs:label "Two-port hub profile" ; lr:hasPortGroup t:ports .
t:ports a lr:PortGroup ; lr:groupPortType lr:LPF2Port ; lr:acceptsDevice lr:Motor , lr:Sensor ;
    lr:portLabel "C" , "D" .
"""
PORTS, PLUGS, STOCK = LRSH.HubPortBudgetShape, LRSH.ProtocolCompatibilityShape, LRSH.InventoryCapShape


@pytest.fixture(scope="module")
def onto() -> Graph:
    return load(ONTOLOGY_PATH)


@pytest.fixture(scope="module")
def kits() -> Graph:
    return load(KG_PATH) + load(EV3_PATH) + Graph().parse(data=TWO_PORT_HUB, format="turtle")


@pytest.fixture(scope="module")
def shapes() -> Graph:
    return load(SHAPES_PATH)


def design(*parts: tuple[str, int], mode: str | None = "unlimited") -> Graph:
    """A design of (part, quantity) usages. Unlimited by default: these tests are about ports."""
    ttl = PREFIXES + "t:bot a lr:RobotDesign .\n"
    if mode:
        ttl += f't:bot lr:inventoryMode "{mode}" .\n'
    for i, (part, quantity) in enumerate(parts):
        ttl += (f"t:bot lr:hasPartUsage t:u{i} . t:u{i} a lr:PartUsage ; lr:usesPart {part} ; "
                f"lr:usedQuantity {quantity} .\n"
                f"t:bot lr:hasMotorMount t:m{i} . t:m{i} a lr:MotorMount ; lr:motorUsage t:u{i} ; lr:anchorCount 2 .\n")
    return Graph().parse(data=ttl, format="turtle")


def robot(hub: dict, motors: int, sensors: int, hubs: int = 1) -> list[tuple[str, int]]:
    parts = [(hub["hub"], hubs), (hub["motor"], motors), (hub["sensor"], sensors)]
    return [p for p in parts if p[1]]


def check(onto, kits, shapes, graph) -> dict:
    """shape -> sorted messages"""
    found: dict = {}
    for r in run_shacl(onto, kits, shapes, graph)[1]:
        found.setdefault(r["shape"], []).append(r["message"])
    return {shape: sorted(messages) for shape, messages in found.items()}


def test_valid_ev3_rover(onto, shapes):
    ev3, rover = load(EV3_PATH), load(EV3_ROVER)
    assert run_shacl(onto, ev3, shapes, rover) == (True, [])
    assert domain_range_violations(onto, ev3 + rover) == []


@pytest.mark.parametrize("parts", [
    robot(EV3, 4, 4), robot(SPIKE, 6, 0), robot(SPIKE, 0, 6), robot(SPIKE, 3, 3),
    robot(TWO_PORT, 1, 1), robot(EV3, 8, 8, hubs=2),
    robot(EV3, 4, 4) + robot(SPIKE, 3, 3),
    robot(SPIKE, 3, 3, hubs=0), robot(EV3, 4, 4, hubs=0),
], ids=["ev3-full", "spike-motors", "spike-sensors", "spike-mixed", "two-port", "two-bricks",
        "ev3-and-spike-hub", "no-hub-spike", "no-hub-ev3"])
def test_designs_within_the_ports(onto, kits, shapes, parts):
    assert check(onto, kits, shapes, design(*parts)) == {}


@pytest.mark.parametrize("parts, expected", [
    (robot(EV3, 5, 0), ["uses 5 motors but the EV3 Brick has only 4 RJ12 ports for motors. Remove 1 "]),
    (robot(EV3, 0, 5), ["uses 5 sensors but the EV3 Brick has only 4 RJ12 ports for sensors. Remove 1 "]),
    (robot(EV3, 5, 6), ["uses 5 motors but", "uses 6 sensors but"]),
    (robot(SPIKE, 7, 0), ["uses 7 motors and sensors but the SPIKE Prime Large Hub has only 6 LPF2 ports"]),
    (robot(TWO_PORT, 2, 1), ["uses 3 motors and sensors but the Two-port hub has only 2 LPF2 ports"]),
    (robot(EV3, 9, 0, hubs=2), ["uses 9 motors but the EV3 Brick has only 8 RJ12 ports"]),
    (robot(EV3, 5, 0) + robot(SPIKE, 1, 0), ["uses 5 motors but the EV3 Brick has only 4"]),
    (robot(SPIKE, 7, 0, hubs=0), ["uses 7 motors and sensors but"]),
], ids=["ev3-5-motors", "ev3-5-sensors", "ev3-both", "spike-7", "two-port-3", "two-bricks-9",
        "spare-spike-ports-do-not-help", "no-hub"])
def test_designs_over_the_ports(onto, kits, shapes, parts, expected):
    found = check(onto, kits, shapes, design(*parts))
    assert set(found) == {PORTS}, found
    assert len(found[PORTS]) == len(expected)
    assert all(text in message for text, message in zip(expected, found[PORTS])), found


@pytest.mark.parametrize("hub, device, plug", [
    (EV3, SPIKE["motor"], "LPF2"), (EV3, SPIKE["sensor"], "LPF2"),
    (SPIKE, EV3["motor"], "RJ12"), (SPIKE, EV3["sensor"], "RJ12"), (TWO_PORT, EV3["motor"], "RJ12"),
], ids=["spike-motor-on-ev3", "spike-sensor-on-ev3", "ev3-motor-on-spike", "ev3-sensor-on-spike", "ev3-motor-on-two-port"])
def test_wrong_plug(onto, kits, shapes, hub, device, plug):
    found = check(onto, kits, shapes, design(*robot(hub, 1, 1), (device, 1)))
    assert set(found) == {PLUGS} and len(found[PLUGS]) == 1, found
    assert f"has an {plug} plug, but no hub in the design has {plug} ports" in found[PLUGS][0]


@pytest.mark.parametrize("mode", [None, "limited", "Unlimited"])
def test_stock_counts_unless_the_mode_is_unlimited(onto, kits, shapes, mode):
    found = check(onto, kits, shapes, design(*robot(EV3, 3, 0), mode=mode))
    assert set(found) == {STOCK}
    assert "is used 3 times but the MINDSTORMS EV3 31313-1 kit provides 2" in found[STOCK][0]


def test_unlimited_still_rejects_unknown_parts(onto, kits, shapes):
    found = check(onto, kits, shapes, design(("t:unknown", 1)))
    assert set(found) == {STOCK} and "a part not in the kit" in found[STOCK][0]


def test_unlimited_keeps_the_physical_rules(onto, shapes):
    update = """PREFIX lr: <https://rupam-tinkers.github.io/lego-robotics-kg/ontology#>
        DELETE { ?m lr:anchorCount 2 } INSERT { ?m lr:anchorCount 1 . ?d lr:inventoryMode "unlimited" }
        WHERE { ?d lr:hasMotorMount ?m }"""
    rover = load(EV3_ROVER)
    rover.update(update)
    assert set(check(onto, load(EV3_PATH), shapes, rover)) == {LRSH.MotorDualAnchorShape}
