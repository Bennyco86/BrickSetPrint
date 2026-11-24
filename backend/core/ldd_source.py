"""Part shapes from a LEGO Digital Designer (LDD) parts library, e.g. the community "Custom LDD Updates".

Used only for parts LDraw does not have. The library is a folder holding LDD's `Primitives/LOD0/<id>.g`
geometry files (plus .g1, .g2 ... for the extra surfaces of the same part). Files are read as data only.

Geometry file layout (little endian): b"10GB", vertex count, index count, options, then
positions (3 floats per vertex), normals (3 floats per vertex), texture coordinates (2 floats per
vertex, only when options & 3 == 3), then the triangle indices. LDD units are centimetres with Y up.
"""
import re
import struct
from functools import lru_cache
from pathlib import Path

import numpy as np
import trimesh

ID_RE = re.compile(r"[0-9]{3,7}[a-z]?\Z")
MAX_FILE = 40_000_000


def _folder(library: Path) -> Path:
    library = Path(library)
    for candidate in (library / "Primitives" / "LOD0", library / "db" / "Primitives" / "LOD0",
                      library / "LEGO Digital Designer" / "db" / "Primitives" / "LOD0"):
        if candidate.is_dir():
            return candidate
    return library / "Primitives" / "LOD0"


def find(library: Path, part_id: str):
    """Geometry files of a part ([main, extra surfaces...]) or [] when the library does not have it."""
    part_id = str(part_id).lower()
    if not ID_RE.fullmatch(part_id):
        return []
    folder = _folder(library)
    main = folder / f"{part_id}.g"
    if not main.is_file():
        return []
    extras = sorted(p for p in folder.glob(f"{part_id}.g[0-9]*") if re.fullmatch(r"\.g[0-9]{1,2}", p.suffix))
    return [main, *extras]


def _read(path: Path):
    if not 16 <= path.stat().st_size <= MAX_FILE:
        raise ValueError(f"Invalid LDD geometry size: {path.name}")
    data = path.read_bytes()
    if len(data) > MAX_FILE or data[:4] != b"10GB":
        raise ValueError(f"Not an LDD geometry file: {path.name}")
    vertices, indices, options = struct.unpack_from("<III", data, 4)
    if indices % 3 or vertices == 0 or indices == 0:
        raise ValueError(f"Unexpected LDD geometry: {path.name}")
    offset = 16
    need = offset + vertices * 24 + (vertices * 8 if options & 3 == 3 else 0) + indices * 4
    if need > len(data):
        raise ValueError(f"LDD geometry file is cut short: {path.name}")
    points = np.frombuffer(data, "<f4", vertices * 3, offset).reshape(-1, 3).astype(float)
    if not np.isfinite(points).all():
        raise ValueError(f"Non-finite LDD coordinates: {path.name}")
    offset += vertices * 24
    if options & 3 == 3:
        offset += vertices * 8
    faces = np.frombuffer(data, "<u4", indices, offset).reshape(-1, 3).astype(np.int64)
    if faces.max() >= vertices:
        raise ValueError(f"Unexpected LDD geometry: {path.name}")
    return points, faces


def load(library: Path, part_id: str) -> trimesh.Trimesh:
    """The whole part in millimetres, studs up (Z up), like the meshes converted from LDraw."""
    files = find(library, part_id)
    if not files:
        raise FileNotFoundError(part_id)
    all_points, all_faces, start = [], [], 0
    for path in files:
        points, faces = _read(path)
        all_points.append(points)
        all_faces.append(faces + start)
        start += len(points)
    points = np.vstack(all_points) * 10.0                       # cm -> mm
    points = np.column_stack((points[:, 0], -points[:, 2], points[:, 1]))   # Y up -> Z up
    mesh = trimesh.Trimesh(points, np.vstack(all_faces), process=True)
    if not len(mesh.faces):
        raise ValueError(f"Empty LDD part: {part_id}")
    return mesh


def export_stl(library: Path, part_id: str, target: Path) -> Path:
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    load(library, part_id).export(target, file_type="stl")
    return target


# ---------------------------------------------------------------------------------------------
# Printed parts in colour.
#
# In LDD a part is the main surface (.g) plus extra surfaces (.g1, .g2 ...) that carry texture
# coordinates. A printed element is that shape + one artwork image (Decorations/<id>.png, where
# <id> is LEGO's own number for the printed element) + a material list: some surfaces are moulded
# in a second colour (a two-colour moulding, e.g. Messi's beard). Primitives/<part>.xml says which
# surface uses which material slot; the pack's example models say which colour fills each slot.
# Nothing here changes the shape: colours become Bambu Studio paint on the existing triangles.
# ---------------------------------------------------------------------------------------------

