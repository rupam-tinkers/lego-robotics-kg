"""Build the instance graph of a LEGO kit from Rebrickable CSVs.

Reads data/raw/*.csv (or *.csv.gz) and writes the kit's file in data/.

    uv run python etl/build_kg.py                  # SPIKE Prime, data/spike_prime_45678.ttl
    uv run python etl/build_kg.py --kit 31313-1    # MINDSTORMS EV3, data/ev3_31313.ttl
"""

import argparse
import csv
import gzip
import io
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from rdflib import Graph, Literal, Namespace, URIRef
from rdflib.namespace import OWL, RDF, RDFS, XSD

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"

LR = Namespace("https://rupam-tinkers.github.io/lego-robotics-kg/ontology#")
ONTOLOGY_IRI = URIRef("https://rupam-tinkers.github.io/lego-robotics-kg/ontology")


@dataclass(frozen=True)
class Kit:
    set_num: str
    name: str
    file_name: str

    @property
    def iri(self) -> URIRef:
        return URIRef(f"https://rupam-tinkers.github.io/lego-robotics-kg/data/{self.set_num}")

    @property
    def namespace(self) -> Namespace:
        return Namespace(f"{self.iri}#")

    @property
    def path(self) -> Path:
        return ROOT / "data" / self.file_name


KITS = {kit.set_num: kit for kit in (
    Kit("45678-1", "SPIKE Prime", "spike_prime_45678.ttl"),
    Kit("31313-1", "MINDSTORMS EV3", "ev3_31313.ttl"),
)}
DEFAULT_KIT = KITS["45678-1"]

SPARE_VALUES = {"True", "true", "t", "1"}
LDRAW = "LD"

# Used only when part_mappings.csv has no LD entry for these parts.
ELECTRONICS_LDRAW_FALLBACK = {
    "45601": "45601",        # Hub, Programmable, SPIKE 6-Port (Large Hub)
    "54675": "54675c01",     # Motor, Large Angular
    "54696": "54696p01c01",  # Motor, Medium Angular
    "37308": "37308c01",     # Sensor, Color
    "37316": "37316c01",     # Sensor, Distance
    "37312": "37312c01",     # Sensor, Force
}

# Rebrickable electronics are identified by part number, not by name parsing.
ELECTRONICS_CLASS = {
    "45601": LR.ControllerHub,
    "54675": LR.LargeMotor,
    "54696": LR.MediumMotor,
    "37308": LR.ColorSensor,
    "37316": LR.DistanceSensor,
    "37312": LR.ForceSensor,
    "95646c01": LR.ControllerHub,
    "95658": LR.LargeMotor,
    "99455": LR.MediumMotor,
    "95650": LR.ColorSensor,
    "95648": LR.TouchSensor,
    "95654": LR.InfraredSensor,
}
EV3_ELECTRONICS = {"95646c01", "95658", "99455", "95650", "95648", "95654"}

# Hub part number -> (profile in the ontology, number of ports).
HUB_PROFILES = {
    "45601": (LR.SpikePrimeHubProfile, 6),
    "95646c01": (LR.EV3BrickProfile, 8),
}

# Panels whose name gives no size: longest dimension in studs, measured on the LDraw model.
PANEL_LENGTH = {
    "61070": Decimal("5.6"), "61071": Decimal("5.6"),  # Mudguards
    "64683": Decimal(7), "64391": Decimal(7),          # Fairings 3 and 4
    "64681": Decimal(11), "64393": Decimal(11),        # Fairings 5 and 6
}

# Rebrickable part_cat_id values used for classification.
CAT_TECHNIC_CONNECTORS = "12"
CAT_WHEELS_TYRES = "29"
CAT_PANELS = "40"
CAT_ELECTRONICS = "45"
CAT_AXLES = "46"
CAT_BEAMS = "51"
CAT_GEARS = "52"
CAT_PINS = "53"
CAT_BUSHES = "54"
CAT_FRAMES = "55"
# System bricks, plates, tiles, slopes, wedges and specials that couple via studs.
CAT_STUDDED = {"3", "5", "6", "9", "14", "15", "20", "21", "37", "47", "67"}

