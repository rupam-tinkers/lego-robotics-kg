# lego-robotics-kg

A W3C RDF/OWL Knowledge Graph and SHACL constraint library that models LEGO Technic robotics sets, SPIKE Prime (`45678-1`) and MINDSTORMS EV3 (`31313-1`), as modular robotics hardware—kinematic links, joint connectors, transmissions, actuators, sensors, and controller hubs.

Rather than treating LEGO elements as purely decorative bricks, this repository captures **functional robotics semantics** (gear tooth counts, center-to-center mesh distances, connector families, hub ports, and kit inventory caps) so downstream AI agents and MCP servers can ground robot designs in deterministic physics and real part availability.

> **Live Showcase & Build Logs:** [rupam-tinkers.github.io/lego-robotics-ai](https://rupam-tinkers.github.io/lego-robotics-ai/)

---

## Repository Structure

```text
lego-robotics-kg/
├── ontology/
│   ├── robotics_ontology.ttl     # OWL/RDFS schema for robotics hardware & candidate builds
│   └── constraints.shacl.ttl     # 8 W3C SHACL-SPARQL physical & inventory validation shapes
├── data/
│   ├── ev3_31313.ttl            # Generated RDF instance graph: 101 unique parts (601 pieces)
│   ├── raw/                      # Unmodified Rebrickable CSV exports (gitignored / user-supplied)
│   └── spike_prime_45678.ttl     # Generated RDF instance graph: 94 unique parts (524 pieces)
├── etl/
│   └── build_kg.py               # Deterministic rdflib ETL transforming Rebrickable CSVs of any set to Turtle
├── queries/
│   └── *.rq                      # Competency SPARQL queries (gear ratios, beams, hub ports)
├── viz/
│   ├── generate_explorer.py      # Draws the explorer of any set in data/ (--kit 31313-1)
│   ├── kg_explorer.html          # Self-contained interactive PyVis Knowledge Graph explorer: SPIKE Prime
│   └── kg_explorer_ev3_31313.html # The same for MINDSTORMS EV3
├── docs/
│   ├── physical_audit_ev3_rover.md # The same for the EV3 rover, with its cable routes
│   └── physical_audit_v3.md      # What happened when the v3 rover was built with real bricks
├── examples/
│   ├── generate_gearbox.py       # SPARQL-grounded generator for a 3:1 reduction gearbox
│   └── 3to1_gearbox.ldr          # LDraw model with 0 STEP markers for BrickLink Studio
├── tests/
│   ├── test_any_set.py           # Adding a set by its number, with small made-up Rebrickable files
│   ├── test_hub_rules.py         # Hub ports, plugs and unlimited mode across kits
│   ├── test_kits.py              # Every kit file against the ontology, hub ports and piece counts
│   └── test_shacl_constraints.py # pytest + pySHACL positive and negative validation suite
└── CLAUDE.md                     # Agent workspace conventions and schema guardrails
```

---

## Ontology Overview (`ontology/robotics_ontology.ttl`)

The OWL/RDFS ontology separates **physical kit inventory** from **candidate robot assemblies** so designs can be validated non-destructively against any kit box.

### Hardware & Assembly Classes

| Category | Classes | Robotics Role |
| :--- | :--- | :--- |
| **Kinematic Links** | `:KinematicLink` (`:Beam`, `:Frame`, `:Panel`) | Rigid structural members spanning mounting holes (`20 LDU = 1 stud`) |
| **Joint Connectors** | `:JointConnector` (`:Pin`, `:Axle`, `:StudConnector`, `:Hinge`, `:BallJoint`) | Mechanical interfaces typed by BrickNet's 5 canonical connector families |
| **Transmissions** | `:Transmission` (`:SpurGear`, `:BevelGear`, `:WormGear`, `:Rack`, `:WheelHub`) | Torque and rotational motion transfer elements |
| **Actuators & Sensors** | `:Actuator` (`:Motor`), `:Sensor`, `:ControllerHub` | Powered devices and the hub they plug into |
| **Kits & Hub Ports** | `:Kit`, `:HubProfile`, `:PortGroup`, `:ElectricalProtocol` | Which set a part comes from, which ports a hub has, and which plugs fit |
| **Candidate Designs** | `:RobotDesign`, `:PartUsage`, `:PortConnection`, `:GearMesh`, `:MotorMount`, `:DriveWheel` | Graph representation of a proposed robot build for SHACL validation |

### Core Properties

* `:ldrawId` (`xsd:string`) — Canonical LDraw part filename (e.g., `32270.dat`)
* `:inKitQuantity` (`xsd:integer`) — Available part count inside its kit (`:inKit`)
* `:connectorFamily` (`xsd:string`) — Constrained to `"Stud"`, `"Pin"`, `"Axle"`, `"Hinge"`, or `"Ball"`
* `:inventoryMode` (`xsd:string`) — `"limited"` (the default) or `"unlimited"`, set on a design by the tool that validates it
* `:hasToothCount` (`xsd:integer`) — Gear tooth count used for ratio and center-distance calculations
* `:hasLengthStuds` (`xsd:decimal`) — Nominal span of structural links in studs
* `:hasPortType` (`xsd:string`) — Electrical/mechanical interface type (e.g., `"LPF2"`)

### Hubs and Plugs

| Hub | Ports | Accept | Protocol |
| :--- | :--- | :--- | :--- |
| SPIKE Prime Large Hub | A to F | a motor or a sensor | `:LPF2` |
| EV3 Brick | A to D | motors only | `:RJ12` |
| EV3 Brick | 1 to 4 | sensors only | `:RJ12` |

A motor or sensor works on a hub only if both use the same protocol, so an EV3 motor needs an EV3 Brick and a SPIKE motor needs a SPIKE hub. A robot may carry both hubs. Beams, pins, axles and gears of the two sets can be mixed freely.

---

## SHACL Validation Shapes (`ontology/constraints.shacl.ttl`)

`ontology/constraints.shacl.ttl` defines 8 deterministic `sh:NodeShape` rules targeting `:RobotDesign` graphs (validated via `pyshacl` with `advanced=True`):

1. **`InventoryCapShape`** — Sums `:usedQuantity` per `:usesPart` and rejects designs exceeding `:inKitQuantity` or referencing parts outside the kits. With `:inventoryMode "unlimited"` the quantities are not limited, but unknown parts are still rejected.
2. **`HubPortBudgetShape`** — Ensures the `:Motor` and `:Sensor` usages fit the ports of the hub in the design, read from its `:HubProfile`: 6 devices of any kind on SPIKE Prime, 4 motors and 4 sensors on EV3. A design without a hub is checked against the hubs of the loaded kits.
3. **`ProtocolCompatibilityShape`** — Requires a hub with the same plug for every motor and sensor (e.g., blocking an EV3 motor on a SPIKE hub).
4. **`ConnectorCompatibilityShape`** — Verifies `:connectorFamily` matches `:targetSocketFamily` on every `:PortConnection` (e.g., blocking a friction pin from an axle-only socket).
5. **`GearMeshDistanceShape`** — Checks that meshing spur gears satisfy `((T_driver + T_driven) / 16.0) * 20.0` LDU center-to-center spacing within `0.1` LDU.
6. **`MotorDualAnchorShape`** — Requires every `:Motor` usage to declare a `:MotorMount` with `:anchorCount >= 2` so motor torque does not twist a single-pin joint free.
7. **`SymmetricDriveWheelShape`** — Enforces matching `:wheelPart` URIs and `:effectiveGearRatio` values across `"left"` and `"right"` `:DriveWheel` entries.
8. **`UsageQuantityShape`** — Requires every `:usedQuantity` to be a whole number of 1 or more, so a negative count cannot cancel real parts.

To validate a design, load the ontology, the `data/*.ttl` file of each kit the builder has, and the design into one graph.

---

## Quickstart

### 1. Prerequisites
* **Python 3.11+** and [`uv`](https://docs.astral.sh/uv/)
* *(Optional)* [BrickLink Studio](https://www.bricklink.com/v3/studio/download.page) to inspect `.ldr` outputs and export PDF building instructions

### 2. Clone & Install Dependencies

```bash
git clone https://github.com/rupam-tinkers/lego-robotics-kg.git
cd lego-robotics-kg
uv sync
```

### 3. Build the RDF Knowledge Graph (Optional — Prebuilt `.ttl` Included)
`data/spike_prime_45678.ttl` and `data/ev3_31313.ttl` are already checked into the repository. To regenerate them from scratch:

1. Download `parts.csv`, `colors.csv`, `inventories.csv`, and `inventory_parts.csv` from [Rebrickable Downloads](https://rebrickable.com/downloads/) into `data/raw/`. The script also reads `part_mappings.csv` and `color_mappings.csv` for the LDraw ids.
2. Run the ETL pipeline:

```bash
uv run python etl/build_kg.py                  # SPIKE Prime
uv run python etl/build_kg.py --kit 31313-1    # MINDSTORMS EV3
```

**Add any other LEGO set** by the number on its box:

```bash
uv run python etl/build_kg.py --kit 45544 --download
```

This downloads the Rebrickable files you do not have yet (about 20 MB) and writes `data/set_45544_1.ttl`, which stays on your computer. The [MCP server](https://github.com/rupam-tinkers/lego-kg-mcp) finds it at its next start. Read the `WARNINGS` it prints: they name hubs, motors and sensors with unknown ports or plugs, without a 3D model, or without a collision shape. The port rules cannot fully check designs that use those.

### 4. Run SHACL & SPARQL Verification Tests

```bash
uv run pytest
```

### 5. Generate a Grounded 3:1 Gearbox (`.ldr`)
Run the SPARQL-backed gearbox generator, which queries `data/spike_prime_45678.ttl` for compatible gears, axles, and beams and writes `examples/3to1_gearbox.ldr`:

```bash
uv run python examples/generate_gearbox.py
```

Open `examples/3to1_gearbox.ldr` in BrickLink Studio to inspect the assembly and step-by-step instructions, or open `viz/kg_explorer.html` (SPIKE Prime) or `viz/kg_explorer_ev3_31313.html` (EV3) in any browser to explore the graph interactively. For a set you added, draw its graph with `uv run python viz/generate_explorer.py --kit <number>`.

---

## Example Competency Query (`SPARQL`)

Find all spur/bevel gear pairs in SPIKE Prime (`45678-1`) that produce at least a `2:1` torque reduction and align on integer stud (`20 LDU`) hole spacing:

```sparql
PREFIX : <http://rupam-tinkers.github.io/lego-robotics-kg/ontology#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>

SELECT ?driverLabel ?drivenLabel ?ratio ?centerDistanceLDU
WHERE {
  ?driver a/rdfs:subClassOf* :Transmission ;
          rdfs:label ?driverLabel ;
          :hasToothCount ?t1 .
  ?driven a/rdfs:subClassOf* :Transmission ;
          rdfs:label ?drivenLabel ;
          :hasToothCount ?t2 .
  FILTER(?t2 >= 2 * ?t1)
  BIND(xsd:decimal(?t2) / xsd:decimal(?t1) AS ?ratio)
  BIND(((?t1 + ?t2) / 16.0) * 20.0 AS ?centerDistanceLDU)
  FILTER(FLOOR(?centerDistanceLDU / 20.0) = (?centerDistanceLDU / 20.0))
}
ORDER BY DESC(?ratio)
```

---

## Related Repositories

* [`rupam-tinkers/lego-kg-mcp`](https://github.com/rupam-tinkers/lego-kg-mcp) — Standalone `FastMCP` server exposing SPARQL queries, `pySHACL` validation, and inventory tracking to coding agents
* [`rupam-tinkers/lego-subassemblies-ldr`](https://github.com/rupam-tinkers/lego-subassemblies-ldr) — Reusable LEGO robotics sub-assemblies in LDraw (`.ldr`) format
* [`rupam-tinkers/lego-robotics-ai`](https://github.com/rupam-tinkers/lego-robotics-ai) — GitHub Pages showcase, interactive visualizations, and build logs