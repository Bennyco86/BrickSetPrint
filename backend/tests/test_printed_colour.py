"""Printed parts get their artwork painted on, every time the artwork exists."""
import struct
import zipfile
from xml.etree import ElementTree as ET

import numpy as np
import pytest
import trimesh
from PIL import Image

from backend.core import ldd_source, set_exporter
from backend.tests.test_workflow import service


def test_paint_codes_match_bambu_studio():
    # whole-triangle codes as Bambu Studio writes them
    assert [ldd_source.encode_leaf(n) for n in (1, 2, 3, 4, 16)] == ["4", "8", "0C", "1C", "DC"]
    with pytest.raises(ValueError):
        ldd_source.encode_leaf(19)
    assert set_exporter._paint_states(["4", "1C", ""]) == {1, 4}


def _write_g(path, points, faces, uv=None):
    points = np.asarray(points, "<f4"); faces = np.asarray(faces, "<u4")
    normals = np.zeros_like(points)
    data = b"10GB" + struct.pack("<III", len(points), faces.size, 3 if uv is not None else 2)
    data += points.tobytes() + normals.tobytes()
    if uv is not None:
        data += np.asarray(uv, "<f4").tobytes()
    path.write_bytes(data + faces.tobytes())


def _library(root):
    """A 1.6 cm cube; its top is a separate artwork surface (.g1); the artwork is half black."""
    lod = root / "Primitives" / "LOD0"
    lod.mkdir(parents=True)
    box = trimesh.creation.box((1.6, 1.6, 1.6))              # LDD units: cm, Y up
    top = box.triangles_center[:, 1] > 0.79
    _write_g(lod / "9999.g", box.vertices, box.faces[~top])
    tops = box.faces[top]
    uv = np.column_stack(((box.vertices[:, 0] + 0.8) / 1.6, (box.vertices[:, 2] + 0.8) / 1.6))
    _write_g(lod / "9999.g1", box.vertices, tops, uv)
    (root / "Primitives" / "9999.xml").write_text('<Decoration faces="2" subMaterialRedirectLookupTable="0,0" />')
    art = np.zeros((64, 64, 4), np.uint8)
    art[:, :32] = (5, 19, 29, 255)                            # left half black, right half clear
    (root / "Decorations").mkdir()
    Image.fromarray(art).save(root / "Decorations" / "123456.png")


@pytest.mark.parametrize("quantity", [2, 65])
def test_printed_part_is_found_and_painted(service, tmp_path, quantity):
    _library(service.ldd_library)
    rows = [dict(part_num="9999pr0001", name="Tile with print", color="White", color_rgb="FFFFFF", quantity=quantity,
                 ldraw_ids=[], external_ids={"LEGO": ["123456"]}),
            dict(part_num="9999", name="Tile", color="Red", color_rgb="C91A09", quantity=1, ldraw_ids=[], external_ids={})]
    data = service.make_inventory("100-1", {"name": "Test", "num_parts": quantity + 1}, rows)
    printed = data["rows"][0]
    assert printed["print_artwork"]["decoration"] == "123456" and printed["plain_shape_substitute"] is False
    assert "Printed in colour" in printed["reason"] and data["metrics"]["painted_pieces"] == quantity
    assert data["rows"][1]["print_artwork"] is None
    service.persist(data)
    service.build_library("100-1")
    result = service.build_set_project("100-1")
    directory = service.directory("100-1")
    with zipfile.ZipFile(directory / "100-1 Test.3mf") as archive:
        settings = __import__("json").loads(archive.read("Metadata/project_settings.config"))
        config = ET.fromstring(archive.read("Metadata/model_settings.config"))
        painted = [archive.read(n).decode() for n in archive.namelist() if n.startswith("3D/Objects/")]
    colours = settings["filament_colour"]
    assert "#05131D" in colours and "#FFFFFF" in colours           # black from the artwork, white main colour
    assert any("paint_color=" in model for model in painted)
    plates = [p.find("metadata[@key='plater_name']").get("value") for p in config.findall("plate")]
    assert plates[0] == "Multi-colour pieces 1"
    multi_counts = [len(p.findall("model_instance")) for p, name in zip(config.findall("plate"), plates)
                    if name.startswith("Multi-colour pieces")]
    assert multi_counts == ([2] if quantity == 2 else [64, 1])
    guide = (directory / "set-plates.md").read_text(encoding="utf-8")
    assert "(in colour)" in guide and "Filaments:" in guide


def test_artwork_colour_snaps_to_the_nearest_set_colour():
    palette = {"05131D": "Black", "FFFFFF": "White", "582A12": "Reddish Brown", "AA7D55": "Medium Nougat"}
    assert ldd_source.nearest(np.array([0x60, 0x20, 0x10]), palette) == "582A12"
    assert ldd_source.nearest(np.array([0xA0, 0x70, 0x40]), palette) == "AA7D55"
    # LDD draws printed black as dark grey: it must stay black, not turn dark green
    assert ldd_source.nearest(np.array([0x38, 0x38, 0x38]), ldd_source.full_palette({})) == "05131D"


def test_catalogue_name_gives_the_print_colours():
    dome = "Technic Panel Dome 4 x 4 with Pin Hole with Dark Pink/Dark Azure/Black Markings Print"
    assert set(ldd_source.named_colours(dome)) == {"C870A0", "078BC9", "05131D"}
    assert ldd_source.named_colours("Brick Curved 3 x 1 x 2/3 with Dark Bluish Grey Tattoo Print") == ["6C6E68"]
    assert ldd_source.named_colours("Brick Curved 3 x 1 x 2/3 with Gold '10' Print") == ["AA7F2E"]
    assert ldd_source.named_colours("Large Figure Face 3 x 4 x 2, Lionel Messi Print") == []


def test_artwork_without_an_artwork_surface_is_projected_onto_the_printed_face():
    tile = trimesh.creation.box((16, 8, 3.2))                 # 1 x 2 tile, studs up, long side along X
    art = np.zeros((32, 64, 4), np.uint8)
    art[:, :32] = (5, 19, 29, 255)                            # left half of the picture is black
    uv = ldd_source.project_artwork(tile, 2.0)
    top = tile.triangles_center[:, 2] > 1.5
    assert not np.isnan(uv[top]).any() and np.isnan(uv[~top]).all()
    # picture left = -X end of the tile, seen from above (not mirrored)
    corners = tile.vertices[tile.faces[top]]
    assert np.allclose(uv[top][:, :, 0], (corners[:, :, 0] + 8) / 16)    # -X end = left of the picture
    assert np.allclose(uv[top][:, :, 1], (4 - corners[:, :, 1]) / 8)     # +Y side = top of the picture
    slope = trimesh.creation.box((16, 16, 1))
    slope.apply_transform(trimesh.transformations.rotation_matrix(np.radians(30), (1, 0, 0)))
    uv = ldd_source.project_artwork(slope, 1.0)
    face = ~np.isnan(uv[:, 0, 0])
    z = slope.vertices[slope.faces[face]][:, :, 2].ravel()
    v = uv[face][:, :, 1].ravel()
    assert np.allclose(v[z == z.max()], 0) and np.allclose(v[z == z.min()], 1)   # picture top = up the slope


def test_named_colour_wins_unless_another_is_far_closer():
    hints = ["C870A0"]                                         # "Dark Pink Flower, Tattoo"
    palette = ldd_source.full_palette({})
    assert ldd_source.pick_colour(np.array([0xF8, 0x58, 0x78]), palette, (), hints) == "C870A0"
    assert ldd_source.pick_colour(np.array([0x68, 0x68, 0x68]), palette, (), hints) == "6C6E68"