DECORATION_RE = re.compile(r"[0-9]{4,9}\Z")
PRINT_SUFFIX_RE = re.compile(r"(?:pr|pat|pb|p)[0-9]+[a-z0-9]*\Z", re.I)
# LEGO colour numbers used by LDD -> (Rebrickable name, hex). Only for second moulding colours.
LEGO_COLOURS = {
    1: ("White", "FFFFFF"), 5: ("Tan", "E4CD9E"), 18: ("Nougat", "D09168"), 21: ("Red", "C91A09"),
    23: ("Blue", "0055BF"), 24: ("Yellow", "F2CD37"), 26: ("Black", "05131D"), 28: ("Green", "237841"),
    37: ("Bright Green", "4B9F4A"), 38: ("Dark Orange", "A95500"), 102: ("Medium Blue", "5A93DB"),
    106: ("Orange", "FE8A18"), 119: ("Lime", "BBE90B"), 124: ("Magenta", "923978"), 138: ("Dark Tan", "958A73"),
    140: ("Dark Blue", "0A3463"), 141: ("Dark Green", "184632"), 151: ("Sand Green", "A0BCAC"),
    154: ("Dark Red", "720E0F"), 191: ("Bright Light Orange", "F8BB3D"), 192: ("Reddish Brown", "582A12"),
    194: ("Light Bluish Gray", "A0A5A9"), 199: ("Dark Bluish Gray", "6C6E68"), 212: ("Bright Light Blue", "9FC3E9"),
    221: ("Dark Pink", "C870A0"), 222: ("Bright Pink", "E4ADC8"), 226: ("Bright Light Yellow", "FFF03A"),
    268: ("Dark Purple", "3F3691"), 283: ("Light Nougat", "F6D7B3"), 297: ("Pearl Gold", "AA7F2E"),
    308: ("Dark Brown", "352100"), 312: ("Medium Nougat", "AA7D55"), 321: ("Dark Azure", "078BC9"),
    322: ("Medium Azure", "36AEBF"), 323: ("Light Aqua", "ADC3C0"), 324: ("Medium Lavender", "AC78BA"),
    325: ("Lavender", "E1D5ED"), 326: ("Yellowish Green", "DFEEA5"), 330: ("Olive Green", "9B9A5A"),
}


def _db(library: Path) -> Path:
    library = Path(library)
    for candidate in (library, library / "db", library / "LEGO Digital Designer" / "db"):
        if (candidate / "Primitives").is_dir():
            return candidate
    return library


def install_pack(archive: Path, library: Path) -> dict:
    """Unpack the parts of an LDD update archive this app uses: shapes, part notes, artwork, example models."""
    import zipfile
    library, counts = Path(library), {"shapes": 0, "artwork": 0, "examples": 0}
    with zipfile.ZipFile(archive) as pack:
        for info in pack.infolist():
            if info.is_dir():
                continue
            if "/db/" not in info.filename:
                name = info.filename.rsplit("/", 1)[-1]
                if name.lower().endswith((".lxf", ".lxfml")) and ".." not in info.filename and info.file_size <= MAX_FILE:
                    target = library / "Examples" / name        # example models anywhere in the pack
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(pack.read(info))
                    counts["examples"] += 1
                continue
            rel = info.filename.split("/db/", 1)[1]
            parts = rel.split("/")
            if any(p in ("", "..") or ":" in p for p in parts) or info.file_size > MAX_FILE:
                continue
            name = parts[-1]
            if parts[0] == "Primitives" and len(parts) <= 3 and re.search(r"\.(xml|g[0-9]{0,2})\Z", name):
                kind, target = "shapes", library.joinpath("Primitives", *parts[1:])
            elif parts[0] == "Decorations" and len(parts) == 2 and DECORATION_RE.fullmatch(name.removesuffix(".png")) and name.endswith(".png"):
                kind, target = "artwork", library / "Decorations" / name
            elif name.lower().endswith((".lxf", ".lxfml")):
                kind, target = "examples", library / "Examples" / name
            else:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(pack.read(info))
            counts[kind] += 1
    _example_index.cache_clear()
    return counts


