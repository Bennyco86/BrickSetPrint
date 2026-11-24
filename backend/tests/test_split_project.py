"""Sets needing more than 36 plates (the Bambu Studio / OrcaSlicer limit) are split into several files."""
import zipfile
from xml.etree import ElementTree as ET

import trimesh

from backend.tests.test_workflow import service


def test_big_set_is_split_into_36_plate_files(service, tmp_path):
    trimesh.creation.box((32, 16, 11.2)).export(tmp_path / "source.stl")
    rows = [dict(part_num="3001", name="Brick 2 x 4", color=f"Colour {n}", color_rgb=f"{n * 6:02X}2030",
                 quantity=1, is_spare=False, ldraw_ids=["3001"], external_ids={}) for n in range(40)]
    service.persist(service.make_inventory("100-1", {"name": "Big", "num_parts": 40}, rows))
    service.build_library("100-1")
    for number in range(1, 7):
        service.add_instructions("100-1", [f"%PDF-1.7 booklet {number}".encode()])
    result = service.build_set_project("100-1")
    assert result["metrics"]["plates"] == 40 and result["metrics"]["project_files"] == 2
    assert result["metrics"]["instruction_pdfs"] == 6
    directory = service.directory("100-1")
    plates = []
    for name, expected in (("100-1 Big - part 1 of 2.3mf", 36), ("100-1 Big - part 2 of 2.3mf", 4)):
        with zipfile.ZipFile(directory / name) as archive:
            config = ET.fromstring(archive.read("Metadata/model_settings.config"))
            names = archive.namelist()
            plates.append(len(config.findall("plate")))
            assert "Auxiliaries/Others/plate guide.md" in names
            for number in range(1, 7):
                assert archive.read(f"Auxiliaries/Assembly Guide/100-1 building instructions {number}.pdf") == f"%PDF-1.7 booklet {number}".encode()
    assert plates == [36, 4]
    assert "set_project_2" in service.files("100-1")
    assert service.files("100-1")["set_project_2"].endswith("100-1%20Big%20-%20part%202%20of%202.3mf")
    assert service.download("100-1", "100-1 Big - part 2 of 2.3mf").name == "100-1 Big - part 2 of 2.3mf"
    guide = (directory / "set-plates.md").read_text(encoding="utf-8")
    assert "split into 2 files" in guide and "file 2, plate 4" in guide
    calls = []
    service.open_target("100-1", "folder", calls.append)
    # a later, smaller build removes the leftover part file
    service.persist(service.make_inventory("100-1", {"name": "Small", "num_parts": 1}, rows[:1]))
    service.build_library("100-1")
    service.build_set_project("100-1")
    assert not (directory / "100-1 Big - part 2 of 2.3mf").exists()
    assert not (directory / "100-1 Big - part 1 of 2.3mf").exists()
    assert service.project_files("100-1") == ["100-1 Small.3mf"]
