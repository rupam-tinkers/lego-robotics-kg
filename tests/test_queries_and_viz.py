import json
import re
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest
from rdflib import Graph
from rdflib.plugins.sparql import prepareQuery

from test_ontology import LR, ONTOLOGY_PATH

ROOT = Path(__file__).resolve().parents[1]
QUERY_DIR = ROOT / "queries"
KG_PATH = ROOT / "data" / "spike_prime_45678.ttl"
EXPLORER = ROOT / "viz" / "generate_explorer.py"

QUERY_NAMES = ["01_gear_ratios", "02_motors_and_sensors", "03_structural_beams_and_axles"]


@pytest.fixture(scope="module")
def merged() -> Graph:
    g = Graph()
    g.parse(ONTOLOGY_PATH, format="turtle")
    g.parse(KG_PATH, format="turtle")
    return g


def run(g: Graph, name: str) -> list[dict]:
    result = g.query((QUERY_DIR / f"{name}.rq").read_text(encoding="utf-8"))
    variables = [str(v) for v in result.vars]
    return [{v: (row[v].toPython() if row[v] is not None else None) for v in variables}
            for row in result]


def test_all_query_files_present():
    assert sorted(p.stem for p in QUERY_DIR.glob("*.rq")) == QUERY_NAMES


@pytest.mark.parametrize("name", QUERY_NAMES)
def test_query_parses_and_executes(merged, name):
    prepareQuery((QUERY_DIR / f"{name}.rq").read_text(encoding="utf-8"))  # syntax only
    assert run(merged, name), f"{name} returned no rows"


@pytest.mark.parametrize("name", QUERY_NAMES)
def test_query_is_standalone(name):
    # Each file must declare its own prefixes; nothing may rely on initNs.
    text = (QUERY_DIR / f"{name}.rq").read_text(encoding="utf-8")
    assert re.search(rf"^PREFIX\s+lr:\s*<{re.escape(str(LR))}>", text, re.M)


def test_gear_ratios_over_two_to_one(merged):
    rows = run(merged, "01_gear_ratios")
    assert {"driverName", "driverLdrawId", "driverTeeth", "drivenName", "drivenLdrawId",
            "drivenTeeth", "ratio", "driverQty", "drivenQty"} == set(rows[0])
    for r in rows:
        assert r["ratio"] > 2
        assert r["ratio"] == Decimal(r["drivenTeeth"]) / Decimal(r["driverTeeth"])
        assert r["driverLdrawId"] != r["drivenLdrawId"]
    assert any(r["driverTeeth"] == 12 and r["drivenTeeth"] == 36 and r["ratio"] == 3 for r in rows)
    ratios = [r["ratio"] for r in rows]
    assert ratios == sorted(ratios, reverse=True)


def test_gear_ratios_exclude_worm_gears_and_small_ratios(merged):
    rows = run(merged, "01_gear_ratios")
    pairs = {(r["driverTeeth"], r["drivenTeeth"]) for r in rows}
    assert (36, 12) not in pairs and (20, 36) not in pairs  # 0.33 and 1.8
    assert pairs == {(12, 36), (12, 28)}


def test_motors_and_sensors(merged):
    rows = run(merged, "02_motors_and_sensors")
    by_type = {r["type"].rsplit("#", 1)[1]: r for r in rows}
    assert {t: r["quantity"] for t, r in by_type.items()} == {
        "ControllerHub": 1, "LargeMotor": 1, "MediumMotor": 2,
        "ColorSensor": 1, "DistanceSensor": 1, "ForceSensor": 1,
    }
    assert len(rows) == 6
    assert by_type["ControllerHub"]["portCount"] == 6
    assert all(r["portCount"] is None for t, r in by_type.items() if t != "ControllerHub")
    assert all("LPF2 Port" in r["portTypes"] for r in rows)
    assert "Axle Hole" in by_type["LargeMotor"]["portTypes"]
    assert all(r["ldrawId"] and r["partName"] for r in rows)


