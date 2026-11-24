"""Whole-set native Bambu Studio project: every available piece, plates grouped by colour.

Each plate holds one colour, so a plate is printed with one spool. Identical
geometry is stored once and referenced by every piece that uses it. Printer,
process and filament settings come from the validated calibration project.
Every colour gets its own filament entry (a copy of the template's Generic PLA, in the LEGO colour),
so pieces show in colour; a plate still uses one colour. Meshes come from the library as they are.
"""
import json
import math
import re
import uuid
import zipfile
from collections import defaultdict
from pathlib import Path
from xml.sax.saxutils import quoteattr

import numpy as np
import trimesh

TEMPLATE = Path(__file__).resolve().parents[1] / "resources" / "calibration" / "calibration-bambu-x2d.3mf"
NS = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
PN = "http://schemas.microsoft.com/3dmanufacturing/production/2015/06"
MAX_PLATES = 36          # Bambu Studio's plate limit
MAX_OBJECTS_PER_PLATE = 64  # Keep individual objects eligible for skipping during a print
PLATE_GAP = 0.2          # Bambu Studio lays plates out on a grid with a 20% gap
EXTRUDER = "4"           # Generic PLA slot of the template project
SPACING = 4.0            # mm between pieces
MIN_CONTACT = 3.0        # mm2 of flat first layer below which a part is turned onto its best face
# Usable rectangle on the bed (mm); keeps clear of the edges and the front-left purge corner.
X0, Y0, MARGIN = 10.0, 30.0, 10.0


def colour_settings(settings: dict, colours: list) -> dict:
    """Project settings with one filament per colour, each a copy of the template's PLA entry."""
    old, keep, count = len(settings["filament_colour"]), int(EXTRUDER) - 1, len(colours)
    out = dict(settings)
    for key, value in settings.items():
        if not isinstance(value, list):
            continue
        if key in ("filament_colour", "filament_multi_colour", "default_filament_colour"):
            out[key] = list(colours)
        elif key == "filament_self_index":
            per = len(value) // old
            out[key] = [str(i + 1) for i in range(count) for _ in range(per)]
        elif key == "flush_volumes_matrix":
            nozzles = len(value) // (old * old)
            out[key] = ["0" if a == b else "200" for _ in range(nozzles) for a in range(count) for b in range(count)]
        elif key == "flush_volumes_vector":
            out[key] = [value[0]] * (len(value) // old * count)
        elif key in ("different_settings_to_system", "inherits_group"):
            out[key] = [value[0]] + [value[1 + keep]] * count + [value[-1]]
        elif len(value) % old == 0 and len(value) // old in (1, 4, 6, 8):
            per = len(value) // old           # per filament, or per filament and nozzle type
            out[key] = value[keep * per:(keep + 1) * per] * count
    return out


def _safe(name: str) -> str:
    """Bambu Studio rejects names containing <>:/\\|?*" (it shows an error on import)."""
    return " ".join(re.sub(r'[<>:/\\|?*"]', "-", name).split())


def _paint_states(codes) -> set:
    """Filament numbers named in paint codes (whole-triangle codes and split ones)."""
    states = set()
    for code in codes:
        if not code:
            continue
        bits = [(int(d, 16) >> k) & 1 for d in reversed(code) for k in range(4)]
        i = 0
        while i + 4 <= len(bits):
            if bits[i] or bits[i + 1]:          # split node: skip split and special-side bits
                i += 4
                continue
            state = bits[i + 2] | (bits[i + 3] << 1)
            i += 4
            if state == 3:
                state = 3 + sum(bits[i + k] << k for k in range(4))
                i += 4
            if state:
                states.add(state)
    return states


def _contact_area(mesh, down) -> float:
    """Area of the faces lying flat on the bed if `down` pointed at the bed."""
    heights = mesh.vertices @ np.asarray(down, dtype=float)
    flat = (heights[mesh.faces] >= heights.max() - 0.02).all(axis=1)
    return float(mesh.area_faces[flat].sum())


def _load_geometry(path: Path):
    """Centred mesh, plus True when it had to be turned to get a printable first layer."""
    mesh = trimesh.load_mesh(path)
    if not len(mesh.faces):
        raise ValueError(f"Empty mesh: {path.name}")
    return _place(mesh)


def _place(mesh):
    """Turn a part onto a face with a usable first layer if needed, and centre it. Face order is kept."""
    turned = False
    if _contact_area(mesh, (0, 0, -1)) < MIN_CONTACT:
        # Studs-up leaves almost nothing on the bed (bars, balls, pins): the slicer rejects that.
        best = max(((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1)), key=lambda d: _contact_area(mesh, d))
        if _contact_area(mesh, best) > _contact_area(mesh, (0, 0, -1)):
            mesh.apply_transform(trimesh.geometry.align_vectors(best, (0, 0, -1)))
            turned = True
    mesh.vertices -= mesh.bounds.mean(axis=0)
    return mesh, turned


def _mesh_model(object_id: int, mesh, paint=None) -> str:
    vertices = "".join(f'<vertex x="{x:.6f}" y="{y:.6f}" z="{z:.6f}"/>' for x, y, z in mesh.vertices)
    paint = paint or [""] * len(mesh.faces)
    # paint_color: Bambu Studio's colour painting (which filament covers which part of a triangle).
    triangles = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"' + (f' paint_color="{code}"/>' if code else "/>")
                        for (a, b, c), code in zip(mesh.faces, paint))
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n<model xmlns="{NS}" xmlns:p="{PN}" unit="millimeter" '
            f'xml:lang="en-US" requiredextensions="p">\n <metadata name="BambuStudio:3mfVersion">1</metadata>\n'
            f' <resources>\n  <object id="{object_id}" p:UUID="{uuid.uuid4()}" type="model">\n'
            f'   <mesh><vertices>{vertices}</vertices><triangles>{triangles}</triangles></mesh>\n'
            f'  </object>\n </resources>\n <build/>\n</model>\n')