def surfaces(library: Path, part_id: str):
    """Each geometry file of the part: (points in mm Z up, faces, texture coordinates or None)."""
    result = []
    for path in find(library, part_id):
        points, faces = _read(path)
        data = path.read_bytes()
        count, _, options = struct.unpack_from("<III", data, 4)
        uv = (np.frombuffer(data, "<f4", count * 2, 16 + count * 24).reshape(-1, 2).astype(float)
              if options & 3 == 3 else None)
        points = points * 10.0
        result.append((np.column_stack((points[:, 0], -points[:, 2], points[:, 1])), faces, uv))
    return result


def material_slots(library: Path, part_id: str, count: int) -> list:
    """Which material slot each surface uses (0 = the part's main colour)."""
    path = _db(library) / "Primitives" / f"{str(part_id).lower()}.xml"
    try:
        match = re.search(r'subMaterialRedirectLookupTable="([0-9,\s]+)"', path.read_text(encoding="utf-8", errors="replace"))
        table = [int(v) for v in match.group(1).split(",")]
    except (OSError, AttributeError, ValueError):
        table = []
    return [table[i] if i < len(table) else 0 for i in range(count)]


def decoration_file(library: Path, decoration_id: str):
    decoration_id = str(decoration_id)
    if not DECORATION_RE.fullmatch(decoration_id):
        return None
    path = _db(library) / "Decorations" / f"{decoration_id}.png"
    return path if path.is_file() else None


@lru_cache(maxsize=4)
def _example_index(folder: str) -> dict:
    """(shape, artwork id) -> LEGO colour per material slot, from the pack's example models."""
    import io
    import zipfile
    index = {}

    def scan(text):
        for tag in re.findall(r"<Part\b[^>]*>", text):
            design = re.search(r'designID="([0-9a-z]+)"', tag)
            materials = re.search(r'materials="([0-9,]+)"', tag)
            decoration = re.search(r'decoration="([0-9,]+)"', tag)
            if design and materials and decoration:
                for deco in {d for d in decoration.group(1).split(",") if d and d != "0"}:
                    index.setdefault((design.group(1).lower(), deco), [int(m) for m in materials.group(1).split(",")])

    for path in sorted(Path(folder).glob("*")):
        try:
            if path.suffix.lower() == ".lxfml" and path.stat().st_size < MAX_FILE:
                scan(path.read_text(encoding="utf-8", errors="replace"))
            elif path.suffix.lower() == ".lxf" and path.stat().st_size < MAX_FILE:
                with zipfile.ZipFile(path) as model:
                    for name in model.namelist():
                        if name.lower().endswith(".lxfml"):
                            scan(model.read(name).decode("utf-8", "replace"))
        except (OSError, ValueError, zipfile.BadZipFile):
            continue
    return index


def find_print(library: Path, part_num: str, external_ids: dict):
    """How to print a printed part in colour, or None. Needs the LDD shape with an artwork surface
    and the artwork image under one of LEGO's numbers for the printed element."""
    part_num = str(part_num)
    shape = PRINT_SUFFIX_RE.sub("", part_num).lower()
    if shape == part_num.lower():
        return None
    layers = find(library, shape)
    if len(layers) < 2:
        return None                                   # no artwork surface on this shape
    numbers = [str(v) for key in ("LEGO", "Brickset") for v in (external_ids or {}).get(key, []) or []]
    decoration = next((n for n in dict.fromkeys(numbers) if decoration_file(library, n)), None)
    if not decoration:
        return None
    materials = _example_index(str(_db(library) / "Examples")).get((shape, decoration))
    slots = material_slots(library, shape, len(layers))
    second = []
    for slot in sorted({s for s in slots if s}):
        lego = materials[slot] if materials and slot < len(materials) else None
        name, rgb = LEGO_COLOURS.get(lego, (None, None))
        second.append({"slot": slot, "lego_colour": lego, "name": name, "rgb": rgb})
    return {"shape": shape, "decoration": decoration, "material_slots": slots, "second_colours": second}


def find_artwork(library: Path, part_num: str, external_ids: dict):
    """Artwork for a printed part whose LDD shape has no artwork surface (or no LDD shape at all).
    Returns the artwork id, or None. The artwork is then projected onto the printed face."""
    if PRINT_SUFFIX_RE.sub("", str(part_num)).lower() == str(part_num).lower():
        return None
    numbers = [str(v) for key in ("LEGO", "Brickset") for v in (external_ids or {}).get(key, []) or []]
    return next((n for n in dict.fromkeys(numbers) if decoration_file(library, n)), None)