def test_structural_beams_and_axles_sorted_by_length(merged):
    rows = run(merged, "03_structural_beams_and_axles")
    types = {r["type"].rsplit("#", 1)[1] for r in rows}
    assert types == {"StraightBeam", "AngularBeam", "Frame", "Panel", "Axle"}

    lengths = [r["lengthStuds"] for r in rows]
    bound = [x for x in lengths if x is not None]
    assert bound and bound == sorted(bound, reverse=True)
    assert lengths[: len(bound)] == bound, "parts without a length must sort last"
    assert len(bound) == len(rows), "every kinematic link and axle has a length"
    assert rows[0]["partName"] == "Technic Base Frame 11 x 19" and bound[0] == 19

    for length, group in ((length, [r for r in rows if r["lengthStuds"] == length])
                          for length in set(bound)):
        names = [r["partName"] for r in group]
        assert names == sorted(names), f"ties at {length} studs not ordered by name"


@pytest.fixture(scope="module")
def explorer_output(tmp_path_factory):
    out = tmp_path_factory.mktemp("viz_out")
    proc = subprocess.run(
        [sys.executable, str(EXPLORER), "--out-dir", str(out)],
        capture_output=True, text=True, cwd=out,  # must not depend on the working directory
    )
    return out, proc


def test_explorer_runs_cleanly(explorer_output):
    _, proc = explorer_output
    assert proc.returncode == 0, proc.stderr
    assert "Traceback" not in proc.stderr
    for name in QUERY_NAMES:
        assert f"{name}.rq" in proc.stdout
    assert "Queries: 3 run, 0 failed" in proc.stdout
    assert "Instance counts per robotics class" in proc.stdout


def test_explorer_writes_query_results_json(explorer_output, merged):
    out, _ = explorer_output
    data = json.loads((out / "query_results.json").read_text(encoding="utf-8"))
    assert set(data["queries"]) == set(QUERY_NAMES)
    for name, result in data["queries"].items():
        assert result["row_count"] == len(result["rows"]) == len(run(merged, name))
        assert result["file"] == f"queries/{name}.rq"
        assert set(result["rows"][0]) == set(result["variables"])
    counts = {c["class"]: c for c in data["meta"]["class_counts"]}
    assert counts["lr:Part"]["total"] == 94 and counts["lr:Part"]["pieces"] == 524
    for cls in ("lr:ControllerHub", "lr:Actuator", "lr:Sensor", "lr:Transmission",
                "lr:KinematicLink", "lr:JointConnector"):
        assert counts[cls]["depth"] == 1 and counts[cls]["total"] > 0
    top = data["queries"]["01_gear_ratios"]["rows"][0]
    assert top["ratio"] == 3.0 and top["driverTeeth"] == 12 and top["drivenTeeth"] == 36


def test_explorer_writes_self_contained_html(explorer_output):
    out, _ = explorer_output
    page = (out / "kg_explorer.html").read_text(encoding="utf-8")
    assert 'id="mynetwork"' in page
    assert '<script src="' not in page and '<link href="' not in page  # libraries are inlined
    assert page.count('"shape": "dot"') == 94          # every kit part
    assert page.count('"shape": "diamond"') == 4       # every port type
    for node_id in ("lr:SpurGear", "lr:PortType", "lrdata:part_32270", "lrdata:part_45601"):
        assert f'"id": "{node_id}"' in page
    for group in ("Controller Hub", "Actuators", "Sensors", "Transmission",
                  "Kinematic Links", "Joint Connectors"):
        assert group in page
    assert "LDraw ID" in page and "Teeth" in page and "Length" in page  # tooltip fields


def test_explorer_draws_another_kit(tmp_path):
    proc = subprocess.run([sys.executable, str(EXPLORER), "--kit", "31313", "--out-dir", str(tmp_path)],
                          capture_output=True, text=True, cwd=tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert [path.name for path in tmp_path.iterdir()] == ["kg_explorer_ev3_31313.html"]
    page = (tmp_path / "kg_explorer_ev3_31313.html").read_text(encoding="utf-8")
    assert "LEGO MINDSTORMS EV3 31313-1 Knowledge Graph" in page and "SPIKE Prime 45678-1" not in page
    assert page.count('"shape": "dot"') == 101         # every kit part
    for node_id in ("lrdata:part_95658", "lrdata:part_32270", "lr:SpurGear"):
        assert f'"id": "{node_id}"' in page


def test_explorer_names_the_missing_kit(tmp_path):
    proc = subprocess.run([sys.executable, str(EXPLORER), "--kit", "1-1", "--out-dir", str(tmp_path)],
                          capture_output=True, text=True, cwd=tmp_path)
    assert proc.returncode != 0 and "No data for set 1-1" in proc.stderr
    assert not list(tmp_path.iterdir())
