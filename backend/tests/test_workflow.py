"""Combined Set to Print workflow: inventory audit, library build, calibration files."""
import json
import zipfile

import pytest

from backend.core import workflow
from backend.core.workflow import WorkflowService, normalize_set_num

PARTS = [
    {"part_num": "3001", "name": "Brick 2 x 4", "color": "Red", "color_rgb": "C91A09", "color_id": 4,
     "quantity": 3, "is_spare": False, "ldraw_ids": ["3001"], "external_ids": {"LDraw": ["3001"]}},
    {"part_num": "3001", "name": "Brick 2 x 4", "color": "Blue", "color_rgb": "0055BF", "color_id": 1,
     "quantity": 2, "is_spare": False, "ldraw_ids": ["3001"], "external_ids": {"LDraw": ["3001"]}},
    {"part_num": "973pr1", "name": "Torso with print", "color": "White", "color_rgb": "FFFFFF", "color_id": 15,
     "quantity": 1, "is_spare": False, "ldraw_ids": [], "external_ids": {}},
    {"part_num": "9999", "name": "Unknown mould", "color": "Black", "color_rgb": "05131D", "color_id": 0,
     "quantity": 1, "is_spare": False, "ldraw_ids": ["9999"], "external_ids": {"LDraw": ["9999"]}},
    {"part_num": "3003", "name": "Brick 2 x 2", "color": "Red", "color_rgb": "C91A09", "color_id": 4,
     "quantity": 1, "is_spare": True, "ldraw_ids": ["3003"], "external_ids": {"LDraw": ["3003"]}},
]


class FakeResolver:
    def __init__(self, *_args, **_kwargs):
        pass

    def _find_part_file(self, part):
        return part if part in {"3001", "3003"} else None


class FakeConverter:
    def __init__(self, source):
        self.source = source
        self.calls = []

    def get_or_convert_stl(self, part, **_kwargs):
        self.calls.append(part)
        return self.source if part == "3001" else None


@pytest.fixture
def service(tmp_path, monkeypatch):
    monkeypatch.setattr(workflow, "LDViewConverter", FakeResolver)
    source = tmp_path / "source.stl"
    source.write_bytes(b"solid test\nendsolid test\n")
    converter = FakeConverter(source)
    svc = WorkflowService(root=tmp_path / "workflow", converter_factory=lambda: converter)
    svc.converter = converter
    def fake_instructions(set_num, directory):
        path = directory / "instructions-1.pdf"
        path.write_bytes(b"%PDF-1.7\nfixture booklet\n%%EOF")
        return [path]
    monkeypatch.setattr(workflow, "fetch_official_instructions", fake_instructions)
    return svc


def test_normalize_set_num():
    assert normalize_set_num(" 43015 ") == "43015-1"
    assert normalize_set_num("43015-1") == "43015-1"
    for bad in ("", "../x-1", "43015-1/..", "abc"):
        with pytest.raises(ValueError):
            normalize_set_num(bad)


def test_inventory_keeps_colours_quantities_and_flags_missing(service):
    data = service.make_inventory("100-1", {"name": "Test", "num_parts": 7}, PARTS)
    metrics = data["metrics"]
    assert metrics["total_pieces"] == 7 and metrics["spare_pieces"] == 1
    assert metrics["inventory_rows"] == 5 and metrics["unique_part_ids"] == 3
    assert metrics["mapped_pieces"] == 5 and metrics["missing_pieces"] == 2
    assert metrics["reconciled"] is True
    statuses = {(r["part_id"], r["colour"]): r["conversion_status"] for r in data["rows"]}
    assert statuses[("3001", "Red")] == statuses[("3001", "Blue")] == "mapped_available"
    assert statuses[("973pr1", "White")] == "no_ldraw_mapping"
    assert statuses[("9999", "Black")] == "mapped_file_missing"
    assert next(r for r in data["rows"] if r["part_id"] == "973pr1")["decorated"] is True


def test_library_converts_each_geometry_once_and_reports_failures(service):
    service.persist(service.make_inventory("100-1", {"name": "Test", "num_parts": 7}, PARTS))
    result = service.build_library("100-1")
    assert sorted(service.converter.calls) == ["3001", "3003"]
    assert result["metrics"]["converted_pieces"] == 5
    directory = service.directory("100-1")
    assert (directory / "stl" / "3001.stl").is_file()
    rows = {(r["part_id"], r["colour"]): r for r in service.snapshot("100-1")["rows"]}
    assert rows[("3001", "Blue")]["stl_file"] == "stl/3001.stl"
    assert rows[("3003", "Red")]["conversion_status"] == "conversion_failed"
    with zipfile.ZipFile(directory / "library.zip") as archive:
        assert {"stl/3001.stl", "inventory.csv", "missing_parts.csv", "report.md"} <= set(archive.namelist())
    missing = (directory / "missing_parts.csv").read_text(encoding="utf-8-sig")
    assert "973pr1" in missing and "9999" in missing and "3003" in missing