def _hex(rgb: str):
    rgb = str(rgb).lstrip("#")
    return np.array([int(rgb[i:i + 2], 16) for i in (0, 2, 4)], float)


def _lab(rgb) -> np.ndarray:
    """sRGB 0-255 -> CIE Lab (D65)."""
    c = np.asarray(rgb, float) / 255.0
    c = np.where(c > 0.04045, ((c + 0.055) / 1.055) ** 2.4, c / 12.92)
    xyz = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]]) @ c
    xyz /= np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.array([116 * f[1] - 16, 500 * (f[0] - f[1]), 200 * (f[1] - f[2])])


def nearest(rgb, palette: dict, preferred=()) -> str:
    """Nearest colour of `palette` ({hex: anything}) to an RGB triple, as the eye sees it (Lab).
    Hue counts extra, so a dark grey stays black instead of turning dark green.
    Colours in `preferred` (already loaded for the set) win unless another is clearly closer."""
    preferred = {p.upper() for p in preferred}
    return min(palette, key=lambda key: colour_distance(rgb, key) + (0.0 if not preferred or key.upper() in preferred else 10.0))


def colour_distance(rgb, key) -> float:
    """How different two colours look (Lab, hue counted 1.5x)."""
    diff = (_lab(_hex(key)) - _lab(rgb)) * np.array([1.0, 1.5, 1.5])
    return float(np.sqrt((diff ** 2).sum()))


def pick_colour(rgb, palette: dict, preferred=(), hints=()) -> str:
    """Colour for one artwork colour. Colours named in the catalogue win, unless another colour
    is about three times closer (a 'Dark Pink Flower, Tattoo' print still has grey tattoo lines)."""
    best = nearest(rgb, palette, preferred)
    if not hints:
        return best
    hinted = nearest(rgb, {h: h for h in hints})
    return best if colour_distance(rgb, best) < 0.35 * colour_distance(rgb, hinted) else hinted


def full_palette(set_colours: dict) -> dict:
    """The set's colours plus the standard LEGO colours: {hex: name}."""
    palette = {rgb.upper(): name for name, rgb in LEGO_COLOURS.values()}
    palette.update({rgb.upper(): name for rgb, name in set_colours.items()})
    return palette


# Catalogue wording -> colour, for names such as "with Dark Pink/Dark Azure/Black Markings Print".
COLOUR_WORDS = {
    "bright blue": "0055BF", "bright red": "C91A09", "bright yellow": "F2CD37", "gold": "AA7F2E",
    "metallic gold": "DBAC34", "pearl gold": "AA7F2E", "silver": "898788", "flat silver": "898788",
    "medium stone gray": "A0A5A9", "dark stone gray": "6C6E68", "earth blue": "0A3463", "earth green": "184632",
    "new dark red": "720E0F", "dark reddish brown": "582A12",
}


def named_colours(name: str) -> list:
    """Colours a catalogue name gives for the print, e.g. "... with Gold '10' Print" -> [Pearl Gold]."""
    text = str(name).lower().replace("grey", "gray")
    if " with " not in text or "print" not in text:
        return []
    text = " " + re.sub(r"[^a-z]+", " ", text.split(" with ", 1)[1]) + " "
    words = {n.lower().replace("grey", "gray"): rgb for n, rgb in LEGO_COLOURS.values()}
    words.update(COLOUR_WORDS)
    found = []
    for word in sorted(words, key=len, reverse=True):          # longest first: "dark bluish gray" before "gray"
        if f" {word} " in text:
            text = text.replace(f" {word} ", " | ")
            if words[word].upper() not in found:
                found.append(words[word].upper())
    return found