def pack_colour(pieces, bed: float):
    """Shelf-pack (width, depth) footprints. Returns plates of (index, cx, cy, rotated)."""
    limit_x, limit_y = bed - MARGIN, bed - MARGIN
    order = []
    for index, (width, depth) in enumerate(pieces):
        rotated = depth > width          # long side along X
        if rotated:
            width, depth = depth, width
        if width > limit_x - X0 or depth > limit_y - Y0:
            raise ValueError("A part is larger than the usable build plate")
        order.append((depth, width, index, rotated))
    order.sort(key=lambda item: (-item[0], -item[1]))
    plates, plate = [], []
    x, y, shelf = X0, Y0, 0.0
    for depth, width, index, rotated in order:
        if len(plate) >= MAX_OBJECTS_PER_PLATE:
            plates.append(plate)
            plate, x, y, shelf = [], X0, Y0, 0.0
        if x + width > limit_x:           # next shelf
            x, y, shelf = X0, y + shelf + SPACING, 0.0
        if y + depth > limit_y:           # next plate
            plates.append(plate)
            plate, x, y, shelf = [], X0, Y0, 0.0
        plate.append((index, x + width / 2, y + depth / 2, rotated))
        x += width + SPACING
        shelf = max(shelf, depth)
    if plate:
        plates.append(plate)
    return plates


MULTI = "Multi-colour pieces"


def _geometry_key(row) -> str:
    return f"print-{row['part_id']}" if row.get("print_artwork") else row["ldraw_id"]