def test_calibration_delivers_all_three_downloads(service):
    result = service.build_calibration("100-1")
    assert result["metrics"] == {"total_pieces": 6, "unique_part_ids": 3}
    assert set(result["files"]) == {"calibration", "calibration_report", "calibration_stl"}
    directory = service.directory("100-1")
    with zipfile.ZipFile(directory / "calibration.3mf") as archive:
        assert archive.testzip() is None
    with zipfile.ZipFile(directory / "calibration-stl.zip") as archive:
        assert {"3001.stl", "3003.stl", "3020.stl"} <= set(archive.namelist())
    report = json.loads((directory / "calibration-report.json").read_text(encoding="utf-8"))
    assert report["validation"]["physical_fit_tested"] is False


def test_printed_part_falls_back_to_plain_shape_and_is_flagged(service):
    printed = [{"part_num": "3003pr0001", "name": "Brick 2 x 2 with '10' Print", "color": "White",
                "color_rgb": "FFFFFF", "color_id": 15, "quantity": 2, "is_spare": False,
                "ldraw_ids": [], "external_ids": {}},
               {"part_num": "7302pr0005", "name": "Curved brick with print", "color": "Black",
                "color_rgb": "05131D", "color_id": 0, "quantity": 1, "is_spare": False,
                "ldraw_ids": [], "external_ids": {}}]
    data = service.make_inventory("100-1", {"name": "Test", "num_parts": 3}, printed)
    plain, missing = data["rows"]
    assert plain["ldraw_id"] == "3003" and plain["conversion_status"] == "mapped_plain_shape"
    assert plain["plain_shape_substitute"] is True and "NOT reproduced" in plain["reason"]
    assert missing["ldraw_id"] is None and missing["conversion_status"] == "no_ldraw_mapping"
    assert data["metrics"]["plain_shape_pieces"] == 2 and data["metrics"]["missing_pieces"] == 1


def test_full_set_project_has_every_piece_on_single_colour_plates(service, tmp_path):
    import trimesh
    from xml.etree import ElementTree as ET
    trimesh.creation.box((32, 16, 11.2)).export(tmp_path / "source.stl")
    service.persist(service.make_inventory("100-1", {"name": "Test", "num_parts": 7}, PARTS))
    with pytest.raises(ValueError):
        service.start("100-1", "set")           # library not built yet
    service.build_library("100-1")
    result = service.build_set_project("100-1")
    assert result["metrics"] == {"total_pieces": 5, "plates": 2, "colours": 2, "unique_geometries": 1,
                                 "instruction_pdfs": 1, "project_files": 1}
    directory = service.directory("100-1")
    assert service.project_files("100-1") == ["100-1 Test.3mf"]
    with zipfile.ZipFile(directory / "100-1 Test.3mf") as archive:
        names = set(archive.namelist())
        model = ET.fromstring(archive.read("3D/3dmodel.model"))
        config = ET.fromstring(archive.read("Metadata/model_settings.config"))
    core = "{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}"
    assert "3D/Objects/part_1.model" in names and "Metadata/project_settings.config" in names
    assert len(model.findall(f"{core}build/{core}item")) == 5       # geometry stored once, placed five times
    plates = config.findall("plate")
    assert [len(p.findall("model_instance")) for p in plates] == [3, 2]
    assert [p.find("metadata[@key='plater_name']").get("value") for p in plates] == ["Red", "Blue"]
    guide = (directory / "set-plates.md").read_text(encoding="utf-8")
    assert "Plate 1: Red" in guide and "973pr1" in guide            # missing parts are listed, not dropped
    assert service.snapshot("100-1")["whole_set_3mf_generated"] is True


def test_full_set_project_gives_each_colour_its_own_filament(service, tmp_path):
    import trimesh
    from xml.etree import ElementTree as ET
    trimesh.creation.box((32, 16, 11.2)).export(tmp_path / "source.stl")
    service.persist(service.make_inventory("100-1", {"name": "Test", "num_parts": 7}, PARTS))
    service.build_library("100-1")
    rows = service.snapshot("100-1")["rows"]
    assert [r["watertight"] for r in rows if r["stl_file"]] == [True, True]
    service.build_set_project("100-1")
    with zipfile.ZipFile(service.directory("100-1") / "100-1 Test.3mf") as archive:
        settings = json.loads(archive.read("Metadata/project_settings.config"))
        config = ET.fromstring(archive.read("Metadata/model_settings.config"))
    assert settings["filament_colour"] == ["#C91A09", "#0055BF"]
    assert settings["filament_type"] == ["PLA", "PLA"] and len(settings["nozzle_temperature"]) == 12
    assert len(settings["flush_volumes_matrix"]) == 2 * 2 * 2
    extruders = [o.find("metadata[@key='extruder']").get("value") for o in config.findall("object")]
    assert extruders == ["1", "1", "1", "2", "2"]


