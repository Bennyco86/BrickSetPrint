"""Bambu projects keep each piece separate and cap plates at 64 objects."""
import zipfile
from xml.etree import ElementTree as ET

import pytest
import trimesh

from backend.core.set_exporter import NS, pack_colour
from backend.tests.test_workflow import service


@pytest.mark.parametrize("quantity,counts", [(0, []), (1, [1]), (64, [64]), (65, [64, 1]), (129, [64, 64, 1])])
def test_small_parts_roll_over_at_64(quantity, counts):
    plates = pack_colour([(4, 4)] * quantity, 256)
    assert [len(plate) for plate in plates] == counts
    assert sorted(item[0] for plate in plates for item in plate) == list(range(quantity))
    assert all(plate[0][1:3] == (12, 32) for plate in plates)


def test_physical_bed_limit_still_splits_before_64():
    assert [len(p) for p in pack_colour([(200, 200)] * 3, 256)] == [1, 1, 1]


@pytest.mark.parametrize("quantity,counts", [(65, [64, 1]), (129, [64, 64, 1]), (2305, [64] * 36 + [1])])
def test_export_retains_every_separate_object_across_plates_and_files(service, tmp_path, quantity, counts):
    trimesh.creation.box((4, 4, 4)).export(tmp_path / "source.stl")
    rows = [dict(part_num="3001", name="Small brick", color="Red", color_rgb="C91A09",
                 quantity=quantity, is_spare=False, ldraw_ids=["3001"], external_ids={})]
    service.persist(service.make_inventory("100-1", {"name": "Test", "num_parts": quantity}, rows))
    service.build_library("100-1")
    result = service.build_set_project("100-1")
    actual = []
    for name in service.project_files("100-1"):
        with zipfile.ZipFile(service.directory("100-1") / name) as archive:
            config = ET.fromstring(archive.read("Metadata/model_settings.config"))
            plates = config.findall("plate")
            assert len(plates) <= 36
            instances = [p.findall("model_instance") for p in plates]
            actual.extend(len(p) for p in instances)
            object_ids = [i.find("metadata[@key='object_id']").get("value") for p in instances for i in p]
            assert len(set(object_ids)) == len(object_ids)
            model = ET.fromstring(archive.read("3D/3dmodel.model"))
            assert {i.get("objectid") for i in model.findall(f"{{{NS}}}build/{{{NS}}}item")} == set(object_ids)
            assert "Maximum 64 separate objects per plate" in archive.read("Auxiliaries/Others/plate guide.md").decode()
    assert actual == counts
    assert result["metrics"]["total_pieces"] == quantity
    assert result["metrics"]["plates"] == len(counts)
    assert result["metrics"]["project_files"] == (len(counts) + 35) // 36