def generate_set_project(rows, library_dir: Path, output_path: Path, title: str,
                         template: Path = TEMPLATE, attachments: dict = None, ldd_library: Path = None) -> dict:
    """Write the project and return a per-plate summary. rows: inventory rows (spares excluded here)."""
    library_dir, output_path = Path(library_dir), Path(output_path)
    with zipfile.ZipFile(template) as source:
        project_settings = source.read("Metadata/project_settings.config")
        slice_info = source.read("Metadata/slice_info.config")
        content_types = source.read("[Content_Types].xml")
    settings = json.loads(project_settings)
    bed = float(str(settings["printable_area"][2]).split("x")[0])

    from backend.core import ldd_source
    geometry, by_colour, turned, raw = {}, defaultdict(list), [], set()
    printed, multi, paints, not_painted = {}, [], {}, []
    for row in rows:
        if row.get("is_spare") or not row.get("stl_file") or int(row["quantity"]) <= 0:
            continue
        part = _geometry_key(row)
        if row.get("print_artwork") and part not in printed:
            try:
                info = row["print_artwork"]
                if info.get("projected"):
                    printed[part] = ldd_source.PrintedPart.projected(
                        trimesh.load_mesh(library_dir / row["stl_file"]),
                        ldd_source.decoration_file(ldd_library, info["decoration"]), info, row["name"])
                else:
                    printed[part] = ldd_source.PrintedPart(ldd_library, info, row["name"])
            except (OSError, ValueError, TypeError) as error:
                row = {**row, "print_artwork": None}
                not_painted.append(f"{row['part_id']} {row['name']}: artwork could not be read ({type(error).__name__})")
                part = row["ldraw_id"]
        if part not in geometry:
            if part in printed:
                geometry[part], was_turned = _place(printed[part].mesh.copy())
            else:
                geometry[part], was_turned = _load_geometry(library_dir / row["stl_file"])
            if was_turned:
                turned.append(f"{row['part_id']} {row['name']}")
        if row.get("watertight") is not True and part not in printed:
            raw.add(f"{row['part_id']} {row['name']}")
        if part in printed:
            multi.extend([row] * int(row["quantity"]))
        else:
            by_colour[(row["colour"], row["colour_rgb"])].extend([row] * int(row["quantity"]))
    if not geometry:
        raise ValueError("Build the part library before the full-set project")
    geometry_ids = {part: number for number, part in enumerate(sorted(geometry), 1)}

    # Filaments: one per colour. Colours used by paint come first, because paint codes can only
    # name filaments 1 to 18.
    names = {rgb.upper(): colour for row in rows for colour, rgb in [(row["colour"], row["colour_rgb"])] if rgb}
    for part in printed.values():
        names.update({c["rgb"].upper(): c["name"] for c in part.info["second_colours"] if c["rgb"]})
    counts = defaultdict(int)
    for (colour, rgb), pieces in by_colour.items():
        counts[rgb.upper()] += len(pieces)
    preferred = set(names)                     # colours the set already uses
    palette = ldd_source.full_palette(names)
    names = {**palette, **names}
    painted_colours = set()
    for row in multi:
        counts[row["colour_rgb"].upper()] += 0
        painted_colours |= printed[_geometry_key(row)].colours(palette, preferred) | {row["colour_rgb"].upper()}
    order = sorted(set(counts) | painted_colours, key=lambda rgb: (rgb not in painted_colours, -counts[rgb], names.get(rgb, rgb)))
    if sum(1 for rgb in order if rgb in painted_colours) > 18:
        raise ValueError("Printed parts need more than 18 colours")
    state_of = {rgb: number for number, rgb in enumerate(order, 1)}
    slots = {(names.get(rgb, rgb), rgb): str(state_of[rgb]) for rgb in order}
    slot_of = lambda colour, rgb: str(state_of[rgb.upper()])
    for part, model in printed.items():
        paints[part] = model.paint(palette, state_of, preferred)
    project_settings = json.dumps(colour_settings(settings, [f"#{rgb}" for rgb in order]), indent=4)
    ordered = sorted(by_colour.items(), key=lambda item: (-len(item[1]), item[0][0]))
    plates = []                            # (name, colour, rgb, [(row, cx, cy, rotated)])
    single_plates = sum(len(pack_colour([tuple(float(v) for v in geometry[r["ldraw_id"]].extents[:2]) for r in pieces], bed))
                        for _, pieces in ordered)
    # Multi-colour pieces share plates only while one plate needs at most 4 filaments (one AMS);
    # the limit rises only if the project would otherwise pass Bambu Studio's plate limit.
    kinds = defaultdict(list)
    for row in multi:
        kinds[_geometry_key(row)].append(row)
    needs = {key: {int(s) for s in _paint_states(paints[key])} | {state_of[rows_[0]["colour_rgb"].upper()]}
             for key, rows_ in kinds.items()}
    limit, groups = 4, []
    while kinds:
        groups = []
        for key in sorted(kinds, key=lambda k: (-len(needs[k]), k)):
            best = min((g for g in groups if len(g[1] | needs[key]) <= limit),
                       key=lambda g: len(g[1] | needs[key]) - len(g[1]), default=None)
            if best is None:
                groups.append([[key], set(needs[key])])
            else:
                best[0].append(key)
                best[1] |= needs[key]
        if single_plates + len(groups) <= MAX_PLATES or limit >= 18:
            break
        limit += 1
    for number, (keys, _) in enumerate(groups, 1):
        group_rows = [row for key in keys for row in kinds[key]]
        footprints = [tuple(float(v) for v in geometry[_geometry_key(row)].extents[:2]) for row in group_rows]
        for part_number, plate in enumerate(pack_colour(footprints, bed), 1):
            label = f"{MULTI} {number}" + (f"-{part_number}" if part_number > 1 else "")
            plates.append((_safe(label), MULTI, "", [(group_rows[index], cx, cy, rotated) for index, cx, cy, rotated in plate]))
    for (colour, rgb), pieces in ordered:
        footprints = [tuple(float(v) for v in geometry[row["ldraw_id"]].extents[:2]) for row in pieces]
        packed = pack_colour(footprints, bed)
        for number, plate in enumerate(packed, 1):
            suffix = f" {number} of {len(packed)}" if len(packed) > 1 else ""
            plates.append((_safe(f"{colour}{suffix}"), colour, rgb,
                           [(pieces[index], cx, cy, rotated) for index, cx, cy, rotated in plate]))
    # A Bambu Studio project holds at most MAX_PLATES plates: bigger sets are split into
    # set-plates.3mf, set-plates-part2.3mf, ... Each file holds only the shapes its plates use.
    chunks = [plates[i:i + MAX_PLATES] for i in range(0, len(plates), MAX_PLATES)]
    relationship = "http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"
    package = "http://schemas.openxmlformats.org/package/2006/relationships"
    summary, written = [], []
    for stale in output_path.parent.glob(f"{output_path.stem}-part*{output_path.suffix}"):
        stale.unlink(missing_ok=True)                      # parts left from an earlier, bigger build
    for file_number, chunk in enumerate(chunks, 1):
        path = output_path if file_number == 1 else output_path.with_name(
            f"{output_path.stem}-part{file_number}{output_path.suffix}")
        used_parts = sorted({_geometry_key(row) for _, _, _, pieces in chunk for row, *_ in pieces})
        local_ids = {part: number for number, part in enumerate(used_parts, 1)}
        columns = math.ceil(math.sqrt(len(chunk)))
        stride = bed * (1 + PLATE_GAP)
        next_id = len(local_ids) + 1
        resources, items, object_configs, plate_configs = [], [], [], []
        for plate_number, (name, colour, rgb, pieces) in enumerate(chunk, 1):
            origin_x = ((plate_number - 1) % columns) * stride
            origin_y = -((plate_number - 1) // columns) * stride
            instances, counts = [], defaultdict(int)
            for row, cx, cy, rotated in pieces:
                part, object_id = _geometry_key(row), next_id
                next_id += 1
                mesh, geometry_id = geometry[part], local_ids[part]
                rotation = "0 1 0 -1 0 0 0 0 1" if rotated else "1 0 0 0 1 0 0 0 1"
                z = float(mesh.extents[2]) / 2
                label = quoteattr(_safe(f"{row['part_id']} {str(row['name'])[:48]} - {row['colour']}"))
                resources.append(
                    f'  <object id="{object_id}" p:UUID="{uuid.uuid4()}" type="model">\n   <components>\n'
                    f'    <component p:path="/3D/Objects/part_{geometry_id}.model" objectid="{geometry_id}" '
                    f'p:UUID="{uuid.uuid4()}" transform="1 0 0 0 1 0 0 0 1 0 0 0"/>\n   </components>\n  </object>\n')
                items.append(f'  <item objectid="{object_id}" p:UUID="{uuid.uuid4()}" '
                             f'transform="{rotation} {origin_x + cx:.4f} {origin_y + cy:.4f} {z:.4f}" printable="1"/>\n')
                faces = len(mesh.faces)
                object_configs.append(
                    f'  <object id="{object_id}">\n    <metadata key="name" value={label}/>\n'
                    f'    <metadata key="extruder" value="{slot_of(row["colour"], row["colour_rgb"])}"/>\n    <metadata face_count="{faces}"/>\n'
                    f'    <part id="{geometry_id}" subtype="normal_part">\n      <metadata key="name" value={label}/>\n'
                    f'      <metadata key="matrix" value="1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1"/>\n'
                    f'      <metadata key="source_file" value={quoteattr(_safe(part) + ".stl")}/>\n'
                    f'      <mesh_stat face_count="{faces}" edges_fixed="0" degenerate_facets="0" facets_removed="0" '
                    f'facets_reversed="0" backwards_edges="0"/>\n    </part>\n  </object>\n')
                instances.append(
                    f'    <model_instance>\n      <metadata key="object_id" value="{object_id}"/>\n'
                    f'      <metadata key="instance_id" value="0"/>\n'
                    f'      <metadata key="identify_id" value="{object_id * 10}"/>\n    </model_instance>\n')
                counts[(row["part_id"], str(row["name"]), bool(row.get("plain_shape_substitute")) and part not in printed,
                        part in printed)] += 1
            plate_configs.append(
                f'  <plate>\n    <metadata key="plater_id" value="{plate_number}"/>\n'
                f'    <metadata key="plater_name" value={quoteattr(name)}/>\n    <metadata key="locked" value="false"/>\n'
                f'    <metadata key="filament_map_mode" value="Auto For Flush"/>\n{"".join(instances)}  </plate>\n')
            used = sorted({int(slot_of(r["colour"], r["colour_rgb"])) for r, *_ in pieces} |
                          {int(c) for r, *_ in pieces if _geometry_key(r) in paints for c in _paint_states(paints[_geometry_key(r)])})
            summary.append({"plate": len(summary) + 1, "file": file_number, "file_name": path.name, "file_plate": plate_number,
                            "name": name, "colour": colour, "colour_rgb": rgb,
                            "pieces": len(pieces), "filament": used[0] if colour != MULTI else None,
                            "filaments": [{"number": n, "colour": names.get(order[n - 1], order[n - 1]), "rgb": order[n - 1]} for n in used],
                            "parts": [{"part_id": part_id, "name": part_name, "quantity": quantity, "plain_shape": plain,
                                       "painted": painted}
                                      for (part_id, part_name, plain, painted), quantity in sorted(counts.items())]})

        part_text = f" (part {file_number} of {len(chunks)})" if len(chunks) > 1 else ""
        description = (f"{sum(len(c[3]) for c in chunk)} pieces on {len(chunk)} plates{part_text}, one colour per plate. "
                       "Attachments (Project tab): " + ("building instructions, " if any(Path(p).suffix.lower() == ".pdf" for p in (attachments or {}).values()) else "")
                       + "parts list and plate guide.")
        model = (f'<?xml version="1.0" encoding="UTF-8"?>\n<model xmlns="{NS}" xmlns:p="{PN}" unit="millimeter" '
                 f'xml:lang="en-US" requiredextensions="p">\n <metadata name="Application">BambuStudio-02.09.01.70</metadata>\n'
                 f' <metadata name="BambuStudio:3mfVersion">1</metadata>\n'
                 f' <metadata name="Title">{quoteattr(title + part_text)[1:-1]}</metadata>\n'
                 f' <metadata name="Description">{quoteattr(description)[1:-1]}</metadata>\n'
                 f' <metadata name="ProfileTitle">One colour per plate</metadata>\n'
                 f' <resources>\n{"".join(resources)} </resources>\n <build p:UUID="{uuid.uuid4()}">\n{"".join(items)} </build>\n</model>\n')
        model_rels = (f'<?xml version="1.0" encoding="UTF-8"?>\n<Relationships xmlns="{package}">\n' + "".join(
            f' <Relationship Target="/3D/Objects/part_{number}.model" Id="rel-{number}" Type="{relationship}"/>\n'
            for number in local_ids.values()) + "</Relationships>\n")
        root_rels = (f'<?xml version="1.0" encoding="UTF-8"?>\n<Relationships xmlns="{package}">\n'
                     f' <Relationship Target="/3D/3dmodel.model" Id="rel-1" Type="{relationship}"/>\n</Relationships>\n')
        model_settings = ('<?xml version="1.0" encoding="UTF-8"?>\n<config>\n' + "".join(object_configs)
                          + "".join(plate_configs) + "</config>\n")
        sequence = {f"plate_{number}": {"nozzle_sequence": [], "optimal_assignment": [], "sequence": []}
                    for number in range(1, len(chunk) + 1)}

        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
        try:
            with zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("[Content_Types].xml", content_types)
                archive.writestr("_rels/.rels", root_rels)
                archive.writestr("3D/3dmodel.model", model)
                archive.writestr("3D/_rels/3dmodel.model.rels", model_rels)
                for part, number in local_ids.items():
                    archive.writestr(f"3D/Objects/part_{number}.model", _mesh_model(number, geometry[part], paints.get(part)))
                archive.writestr("Metadata/model_settings.config", model_settings)
                archive.writestr("Metadata/project_settings.config", project_settings)
                archive.writestr("Metadata/slice_info.config", slice_info)
                archive.writestr("Metadata/filament_sequence.json", json.dumps(sequence))
                # Every split project carries its assembly guide, so it works independently.
                for name, source in (attachments or {}).items():
                    pdf = Path(source).suffix.lower() == ".pdf"
                    archive.write(source, f"Auxiliaries/{name}", zipfile.ZIP_STORED if pdf else zipfile.ZIP_DEFLATED)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
        written.append(path.name)
    return {"plates": summary, "total_pieces": sum(p["pieces"] for p in summary), "files": written,
            "painted_parts": sorted({f"{r['part_id']} {r['name']}" for r in multi}),
            "not_painted": not_painted,
            "watertight_pieces": sum(int(r["quantity"]) for r in rows if not r.get("is_spare") and r.get("stl_file")
                                     and int(r["quantity"]) > 0 and r.get("watertight") is True),
            "raw_parts": sorted(raw),
            "unique_geometries": len(geometry_ids), "colours": len(by_colour), "turned_parts": sorted(turned),
            "printer_profile": settings.get("printer_settings_id"), "bed_mm": bed}