def test_instruction_pdf_and_parts_list_travel_inside_the_3mf(service, tmp_path):
    import trimesh
    trimesh.creation.box((32, 16, 11.2)).export(tmp_path / "source.stl")
    service.persist(service.make_inventory("100-1", {"name": "Test", "num_parts": 7}, PARTS))
    service.build_library("100-1")
    with pytest.raises(ValueError):
        service.add_instructions("100-1", [b"not a pdf"])
    assert service.add_instructions("100-1", [b"%PDF-1.7 ", b"booklet"]) == "instructions-1.pdf"
    assert "instructions_1" in service.files("100-1")
    result = service.build_set_project("100-1")
    assert result["metrics"]["instruction_pdfs"] == 1
    with zipfile.ZipFile(service.directory("100-1") / "100-1 Test.3mf") as archive:
        assert archive.read("Auxiliaries/Assembly Guide/100-1 building instructions 1.pdf") == b"%PDF-1.7 booklet"
        assert {"Auxiliaries/Bill of Materials/inventory.csv", "Auxiliaries/Others/plate guide.md"} <= set(archive.namelist())
        assert b'name="Description"' in archive.read("3D/3dmodel.model")
    service.remove_instructions("100-1")
    assert "instructions_1" not in service.files("100-1")


def test_open_folder_and_bambu_only_launch_fixed_targets(service, monkeypatch, tmp_path):
    calls = []
    assert service.open_target("100-1", "folder", calls.append) == str(service.directory("100-1"))
    assert calls == [["explorer.exe", str(service.directory("100-1"))]]
    with pytest.raises(ValueError):
        service.open_target("100-1", "bambu", calls.append)          # no full-set file yet
    with pytest.raises(ValueError):
        service.open_target("100-1", "../../x", calls.append)
    studio = tmp_path / "Bambu Studio" / "bambu-studio.exe"
    studio.parent.mkdir()
    studio.write_bytes(b"")
    monkeypatch.setenv("ProgramFiles", str(tmp_path))
    (service.directory("100-1") / "set-plates.3mf").write_bytes(b"x")
    service.open_target("100-1", "bambu", calls.append)
    assert calls[-1] == [str(studio), str(service.directory("100-1") / "set-plates.3mf")]


def test_prepared_shapes_are_reused_and_survive_an_inventory_recheck(service, tmp_path, monkeypatch):
    import trimesh
    from backend.core import mesh_repair
    trimesh.creation.box((32, 16, 11.2)).export(tmp_path / "source.stl")
    service.persist(service.make_inventory("100-1", {"name": "Test", "num_parts": 7}, PARTS))
    service.build_library("100-1")
    assert (service.root / "_repaired" / "3001.stl").is_file()
    # second build (even for another set) must not repair again
    monkeypatch.setattr(mesh_repair, "repair_file", lambda path: pytest.fail("repaired twice"))
    service.persist(service.make_inventory("200-1", {"name": "Other", "num_parts": 7}, PARTS))
    service.build_library("200-1")
    assert next(r for r in service.snapshot("200-1")["rows"] if r["stl_file"])["watertight"] is True
    # re-checking the inventory keeps what is prepared
    fresh = service.make_inventory("100-1", {"name": "Test", "num_parts": 7}, PARTS)
    service._keep_prepared(fresh, service.snapshot("100-1"))
    assert fresh["metrics"]["converted_pieces"] == 5 and fresh["metrics"]["watertight_pieces"] == 5


def test_find_missing_parts_says_what_it_found(service, monkeypatch):
    monkeypatch.setattr(workflow, "fetch_unofficial", lambda part, ldraw: False)
    service.persist(service.make_inventory("100-1", {"name": "Test", "num_parts": 7}, PARTS))
    result = service.find_sources("100-1")
    assert result["message"].startswith("Nothing new found")
    assert "973pr1" in result["message"] and "9999" in result["message"]
    assert result["metrics"]["found_part_ids"] == 0


def test_names_bambu_rejects_are_cleaned():
    from backend.core.set_exporter import _safe
    assert _safe('3069b Tile 1 x 2 with "10" 2/3: A|B <x>?*') == "3069b Tile 1 x 2 with -10- 2-3- A-B -x---"
    assert not set('<>:/\\|?*"') & set(_safe('a<b>c:d/e\\f|g?h*i"j'))