# Joint connectors that are inserted into pin holes / axle holes.
PIN_INSERTS = {LR.FrictionPin, LR.FrictionlessPin, LR.AxlePin, LR.BallJoint}
AXLE_INSERTS = {LR.Axle, LR.AxlePin}

DIMENSIONS = re.compile(r"(\d+(?:\.\d+)?) x (\d+(?:\.\d+)?)")
AXLE_LENGTH = re.compile(r"\bAxle (\d+(?:\.\d+)?)\b")
TOOTH_COUNT = re.compile(r"\bGear (\d+) Tooth\b")
STRAIGHT_BEAM = re.compile(r"\bBeam 1 x (\d+) (?:Thick|Thin)\b")
MODULE_LENGTH = re.compile(r"\b(\d+)L\b")  # e.g. "Axle Pin 3L", "Perpendicular 3L"
PRINT_SUFFIX = re.compile(r"(pr|pat|pb)\d+$")
ASSEMBLY_SUFFIX = re.compile(r"c\d+$")


@dataclass
class KitPart:
    part_num: str
    name: str
    cat_id: str
    colors: Counter = field(default_factory=Counter)  # color_id -> quantity

    @property
    def quantity(self) -> int:
        return sum(self.colors.values())

    @property
    def primary_color(self) -> str:
        # Dominant colour by quantity; ties broken by lowest numeric colour id.
        return min(self.colors, key=lambda c: (-self.colors[c], int(c)))


@dataclass
class Features:
    rdf_class: URIRef
    tooth_count: int | None = None
    length_studs: Decimal | None = None
    port_count: int | None = None
    hub_profile: URIRef | None = None
    port_types: set[URIRef] = field(default_factory=set)
    families: set[str] = field(default_factory=set)  # lr:connectorFamily values


def open_csv(raw_dir: Path, name: str) -> csv.DictReader:
    """Open data/raw/<name>.csv, or <name>.csv.gz if only the compressed copy exists."""
    plain, gz = raw_dir / f"{name}.csv", raw_dir / f"{name}.csv.gz"
    if plain.exists():
        stream = plain.open(newline="", encoding="utf-8")
    elif gz.exists():
        stream = io.TextIOWrapper(gzip.open(gz), newline="", encoding="utf-8")
    else:
        raise FileNotFoundError(f"neither {plain} nor {gz} exists")
    return csv.DictReader(stream)


def latest_inventory_id(raw_dir: Path, set_num: str) -> tuple[str, int]:
    rows = [r for r in open_csv(raw_dir, "inventories") if r["set_num"] == set_num]
    if not rows:
        raise ValueError(f"set {set_num} not found in inventories")
    best = max(rows, key=lambda r: int(r["version"]))
    return best["id"], int(best["version"])


def load_kit_parts(raw_dir: Path, inventory_id: str) -> dict[str, KitPart]:
    counts: dict[str, Counter] = defaultdict(Counter)
    for r in open_csv(raw_dir, "inventory_parts"):
        if r["inventory_id"] != inventory_id or r["is_spare"] in SPARE_VALUES:
            continue
        counts[r["part_num"]][r["color_id"]] += int(r["quantity"])

    parts = {}
    for r in open_csv(raw_dir, "parts"):
        if r["part_num"] in counts:
            parts[r["part_num"]] = KitPart(
                r["part_num"], r["name"], r["part_cat_id"], counts[r["part_num"]]
            )
    missing = counts.keys() - parts.keys()
    if missing:
        raise ValueError(f"parts missing from parts.csv: {sorted(missing)}")
    return parts


def pick_ldraw(candidates: list[dict], own_id: str) -> str:
    # Prefer Rebrickable's canonical export id, then an id equal to our own, then lowest.
    best = min(
        candidates,
        key=lambda r: (r["is_export_id"] != "True", r["ext_id"] != own_id, r["ext_id"]),
    )
    return best["ext_id"]


def load_ldraw_part_ids(raw_dir: Path, part_nums: set[str]) -> dict[str, str]:
    candidates = defaultdict(list)
    for r in open_csv(raw_dir, "part_mappings"):
        if r["ext_system"] == LDRAW and r["part_num"] in part_nums:
            candidates[r["part_num"]].append(r)
    return {p: pick_ldraw(rows, p) for p, rows in candidates.items()}


