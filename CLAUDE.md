# CLAUDE.md — lego-robotics-kg

## Repository Purpose
Standalone W3C Semantic Web repository for LEGO robotics sets, **SPIKE Prime (45678-1)** and **MINDSTORMS EV3 (31313-1)**:
- **OWL/RDFS Ontology** (`ontology/robotics_ontology.ttl`): Functional robotics semantics (torque transmission, ports, connectors, kinematics, and candidate robot designs).
- **ETL & Instance Graph** (`etl/build_kg.py [--kit 31313-1]` -> `data/spike_prime_45678.ttl`, `data/ev3_31313.ttl`): Kit-scoped RDF triples derived from Rebrickable CSVs.
- **Competency Queries & Visualization** (`queries/*.rq`, `viz/kg_explorer.html`, `viz/kg_explorer_ev3_31313.html`): SPARQL queries and interactive PyVis graph export (`viz/generate_explorer.py [--kit 31313-1]`). Regenerate both pages after changing the ontology or the kit data.
- **SHACL Guardrails** (`ontology/constraints.shacl.ttl`): Deterministic physical and inventory constraints validated via `pyshacl`.

## Canonical Namespaces
Always use these exact prefixes across all `.ttl`, `.rq`, and Python files:
- `@prefix lr: <https://rupam-tinkers.github.io/lego-robotics-kg/ontology#> .`
- `@prefix lrdata: <https://rupam-tinkers.github.io/lego-robotics-kg/data/45678-1#> .` (SPIKE Prime; inside another kit's file `lrdata:` is that kit, e.g. `.../data/31313-1#`. Use a different prefix such as `ev3:` when one file refers to both.)
- `@prefix lrsh: <https://rupam-tinkers.github.io/lego-robotics-kg/shapes#> .`
- `@prefix owl: <http://www.w3.org/2002/07/owl#> .`
- `@prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .`
- `@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .`
- `@prefix sh: <http://www.w3.org/ns/shacl#> .`
- `@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .`

## Directory Structure & Git Boundaries
- `data/raw/` — Local Rebrickable CSVs (`inventories.csv`, `inventory_parts.csv`, `parts.csv`, `colors.csv`, `part_mappings.csv`, `color_mappings.csv`). **Never commit raw CSVs** (keep `data/raw/*.csv` and `data/raw/*.csv.gz` in `.gitignore`).
- `data/spike_prime_45678.ttl`, `data/ev3_31313.ttl` — Generated kit instance graphs (**commit these files**; never edit them by hand).
- `ontology/` — Hand-curated OWL ontology and SHACL constraint shapes.
- `etl/` — Deterministic Python scripts (`rdflib`) transforming `data/raw/` into `data/`.
- `queries/` — Standalone `.rq` SPARQL 1.1 files.
- `viz/` — Self-contained HTML/JS graph visualizations (`pyvis`).
- `examples/` — Validated LDraw (`.ldr`) sub-assembly outputs with `0 STEP` markers.
- `tests/` — `pytest` suite verifying Turtle parsing, SPARQL competency queries, and SHACL validation.
- `.gitignore` also excludes `.DS_Store` and explicitly re-includes `!data/spike_prime_45678.ttl`.

## Raw CSV Schemas (`data/raw/`, read-only — never modify)
- `inventories.csv`: `id,version,set_num` — SPIKE Prime `45678-1` has two versions (inventory ids `34280` v1, `109612` v2).
- `inventory_parts.csv`: `inventory_id,part_num,color_id,quantity,is_spare,img_url` (~135 MB; stream it, don't load whole).
- `parts.csv`: `part_num,name,part_cat_id,part_material`
- `colors.csv`: `id,name,rgb,is_trans,num_parts,num_sets,y1,y2`
- `part_mappings.csv`: `part_num,ext_system,ext_id,is_export_id,is_import_id`
- `color_mappings.csv`: `id,ext_system,ext_id,ext_descr,is_export_id,is_import_id`
- In both mapping files `ext_system = LD` is LDraw (others: `BL` BrickLink, `BO` BrickOwl, `LE` LEGO).

## Tooling & Verification Commands
Use `uv` for Python dependency and test execution (Python 3.11+):
- Run tests: `uv run pytest`
- Validate Turtle syntax: `uv run python -c "from rdflib import Graph; g = Graph().parse('ontology/robotics_ontology.ttl', format='turtle'); print(f'Triples: {len(g)}')"`
- Never consider an ontology, ETL, or SHACL task complete until `uv run pytest` passes with zero errors.
- Validate a candidate robot design: data graph = ontology + the `data/*.ttl` file of each kit the builder has + design graph, shapes = `ontology/constraints.shacl.ttl`, via `pyshacl.validate(data, shacl_graph=shapes, advanced=True)`. `uv run python tests/test_shacl_constraints.py` prints the fixture summary table.
- Designs are `lr:RobotDesign` graphs built from `lr:PartUsage`, `lr:PortConnection`, `lr:GearMesh`, `lr:MotorMount`, and `lr:DriveWheel` (see `tests/fixtures/valid_spike_prime_rover.ttl` and `valid_ev3_rover.ttl`). Ontology changes must stay additive so existing kit triples and designs remain valid.

## Modeling Conventions
- One file and one namespace per kit. Every part links to its `:Kit` with `:inKit`. The same element in two kits is two parts with the same `:rebrickablePartNum`.
- Ports of a hub live in the ontology, not in the kit data: `:HubProfile` -> `:PortGroup` with `:portLabel`, `:acceptsDevice` and `:groupPortType`. A device fits a hub only if their port types have the same `:portProtocol` (`:LPF2` or `:RJ12`).
- Any set: `etl/build_kg.py --kit <number> [--download]` writes the git-ignored `data/set_<number>.ttl`. Electronics it does not know get their role from the name, no plug, and a warning.
- New built-in kit: add it to `KITS` in `etl/build_kg.py`, its electronics to `ELECTRONICS_CLASS`, its hub to `HUB_PROFILES`, and a row to `KITS` in `tests/test_kits.py`.
- Never write a kit's limits into `ontology/constraints.shacl.ttl`; shapes read ports from the `:HubProfile` and stock from the kit data. SHACL-SPARQL allows no `VALUES`, and every subquery must select `$this`.
- `:inventoryMode` is the builder's choice. Tools set it; they must reject candidate designs that state it, or that state hub profiles, port groups or kits.
- Model parts as **modular robotics hardware** (robotics-first schema, ontology v0.5.0). Top-level roles under `:Part`: `:ControllerHub`, `:Actuator` (`:Motor`), `:Sensor`, `:Transmission` (`:SpurGear`, `:BevelGear`, `:WormGear`, `:Rack`, `:WheelHub`), `:KinematicLink` (`:Beam`, `:Frame`, `:Panel`), `:JointConnector` (`:Pin`, `:Axle`, `:StudConnector`, `:Hinge`, `:BallJoint`), `:CableAndClip`. Finer mechanical classes nest beneath these (e.g. `:FrictionPin`/`:FrictionlessPin`/`:AxlePin` under `:Pin`, `:StraightBeam`/`:AngularBeam` under `:Beam`, `:LargeMotor`/`:MediumMotor` under `:Motor`).
- Every `:JointConnector` instance carries one or more `:connectorFamily` values from BrickNet's five canonical families: `"Stud"`, `"Pin"`, `"Axle"`, `"Hinge"`, `"Ball"`.
- `:hasLengthStuds` is set on every `:KinematicLink` (longest dimension) and on axles, racks and pins where the name gives a length; its domain stays `:Part` so axle/rack lengths are valid.
- Every OWL class and property must include `rdfs:label` and `rdfs:comment`.
- Keep LDraw identifiers (`lr:ldrawId`) as `xsd:string` filenames without `.dat` extension (e.g., `"3648"` or `"3648.dat"` normalized consistently in ETL—standardize on bare ID without `.dat`).