def test_open_stud_and_body_are_repaired_into_one_closed_solid():
    import numpy as np
    import trimesh
    from backend.core.mesh_repair import make_watertight
    body = trimesh.creation.box((8, 8, 9.6))
    body.apply_translation((0, 0, -4.8))
    stud = trimesh.creation.cylinder(radius=2.4, height=1.6, sections=16)
    stud.apply_translation((0, 0, 0.8))
    stud.update_faces(stud.triangles_center[:, 2] > 1e-6)        # open underneath, like an LDraw stud
    raw = trimesh.util.concatenate([body, stud])
    assert not raw.is_watertight
    fixed, detail = make_watertight(raw)
    assert detail["watertight"] and fixed.is_watertight
    assert np.allclose(fixed.bounds, raw.bounds, atol=1e-3)
    assert abs(fixed.volume - (8 * 8 * 9.6 + stud.convex_hull.volume)) < 0.5
    # an opening that is a real hole (no neighbour behind it) must not be capped
    cup = trimesh.creation.box((8, 8, 8))
    cup.update_faces(cup.triangles_center[:, 2] < 3.9)
    same, detail = make_watertight(cup)
    assert same is cup and detail["watertight"] is False


def test_unofficial_source_fetches_a_part_with_its_subfiles(tmp_path):
    from backend.core.part_sources import fetch_unofficial, source_of
    (tmp_path / "p").mkdir()
    (tmp_path / "p" / "box5.dat").write_text("0 Box\n")
    remote = {"parts/7302.dat": b"0 Curved\n1 16 0 0 0 1 0 0 0 1 0 0 0 1 s\\7302s01.dat\n1 16 0 0 0 1 0 0 0 1 0 0 0 1 box5.dat\n",
              "parts/s/7302s01.dat": b"0 Sub\n1 16 0 0 0 1 0 0 0 1 0 0 0 1 newprim.dat\n",
              "p/newprim.dat": b"0 Primitive\n"}
    asked = []

    def download(url):
        asked.append(url.split("/unofficial/")[1])
        return remote.get(asked[-1])

    assert fetch_unofficial("9999", tmp_path, download) is False
    assert not (tmp_path / "Unofficial").exists()
    assert fetch_unofficial("7302", tmp_path, download) is True
    for name in ("parts/7302.dat", "parts/s/7302s01.dat", "p/newprim.dat"):
        assert (tmp_path / "Unofficial" / name).is_file()
    assert "p/box5.dat" not in asked                              # already in the official library
    assert source_of(tmp_path / "Unofficial" / "parts" / "7302.dat") == "unofficial"
    assert fetch_unofficial("../../x", tmp_path, download) is False


def test_custom_stl_fills_a_missing_part(service, tmp_path):
    import trimesh
    custom = service.directory("100-1") / "custom"
    custom.mkdir(parents=True)
    trimesh.creation.box((8, 8, 9.6)).export(custom / "973pr1.stl")
    service.persist(service.make_inventory("100-1", {"name": "Test", "num_parts": 7}, PARTS))
    service.build_library("100-1")
    row = next(r for r in service.snapshot("100-1")["rows"] if r["part_id"] == "973pr1")
    assert row["geometry_source"] == "custom" and row["stl_file"] == "stl/973pr1.stl" and row["watertight"] is True
    assert service.snapshot("100-1")["metrics"]["pieces_by_source"]["custom"] == 1


def test_download_is_allowlisted(service):
    service.build_calibration("100-1")
    assert service.download("100-1", "calibration.3mf").is_file()
    with pytest.raises(ValueError):
        service.download("100-1", "../../.env")
    with pytest.raises(FileNotFoundError):
        service.download("100-1", "library.zip")


def test_job_runs_to_completion_and_frees_the_worker(service):
    job = service.start("100-1", "calibration")
    service._executor.shutdown(wait=True)
    finished = service.job(job["job_id"])
    assert finished["state"] == "completed" and "calibration" in finished["files"]
    assert service._active_job is None
    with pytest.raises(ValueError):
        service.start("100-1", "library")


def test_orcaslicer_opens_the_same_project(service, monkeypatch, tmp_path):
    from backend.core import workflow as wf
    orca = tmp_path / "OrcaSlicer" / "orca-slicer.exe"
    orca.parent.mkdir()
    orca.write_bytes(b"")
    monkeypatch.setenv("ProgramFiles", str(tmp_path))
    service.directory("100-1").mkdir(parents=True, exist_ok=True)
    (service.directory("100-1") / "set-plates.3mf").write_bytes(b"x")
    calls = []
    service.open_target("100-1", "orca", calls.append)
    assert calls == [[str(orca), str(service.directory("100-1") / "set-plates.3mf")]]
    monkeypatch.setenv("ProgramFiles", str(tmp_path / "none"))
    monkeypatch.setattr(wf, "_store_app", lambda *a: None)
    with pytest.raises(ValueError, match="OrcaSlicer was not found"):
        service.open_target("100-1", "orca", calls.append)