class PrintedPart:
    """The shape of a printed part with its colours, ready to paint for Bambu Studio."""

    MIN_EDGE = 0.15     # mm; paint finer than this does not survive a 0.4 mm nozzle
    MAX_DEPTH = 9

    @classmethod
    def projected(cls, mesh: trimesh.Trimesh, image_path: Path, info: dict, name: str = ""):
        """A printed part whose shape has no artwork surface: the artwork is laid onto the printed
        face (the top of a tile, the curved face of a slope) by straight projection."""
        from PIL import Image
        self = cls.__new__(cls)
        self.hints, self.info, self.slot_colour = named_colours(name), info, {}
        self.mesh = mesh
        self.image = np.asarray(Image.open(image_path).convert("RGBA"))
        self.layer = np.zeros(len(mesh.faces), int)
        self.uv = project_artwork(mesh, self.image.shape[1] / self.image.shape[0])
        return self

    def __init__(self, library: Path, info: dict, name: str = ""):
        from PIL import Image
        self.hints = named_colours(name)                    # print colours given by the catalogue name
        layers = surfaces(library, info["shape"])
        points, faces, uvs, layer_of = [], [], [], []
        start = 0
        for index, (p, f, uv) in enumerate(layers):
            points.append(p)
            faces.append(f + start)
            uvs.append(uv[f] if uv is not None else np.full((len(f), 3, 2), np.nan))
            layer_of.append(np.full(len(f), index))
            start += len(p)
        mesh = trimesh.Trimesh(np.vstack(points), np.vstack(faces), process=False)
        mesh.merge_vertices()                               # keeps the face order
        self.uv, self.layer = np.vstack(uvs), np.concatenate(layer_of)
        if mesh.volume < 0:
            mesh.invert()
            self.uv = self.uv[:, ::-1]
        self.mesh, self.info = mesh, info
        artwork = Image.open(decoration_file(library, info["decoration"])).convert("RGBA")
        self.image = np.asarray(artwork)
        self.slot_colour = {c["slot"]: c["rgb"] for c in info["second_colours"] if c["rgb"]}

    def colours(self, palette: dict, preferred=()) -> set:
        """Hex colours (from `palette`) this part needs besides its main colour.
        Soft edges of the artwork blend into in-between colours; a colour is only kept when it
        covers a real area of the artwork, and blended pixels go to the nearest kept colour."""
        opaque = self.image[self.image[..., 3] >= 128][:, :3]
        counts, self.choice = {}, {}
        keys, sizes = np.unique(opaque // 8, axis=0, return_counts=True)
        for key, size in zip(keys, sizes):
            colour = pick_colour(key * 8 + 4, palette, preferred, self.hints).upper()
            self.choice[tuple(int(k) for k in key)] = colour
            counts[colour] = counts.get(colour, 0) + int(size)
        floor = 0.005 * max(1, len(opaque))
        self.kept = {c for c, n in counts.items() if n >= floor} or set(counts)
        kept = {c: c for c in self.kept}
        for key, colour in self.choice.items():          # soft-edge colours join the nearest kept one
            if colour not in self.kept:
                self.choice[key] = nearest(np.array(key) * 8 + 4, kept)
        return self.kept | {c.upper() for c in self.slot_colour.values()}

    def paint(self, palette: dict, state_of: dict, preferred=()) -> list:
        """One Bambu paint code per triangle ('' = main colour). state_of: hex -> filament number."""
        height, width = self.image.shape[:2]
        if not hasattr(self, "choice"):
            self.colours(palette, preferred)
        # Filament number for every artwork pixel (-1 = clear, keeps the surface colour).
        opaque = self.image[..., 3] >= 128
        states = np.full((height, width), -1, np.int16)
        if opaque.any():
            keys, inverse = np.unique(self.image[..., :3][opaque] // 8, axis=0, return_inverse=True)
            lut = np.array([state_of[self.choice[tuple(int(v) for v in key)]] for key in keys], np.int16)
            states[opaque] = lut[inverse.ravel()]

        def region(uv, default):
            xs, ys = uv[:, 0] * width, uv[:, 1] * height
            x0, x1 = int(np.clip(np.floor(xs.min()), 0, width - 1)), int(np.clip(np.ceil(xs.max()), 1, width))
            y0, y1 = int(np.clip(np.floor(ys.min()), 0, height - 1)), int(np.clip(np.ceil(ys.max()), 1, height))
            block = states[y0:max(y1, y0 + 1), x0:max(x1, x0 + 1)]
            if block.min() == block.max():
                return (default if block.min() < 0 else int(block.min())), True
            block = np.where(block < 0, default, block)
            if block.min() == block.max():
                return int(block.min()), True
            return int(np.bincount(block.ravel()).argmax()), False

        codes = []
        for face in range(len(self.mesh.faces)):
            colour = self.slot_colour.get(self.info["material_slots"][self.layer[face]])
            default = state_of[colour.upper()] if colour else 0
            uv = self.uv[face]
            if np.isnan(uv).any():
                codes.append(encode_leaf(default) if default else "")
                continue
            xyz = self.mesh.vertices[self.mesh.faces[face]]
            bits = []
            _paint_node(bits, uv, xyz, 0, default, region)
            codes.append(_hexify(bits) if any(bits) else "")
        return codes


def project_artwork(mesh: trimesh.Trimesh, aspect: float) -> np.ndarray:
    """Texture coordinates (faces x 3 x 2, NaN off the printed face) for laying flat artwork onto
    a part's printed face, studs-up mesh in mm. The printed face is the upward-facing surface: the
    top of a tile, or the curved face of a slope. Artwork 'up' points up the slope (or across a
    tile's short side), and it is never mirrored when the face is seen from outside."""
    normals, areas = mesh.face_normals, mesh.area_faces
    up = normals[:, 2] > 0.25
    if not up.any():
        return np.full((len(mesh.faces), 3, 2), np.nan)
    n = (normals[up] * areas[up, None]).sum(0)
    n /= np.linalg.norm(n)
    # The printed face: facing the same way as n and on the outside (highest along n where flat).
    facing = normals @ n > 0.5
    heights = mesh.triangles_center @ n
    if abs(n[2]) > 0.99:                                    # flat top (tile)
        n = np.array([0.0, 0.0, 1.0])
        facing &= heights >= heights[facing].max() - 0.2
        long_x = mesh.extents[0] >= mesh.extents[1]
        # A wide picture runs along the tile's long side, a tall one across it.
        right = np.array([1.0, 0.0, 0.0]) if long_x == (aspect >= 1) else np.array([0.0, 1.0, 0.0])
        top = np.cross(n, right)
    else:                                                   # sloped face: picture upright up the slope
        top = np.array([0.0, 0.0, 1.0]) - n * n[2]
        top /= np.linalg.norm(top)
        right = np.cross(top, n)                            # seen from outside: right, not mirrored
    points = mesh.vertices[mesh.faces[facing]]
    x, y = points @ right, points @ top
    x0, x1, y0, y1 = x.min(), x.max(), y.min(), y.max()
    uv = np.full((len(mesh.faces), 3, 2), np.nan)
    uv[facing, :, 0] = (x - x0) / max(1e-6, x1 - x0)
    uv[facing, :, 1] = (y1 - y) / max(1e-6, y1 - y0)       # image rows run downwards
    return uv


def _paint_node(bits, uv, xyz, depth, default, region, grid=None):
    # region(uv, default) looks at every artwork pixel under the triangle: (colour, all the same?)
    colour, uniform = region(uv, default)
    edge = max(np.linalg.norm(xyz[i] - xyz[(i + 1) % 3]) for i in range(3))
    if uniform or depth >= PrintedPart.MAX_DEPTH or edge < PrintedPart.MIN_EDGE:
        bits += _leaf_bits(int(colour))
        return
    # Split into four like Bambu Studio's paint tool: corners and edge midpoints
    # [v0, m01, v1, m12, v2, m20]; children (0,1,5) (1,2,3) (3,4,5) (1,3,5), written last child first.
    def ring(p):
        return [p[0], (p[0] + p[1]) / 2, p[1], (p[1] + p[2]) / 2, p[2], (p[2] + p[0]) / 2]
    u, x = ring(uv), ring(xyz)
    children = [(0, 1, 5), (1, 2, 3), (3, 4, 5), (1, 3, 5)]
    bits += [1, 1, 0, 0]                               # three sides split, special side 0
    for child in reversed(children):
        _paint_node(bits, np.array([u[i] for i in child]), np.array([x[i] for i in child]), depth + 1, default, region)


def _leaf_bits(state: int) -> list:
    if state < 3:
        return [0, 0, state & 1, (state >> 1) & 1]
    if state > 18:
        raise ValueError("Paint can use filaments 1 to 18 only")
    rest = state - 3
    return [0, 0, 1, 1] + [(rest >> k) & 1 for k in range(4)]


def _hexify(bits: list) -> str:
    """Bambu/Prusa paint string: 4 bits per hex digit, lowest bit first, digits written last first."""
    digits = []
    for i in range(0, len(bits), 4):
        digits.append("0123456789ABCDEF"[sum(bit << k for k, bit in enumerate(bits[i:i + 4]))])
    return "".join(reversed(digits))


def encode_leaf(state: int) -> str:
    return _hexify(_leaf_bits(state))
