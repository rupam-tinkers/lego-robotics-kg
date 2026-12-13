import importlib.util
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest
from rdflib import Graph, Literal
from rdflib.namespace import RDF, RDFS, XSD

from test_ontology import LR, ONTOLOGY_PATH

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "examples" / "generate_gearbox.py"
KG_PATH = ROOT / "data" / "spike_prime_45678.ttl"


def load_script():
    spec = importlib.util.spec_from_file_location("generate_gearbox", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def gearbox():
    return load_script()


@pytest.fixture(scope="module")
def merged() -> Graph:
    return Graph().parse(ONTOLOGY_PATH, format="turtle").parse(KG_PATH, format="turtle")


@pytest.fixture(scope="module")
def generated(tmp_path_factory):
    out = tmp_path_factory.mktemp("gearbox") / "3to1_gearbox.ldr"
    proc = subprocess.run([sys.executable, str(SCRIPT), "--out", str(out)],
                          capture_output=True, text=True, cwd=out.parent)
    assert proc.returncode == 0, proc.stderr
    return out.read_text(encoding="utf-8"), proc.stdout


def type1_rows(text: str) -> list[list[str]]:
    return [line.split() for line in text.splitlines() if line.startswith("1 ")]


def test_runs_and_reports(generated):
    _, stdout = generated
    assert "LDraw syntax OK" in stdout
    assert "= 3:1" in stdout and "60 LDU" in stdout


def test_committed_model_is_current(generated):
    text, _ = generated
    assert (ROOT / "examples" / "3to1_gearbox.ldr").read_text(encoding="utf-8") == text


def test_headers_and_steps(generated):
    text, _ = generated
    lines = text.splitlines()
    assert lines[1:4] == ["0 Name: 3to1_gearbox.ldr", "0 Author: rupam-tinkers",
                          "0 !LDRAW_ORG Unofficial_Model"]
    assert lines.count("0 STEP") == 2


def test_parts_exist_in_kit_with_enough_quantity(generated, merged):
    text, _ = generated
    used = Counter((row[14], int(row[1])) for row in type1_rows(text))
    for (dat, color), n in used.items():
        ldraw = Literal(dat.removesuffix(".dat"), datatype=XSD.string)
        parts = list(merged.subjects(LR.ldrawId, ldraw))
        assert len(parts) == 1, f"{dat} not a unique kit part"
        part = parts[0]
        assert merged.value(part, LR.ldrawColorCode).toPython() == color, f"{dat} not in kit colour"
        assert n <= merged.value(part, LR.inKitQuantity).toPython(), f"{dat} over kit quantity"


def test_part_roles_match_robotics_classes(generated, merged, gearbox):
    sel = gearbox.select_parts(merged)
    parts = sel["parts"]

    def classes(uri):
        return {c for t in merged.objects(uri, RDF.type) for c in merged.transitive_objects(t, RDFS.subClassOf)}

    assert LR.Transmission in classes(parts["driver"].uri) and LR.Gear in classes(parts["driver"].uri)
    assert LR.Transmission in classes(parts["driven"].uri)
    assert LR.KinematicLink in classes(parts["beam"].uri)
    for role in ("axle", "bush"):
        assert LR.JointConnector in classes(parts[role].uri)
        assert Literal("Axle", datatype=XSD.string) in set(merged.objects(parts[role].uri, LR.connectorFamily))
    assert sel["driven_teeth"] == 3 * sel["driver_teeth"]


def test_geometry_shafts_in_beam_holes_and_gears_coplanar(generated):
    text, _ = generated
    rows = type1_rows(text)
    beam = [r for r in rows if r[14] == "32524.dat"]
    axles = [r for r in rows if r[14] == "3705.dat"]
    gears = {r[14]: r for r in rows if r[14] in ("32270.dat", "32498.dat")}
    assert len(beam) == 1 and len(axles) == 2 and len(gears) == 2

    axle_z = sorted(float(r[4]) for r in axles)
    assert axle_z[1] - axle_z[0] == 60                      # (12 + 36) / 16 studs
    assert all(z % 20 == 0 and abs(z) <= 60 for z in axle_z)  # on the 7-hole beam's hole centres
    assert all(float(r[2]) == 0 for r in axles)              # in line along the beam
    assert {float(g[3]) for g in gears.values()} == {-20.0}  # gears in one plane, on top of the beam
    for g in gears.values():
        assert float(g[4]) in axle_z                          # each gear on a shaft


def test_validator_rejects_bad_lines(gearbox, generated):
    text, _ = generated
    with pytest.raises(AssertionError, match="15 fields"):
        gearbox.validate_ldr(text + "1 0 0 0 0 1 0 0 0 1 0 0 0 3705.dat\n")
    with pytest.raises(AssertionError, match="determinant"):
        gearbox.validate_ldr(text + "1 0 0 0 0 2 0 0 0 1 0 0 0 1 3705.dat\n")
    with pytest.raises(AssertionError, match=r"\.dat"):
        gearbox.validate_ldr(text + "1 0 0 0 0 1 0 0 0 1 0 0 0 1 3705\n")
