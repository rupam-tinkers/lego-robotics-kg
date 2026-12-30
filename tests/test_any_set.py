"""Adding a set by its number (etl/build_kg.py --kit), with small made-up Rebrickable files."""

import subprocess
import sys
from pathlib import Path

import pytest
from rdflib import Graph, Literal, URIRef
from rdflib.namespace import RDF, RDFS

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "etl"))
import build_kg  # noqa: E402
from test_ontology import LR, ONTOLOGY_PATH, domain_range_violations  # noqa: E402

FILES = {
    "inventories": "id,version,set_num\n1,1,777-1\n2,2,777-1\n3,1,888-1\n",
    "inventory_parts": ("inventory_id,part_num,color_id,quantity,is_spare,img_url\n1,32278,0,99,False,\n"
                        "2,32278,0,4,False,\n2,32278,4,2,False,\n2,32278,0,1,True,\n2,54696,0,1,False,\n"
                        "2,m1,0,2,False,\n2,s1,0,1,False,\n2,h1,0,1,False,\n2,l1,0,1,False,\n2,b1,0,1,False,\n"),
    "parts": ("part_num,name,part_cat_id,part_material\n32278,Technic Beam 1 x 15 Thick,51,Plastic\n"
              "54696,\"Motor, Medium Servo SPIKE\",45,Plastic\nm1,\"Motor, New\",45,Plastic\n"
              "s1,\"Sensor, New\",45,Plastic\nh1,\"Hub, New\",45,Plastic\nl1,\"Light, New\",45,Plastic\n"
              "b1,\"Battery Pack, New\",45,Plastic\n"),
    "colors": "id,name,rgb,is_trans,num_parts,num_sets,y1,y2\n0,Black,000000,False,1,1,1,1\n4,Red,FF0000,False,1,1,1,1\n",
    "part_mappings": "part_num,ext_system,ext_id,is_export_id,is_import_id\n",
    "color_mappings": "id,ext_system,ext_id,ext_descr,is_export_id,is_import_id\n0,LD,0,Black,True,True\n4,LD,4,Red,True,True\n",
    "sets": "set_num,name,year,theme_id,num_parts,img_url\n777-1,Test Robot,2026,1,12,\n",
}


@pytest.fixture
def raw(tmp_path) -> Path:
    for name, text in FILES.items():
        (tmp_path / f"{name}.csv").write_text(text)
    return tmp_path


def run(raw: Path, *arguments: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(ROOT / "etl" / "build_kg.py"), "--raw-dir", str(raw), *arguments],
                          capture_output=True, text=True)


def test_any_set_by_the_number_on_the_box(raw, tmp_path):
    out = tmp_path / "out.ttl"
    result = run(raw, "--kit", "777", "--out", str(out))
    assert result.returncode == 0, result.stderr
    g = Graph().parse(out, format="turtle")
    data = "https://rupam-tinkers.github.io/lego-robotics-kg/data/777-1#"
    assert g.value(URIRef(data + "kit"), RDFS.label) == Literal("LEGO Test Robot 777-1", lang="en")
    # The newest version of the inventory, both colours, no spare parts.
    assert g.value(URIRef(data + "part_32278"), LR.inKitQuantity).toPython() == 6
    roles = {n: g.value(URIRef(data + f"part_{n}"), RDF.type).fragment for n in ("54696", "m1", "s1", "h1", "l1", "b1")}
    assert roles == {"54696": "MediumMotor", "m1": "Motor", "s1": "Sensor", "h1": "ControllerHub",
                     "l1": "Part", "b1": "Part"}
    assert domain_range_violations(Graph().parse(ONTOLOGY_PATH, format="turtle"), g) == []


def test_unknown_electronics_are_reported(raw):
    kit = build_kg.find_kit("777-1", raw)
    text = "\n".join(build_kg.warnings(build_kg.build_graph(raw, kit)[1]))
    assert "h1 Hub, New: its ports are unknown" in text and "m1 Motor, New: its plug is unknown" in text
    assert "s1 Sensor, New" in text and "l1 Light, New: it is not counted" in text
    assert "Battery" not in text and "32278" not in text


def test_new_sets_get_their_own_ignored_file(raw):
    assert build_kg.find_kit("777", raw).path == ROOT / "data" / "set_777_1.ttl"
    assert build_kg.find_kit("45678", raw) is build_kg.DEFAULT_KIT
    assert build_kg.find_kit("999-1", raw).name == "set"  # Not in sets.csv.
    assert subprocess.run(["git", "check-ignore", "-q", "data/set_777_1.ttl"], cwd=ROOT).returncode == 0


@pytest.mark.parametrize("number, text", [
    ("12345", "Rebrickable has no set 12345-1"), ("888", "lists no parts for 888-1"), ("../x", "is not a set number"),
])
def test_bad_numbers(raw, number, text):
    result = run(raw, "--kit", number, "--out", str(raw / "never.ttl"))
    assert result.returncode == 1 and text in result.stderr and "Traceback" not in result.stderr
    assert not (raw / "never.ttl").exists()


def test_missing_files_say_how_to_get_them(tmp_path):
    result = run(tmp_path, "--kit", "777")
    assert result.returncode == 1 and "--download" in result.stderr and "Traceback" not in result.stderr


def test_download_fetches_only_missing_files(raw, monkeypatch):
    (raw / "parts.csv").unlink()
    fetched = []

    class Response:
        def __enter__(self): return self
        def __exit__(self, *_): return False
        def read(self): return b"data"

    monkeypatch.setattr(build_kg.urllib.request, "urlopen", lambda url, timeout: fetched.append(url) or Response())
    build_kg.download(raw)
    assert fetched == ["https://cdn.rebrickable.com/media/downloads/parts.csv.gz"]
    assert (raw / "parts.csv.gz").read_bytes() == b"data" and not list(raw.glob("*.part"))