def load_colors(raw_dir: Path) -> tuple[dict[str, str], dict[str, int]]:
    names = {r["id"]: r["name"] for r in open_csv(raw_dir, "colors")}
    candidates = defaultdict(list)
    for r in open_csv(raw_dir, "color_mappings"):
        if r["ext_system"] == LDRAW:
            candidates[r["id"]].append(r)
    codes = {c: int(pick_ldraw(rows, c)) for c, rows in candidates.items()}
    return names, codes


def fallback_ldraw_id(part_num: str) -> str:
    if part_num in ELECTRONICS_LDRAW_FALLBACK:
        return ELECTRONICS_LDRAW_FALLBACK[part_num]
    return ASSEMBLY_SUFFIX.sub("", PRINT_SUFFIX.sub("", part_num))


def max_dimension(name: str) -> Decimal | None:
    m = DIMENSIONS.search(name)
    return max(Decimal(m.group(1)), Decimal(m.group(2))) if m else None


def classify(part: KitPart) -> Features:
    """Map a Rebrickable part to its most specific lr: robotics class and features."""
    f = _classify(part)
    if f.length_studs is None and (m := MODULE_LENGTH.search(part.name)):
        f.length_studs = Decimal(m.group(1))
    return f


def _classify(part: KitPart) -> Features:
    name, cat = part.name, part.cat_id

    # --- Controller, actuators, sensors, cables
    if part.part_num in ELECTRONICS_CLASS:
        cls = ELECTRONICS_CLASS[part.part_num]
        port = LR.RJ12Port if part.part_num in EV3_ELECTRONICS else LR.LPF2Port
        f = Features(cls, port_types={port, LR.PinHole})
        if cls == LR.ControllerHub:
            f.hub_profile, f.port_count = HUB_PROFILES[part.part_num]
        elif cls in (LR.LargeMotor, LR.MediumMotor):
            f.port_types.add(LR.AxleHole)  # output shaft
        return f

    if cat == CAT_ELECTRONICS and "Cable" in name:
        return Features(LR.CableAndClip)
    if "Wire Clip" in name:
        return Features(LR.CableAndClip, port_types={LR.AxleHole})

    # --- Transmission
    if cat == CAT_GEARS:
        if m := TOOTH_COUNT.search(name):
            cls = LR.WormGear if "Worm" in name else (
                LR.BevelGear if "Bevel" in name else LR.SpurGear
            )
            return Features(cls, tooth_count=int(m.group(1)), port_types={LR.AxleHole})
        if "Rack" in name:
            return Features(
                LR.Rack, length_studs=max_dimension(name), port_types={LR.PinHole, LR.AxleHole}
            )
        if "Worm Gear" in name:  # single start, but the name gives no tooth count
            return Features(LR.WormGear, tooth_count=1, port_types={LR.AxleHole})
        return Features(LR.Transmission, port_types={LR.AxleHole})
    if cat == CAT_WHEELS_TYRES:
        if name.startswith(("Tyre", "Technic Wedge Belt Wheel Tire", "Technic Tread")):
            return Features(LR.Transmission)  # tyre or tread without its hub
        return Features(LR.WheelHub, port_types={LR.AxleHole})
    if "Rubber Belt" in name:
        return Features(LR.Transmission)

    # --- Joint connectors
    if cat == CAT_AXLES and (m := AXLE_LENGTH.search(name)):
        return Features(LR.Axle, length_studs=Decimal(m.group(1)), families={"Axle"})
    if cat == CAT_PINS:
        if "Towball" in name:
            return Features(LR.BallJoint, families={"Pin", "Ball"})
        if "Axle Pin" in name:
            return Features(LR.AxlePin, families={"Pin", "Axle"})
        if "without Friction" in name or "Friction" not in name:
            return Features(LR.FrictionlessPin, families={"Pin"})
        return Features(LR.FrictionPin, families={"Pin"})
    if "Hinge" in name:
        return Features(LR.Hinge, families={"Hinge"})
    if cat == CAT_BUSHES and "Bush" in name:
        return Features(LR.JointConnector, port_types={LR.AxleHole}, families={"Axle"})
    if cat == CAT_TECHNIC_CONNECTORS:
        # Couplers (angled axle/pin connectors, pin hubs) stay generic joint
        # connectors; connectorFamily and port types carry their interfaces.
        f = Features(LR.JointConnector)
        if "Pin" in name:
            f.families.add("Pin")
            f.port_types.add(LR.PinHole)
        if "Axle" in name:
            f.families.add("Axle")
            f.port_types.add(LR.AxleHole)
        return f
    if name.startswith("Technic Plate"):
        return Features(
            LR.StudConnector, port_types={LR.Stud, LR.PinHole}, families={"Stud", "Pin"}
        )
    if cat in CAT_STUDDED and ("Jumper" in name or "Axle Hole" in name):
        f = Features(LR.StudConnector, port_types={LR.Stud}, families={"Stud"})
        if "Axle Hole" in name:
            f.port_types.add(LR.AxleHole)
            f.families.add("Axle")
        return f

    # --- Kinematic links
    if cat == CAT_FRAMES:
        return Features(LR.Frame, length_studs=max_dimension(name), port_types={LR.PinHole})
    if "Beam" in name or "Technic Link" in name:
        ports = {LR.PinHole}
        if "Axle Hole" in name:
            ports.add(LR.AxleHole)
        if m := STRAIGHT_BEAM.search(name):
            return Features(
                LR.StraightBeam,
                length_studs=Decimal(m.group(1)),
                port_count=int(m.group(1)),
                port_types=ports,
            )
        straight = "Technic Link 1 x" in name
        return Features(
            LR.StraightBeam if straight else LR.AngularBeam,
            length_studs=max_dimension(name),
            port_types=ports,
        )
    if cat == CAT_PANELS:
        length = PANEL_LENGTH.get(part.part_num) or max_dimension(name)
        return Features(LR.Panel, length_studs=length, port_types={LR.PinHole})

    # --- Everything else (System bodywork, storage, battery, ...)
    f = Features(LR.Part)
    if cat in CAT_STUDDED:
        f.port_types.add(LR.Stud)
    if "Axle Hole" in name:
        f.port_types.add(LR.AxleHole)
    return f


def part_iri(kit: Kit, part_num: str) -> URIRef:
    return kit.namespace[f"part_{re.sub(r'[^A-Za-z0-9_]', '_', part_num)}"]


def build_graph(raw_dir: Path, kit: Kit = DEFAULT_KIT) -> tuple[Graph, dict]:
    inventory_id, version = latest_inventory_id(raw_dir, kit.set_num)
    parts = load_kit_parts(raw_dir, inventory_id)
    ldraw_ids = load_ldraw_part_ids(raw_dir, set(parts))
    color_names, color_codes = load_colors(raw_dir)

    g = Graph()
    g.bind("lr", LR)
    g.bind("lrdata", kit.namespace)
    g.bind("owl", OWL)
    g.bind("xsd", XSD)

    g.add((kit.iri, RDF.type, OWL.Ontology))
    g.add((kit.iri, OWL.imports, ONTOLOGY_IRI))
    g.add((kit.iri, RDFS.label, Literal(f"LEGO {kit.name} {kit.set_num} kit graph", lang="en")))
    g.add((kit.iri, RDFS.comment, Literal(
        f"Generated by etl/build_kg.py from Rebrickable inventory {inventory_id} "
        f"(set {kit.set_num}, version {version}), spare parts excluded.",
        lang="en",
    )))

    kit_node = kit.namespace.kit
    g.add((kit_node, RDF.type, LR.Kit))
    g.add((kit_node, RDFS.label, Literal(f"LEGO {kit.name} {kit.set_num}", lang="en")))
    g.add((kit_node, LR.setNumber, Literal(kit.set_num, datatype=XSD.string)))

    classes: dict[str, URIRef] = {}
    ldraw_fallbacks = []
    for part in parts.values():
        s = part_iri(kit, part.part_num)
        f = classify(part)
        classes[part.part_num] = f.rdf_class

        if part.part_num in ldraw_ids:
            ldraw = ldraw_ids[part.part_num]
        else:
            ldraw = fallback_ldraw_id(part.part_num)
            ldraw_fallbacks.append(part.part_num)

        primary = part.primary_color
        g.add((s, RDF.type, f.rdf_class))
        g.add((s, RDFS.label, Literal(part.name)))
        g.add((s, LR.rebrickablePartNum, Literal(part.part_num, datatype=XSD.string)))
        g.add((s, LR.partName, Literal(part.name, datatype=XSD.string)))
        g.add((s, LR.ldrawId, Literal(ldraw.removesuffix(".dat"), datatype=XSD.string)))
        g.add((s, LR.inKitQuantity, Literal(part.quantity, datatype=XSD.integer)))
        g.add((s, LR.inKit, kit_node))
        g.add((s, LR.colorName, Literal(color_names[primary], datatype=XSD.string)))
        if primary in color_codes:
            g.add((s, LR.ldrawColorCode, Literal(color_codes[primary], datatype=XSD.integer)))
        if len(part.colors) > 1:
            breakdown = ", ".join(
                f"{color_names[c]} x{q}"
                for c, q in sorted(part.colors.items(), key=lambda cq: (-cq[1], color_names[cq[0]]))
            )
            g.add((s, RDFS.comment, Literal(
                f"Kit colours (primary first): {breakdown}", lang="en"
            )))

        if f.tooth_count is not None:
            g.add((s, LR.hasToothCount, Literal(f.tooth_count, datatype=XSD.integer)))
        if f.length_studs is not None:
            g.add((s, LR.hasLengthStuds, Literal(f.length_studs, datatype=XSD.decimal)))
        if f.port_count is not None:
            g.add((s, LR.portCount, Literal(f.port_count, datatype=XSD.integer)))
        if f.hub_profile is not None:
            g.add((s, LR.hasHubProfile, f.hub_profile))
        for port in f.port_types:
            g.add((s, LR.hasPortType, port))

        for family in sorted(f.families):
            g.add((s, LR.connectorFamily, Literal(family, datatype=XSD.string)))

        if f.rdf_class in PIN_INSERTS:
            g.add((LR.PinHole, LR.acceptsConnector, s))
        if f.rdf_class in AXLE_INSERTS:
            g.add((LR.AxleHole, LR.acceptsConnector, s))

    stats = {
        "inventory_id": inventory_id,
        "version": version,
        "triples": len(g),
        "unique_parts": len(parts),
        "pieces": sum(p.quantity for p in parts.values()),
        "class_counts": Counter(c.fragment for c in classes.values()),
        "generic": sorted((p, parts[p].name) for p, c in classes.items() if c == LR.Part),
        "ldraw_fallbacks": sorted(ldraw_fallbacks),
    }
    return g, stats


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--kit", choices=KITS, default=DEFAULT_KIT.set_num, help="set number (default: %(default)s)")
    parser.add_argument("--raw-dir", type=Path, default=RAW_DIR)
    parser.add_argument("--out", type=Path, help="default: the kit's file in data/")
    args = parser.parse_args()
    kit = KITS[args.kit]
    out = args.out or kit.path

    g, stats = build_graph(args.raw_dir, kit)
    # rdflib's Turtle serializer orders subjects and predicates, so output is stable.
    out.write_text(g.serialize(format="turtle"), encoding="utf-8")

    print(f"Wrote {out.relative_to(ROOT) if out.is_relative_to(ROOT) else out}")
    print(f"  inventory     {stats['inventory_id']} (set {kit.set_num} v{stats['version']})")
    print(f"  triples       {stats['triples']}")
    print(f"  unique parts  {stats['unique_parts']}")
    print(f"  total pieces  {stats['pieces']}")
    print("  classes       " + ", ".join(f"{c}={n}" for c, n in sorted(stats["class_counts"].items())))
    print(f"  ldrawId fallbacks ({len(stats['ldraw_fallbacks'])}): {', '.join(stats['ldraw_fallbacks'])}")
    print(f"  generic lr:Part ({len(stats['generic'])}):")
    for part_num, name in stats["generic"]:
        print(f"    {part_num:14} {name}")


if __name__ == "__main__":
    main()
