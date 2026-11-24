"""Turn a raw LDraw surface mesh into one closed printable solid.

LDraw parts are drawn from rendering primitives: studs, tubes and ribs are separate open
surfaces that only touch the body, and long edges meet shorter ones part-way (T-junctions).
Repair is exact, no voxels and no smoothing:
  1. weld duplicate vertices,
  2. split edges at T-junctions,
  3. close every open piece with flat caps where it meets its neighbour,
  4. boolean-union the closed pieces.
If any step cannot be done exactly the original mesh is returned and the reason reported.
"""
from collections import defaultdict

import manifold3d as mf
import numpy as np
import trimesh

WELD = 2e-3        # mm; LDView writes about six significant digits
PLANE = 5e-3       # mm; a cap must be flat within this
# mm; the repaired surface may not move further than this from the original. LDraw draws the same
# round feature at two resolutions in places, and those two versions already differ by up to 0.11 mm.
MAX_SHIFT = 0.12


REPAIR_VERSION = 3   # raise when the repair changes, so stored results are redone


def repair_file(path: str) -> bool:
    """Repair an STL in place when it can be closed exactly. True when it is a closed solid.
    A plain function on purpose: it runs in worker processes."""
    import os
    try:
        mesh = trimesh.load_mesh(path, process=True)
        repaired, detail = make_watertight(mesh)
        if detail["watertight"] and repaired is not mesh:
            temporary = f"{path}.{os.getpid()}.tmp"
            repaired.export(temporary, file_type="stl")
            os.replace(temporary, path)
        return bool(detail["watertight"])
    except Exception:
        return False


class RepairError(ValueError):
    pass


def _weld(vertices, faces):
    """Merge vertices closer than WELD (grid snap, checked at two offsets) and drop collapsed faces."""
    for offset in (0.0, 0.5):
        keys = np.floor(vertices / WELD + offset).astype(np.int64)
        _, first, inverse = np.unique(keys, axis=0, return_index=True, return_inverse=True)
        vertices, faces = vertices[first], inverse.reshape(-1)[faces]
    keep = (faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2]) & (faces[:, 0] != faces[:, 2])
    faces = faces[keep]
    cross = np.cross(vertices[faces[:, 1]] - vertices[faces[:, 0]], vertices[faces[:, 2]] - vertices[faces[:, 0]])
    faces = faces[np.linalg.norm(cross, axis=1) > 1e-9]
    _, unique = np.unique(np.sort(faces, axis=1), axis=0, return_index=True)
    return vertices, faces[np.sort(unique)]


def _boundary_edges(faces):
    """Directed edges that belong to exactly one face, with the face index."""
    edges = np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]])
    owner = np.tile(np.arange(len(faces)), 3)
    _, inverse, counts = np.unique(np.sort(edges, axis=1), axis=0, return_inverse=True, return_counts=True)
    open_edge = counts[inverse.reshape(-1)] == 1
    return edges[open_edge], owner[open_edge]


def _split_t_junctions(vertices, faces):
    """Where a boundary vertex lies inside another boundary edge, split that edge's face."""
    for _ in range(40):
        edges, owner = _boundary_edges(faces)
        if not len(edges):
            break
        points = np.unique(edges)
        a, b = vertices[edges[:, 0]], vertices[edges[:, 1]]
        direction = b - a
        length2 = np.einsum("ij,ij->i", direction, direction)
        splits = {}
        for start in range(0, len(edges), 512):
            sl = slice(start, start + 512)
            rel = vertices[points][None, :, :] - a[sl, None, :]
            t = np.einsum("epj,ej->ep", rel, direction[sl]) / length2[sl, None]
            off = np.linalg.norm(rel - t[:, :, None] * direction[sl, None, :], axis=2)
            margin = WELD / np.sqrt(length2[sl, None])
            hit = (off < WELD) & (t > margin) & (t < 1 - margin)
            for e, p in zip(*np.nonzero(hit)):
                face = owner[start + e]
                # one split per face per pass; nearest point to the edge start first
                if face not in splits or t[e, p] < splits[face][2]:
                    splits[face] = (tuple(edges[start + e]), points[p], t[e, p])
        if not splits:
            break
        keep = np.ones(len(faces), bool)
        added = []
        for face, ((u, v), p, _) in splits.items():
            tri = faces[face]
            w = int(tri[~np.isin(tri, (u, v))][0])
            keep[face] = False
            added += [(u, p, w), (p, v, w)]
        faces = np.concatenate([faces[keep], np.array(added, dtype=faces.dtype)])
    return faces


def _components(faces):
    """Group faces that share an edge."""
    parent = np.arange(len(faces))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    by_edge = defaultdict(list)
    for index, tri in enumerate(faces):
        for i in range(3):
            by_edge[tuple(sorted((tri[i], tri[(i + 1) % 3])))].append(index)
    for group in by_edge.values():
        for other in group[1:]:
            ra, rb = find(group[0]), find(other)
            if ra != rb:
                parent[rb] = ra
    roots = np.array([find(i) for i in range(len(faces))])
    return [faces[roots == root] for root in np.unique(roots)]


def _loops(edges):
    """Simple closed loops from directed open edges (loops that touch at a vertex are separated)."""
    out = defaultdict(list)
    for u, v in edges:
        out[int(u)].append(int(v))
    loops = []
    for start in list(out):
        while out[start]:
            path, index = [start], {start: 0}
            while True:
                following = out[path[-1]]
                if not following:
                    raise RepairError("open edge chain does not close")
                nxt = following.pop()
                if nxt in index:
                    i = index[nxt]
                    loops.append(path[i:])
                    for vertex in path[i + 1:]:
                        del index[vertex]
                    path = path[:i + 1]
                    if i == 0:
                        break
                else:
                    index[nxt] = len(path)
                    path.append(nxt)
    return loops


def _plane(points):
    centre = points.mean(axis=0)
    _, _, vt = np.linalg.svd(points - centre)
    normal = vt[2]
    if np.abs((points - centre) @ normal).max() > PLANE:
        return None
    return centre, normal, vt[0], vt[1]


def _fill(vertices, group, plane):
    """Triangulate flat polygons (first is the outline, others in the same plane are holes)."""
    centre, _, ax, ay = plane
    index = np.concatenate([np.array(g) for g in group])
    flat = [np.column_stack(((vertices[g] - centre) @ ax, (vertices[g] - centre) @ ay)) for g in group]
    triangles = mf.triangulate(flat)
    if not len(triangles):
        # every polygon wound the other way round
        triangles = mf.triangulate([f[::-1] for f in flat])
        index = np.concatenate([np.array(g[::-1]) for g in group])
    if not len(triangles):
        raise RepairError("opening could not be capped")
    return index[np.asarray(triangles)]


def _flat_runs(vertices, loop):
    """Cut a bent opening into the longest stretches that are each flat."""
    n = len(loop)

    def grow(start):
        size = 3
        while size <= n and _plane(vertices[[loop[(start + k) % n] for k in range(size)]]) is not None:
            size += 1
        return size - 1          # number of vertices in the flat stretch

    start = (grow(0) - 1) % n    # begin at a real bend, not wherever the loop happens to start
    runs, covered = [], 0
    while covered < n:
        size = max(2, min(grow(start), n - covered + 1))
        runs.append([loop[(start + k) % n] for k in range(size)])
        covered += size - 1
        start = (start + size - 1) % n
    return runs


def _fan(vertices, loop):
    """Close a curved opening with a fan to its middle. Returns (extra vertex, triangles)."""
    centre = len(vertices)
    triangles = [(loop[i], loop[(i + 1) % len(loop)], centre) for i in range(len(loop))]
    return vertices[loop].mean(axis=0), np.array(triangles)


def _cap(vertices, faces, fan=False):
    """Close an open piece where it meets its neighbour. Returns (vertices, faces).

    Flat openings get one cap (rings in the same plane are capped together). A bent opening,
    such as a rib that touches both a wall and a ceiling, gets one flat cap per face it touches.
    With fan=True, or when that fails, a bent or curved opening is closed with a fan instead.
    Wrong caps are caught afterwards: the finished solid is compared with the original surface.
    """
    edges, _ = _boundary_edges(faces)
    if not len(edges):
        return vertices, faces
    remaining = _loops(edges)
    caps = []

    def add_fan(loop):
        nonlocal vertices
        point, triangles = _fan(vertices, loop)
        vertices = np.vstack([vertices, point])
        caps.append(triangles)

    while remaining:
        loop = remaining.pop(0)
        plane = _plane(vertices[loop])
        if plane is not None:
            centre, normal = plane[0], plane[1]
            group = [loop]
            for other in remaining[:]:
                if np.abs((vertices[other] - centre) @ normal).max() <= PLANE:
                    group.append(other)
                    remaining.remove(other)
            caps.append(_fill(vertices, group, plane))
            continue
        runs = _flat_runs(vertices, loop)
        corners = [run[0] for run in runs]
        plane = _plane(vertices[corners]) if len(runs) >= 3 else None
        if fan or len(runs) > 8 or (len(runs) >= 3 and plane is None):
            add_fan(loop)
            continue
        try:
            flat = [_fill(vertices, [run], _plane(vertices[run])) for run in runs if len(run) >= 3]
            if len(runs) >= 3:
                flat.append(_fill(vertices, [corners], plane))
            caps += flat
        except RepairError:
            add_fan(loop)
    return vertices, np.concatenate([faces, *caps])


def _consistent(vertices, faces):
    """Make neighbouring faces of an open piece wind the same way, so its open edges chain up."""
    piece = trimesh.Trimesh(vertices, faces, process=False)
    trimesh.repair.fix_winding(piece)
    return np.asarray(piece.faces)


def _solid(vertices, faces):
    piece = trimesh.Trimesh(vertices, faces, process=False)
    piece.remove_unreferenced_vertices()
    trimesh.repair.fix_normals(piece)
    if not piece.is_watertight:
        raise RepairError("piece does not close")
    if piece.volume < 0:
        piece.invert()
    solid = mf.Manifold(mf.Mesh(np.asarray(piece.vertices, np.float32), np.asarray(piece.faces, np.uint32)))
    if solid.status() != mf.Error.NoError or solid.is_empty():
        raise RepairError("piece is not a valid solid")
    return solid


def _hull(vertices, faces):
    """If an open piece is the outside of a convex block (a rib, a stud), return that block."""
    if not len(_boundary_edges(faces)[0]):
        return None
    try:
        hull = trimesh.Trimesh(vertices[np.unique(faces)], process=False).convex_hull
        if hull.volume < 1e-6:
            return None
        _, distance, _ = trimesh.proximity.closest_point(hull, vertices[faces].mean(axis=1))
    except Exception:          # flat or degenerate piece: no hull
        return None
    if distance.max() > WELD:
        return None            # some faces are inside the hull, so the piece is not convex
    return _solid(np.asarray(hull.vertices), np.asarray(hull.faces))


def make_watertight(mesh: trimesh.Trimesh):
    """Return (mesh, detail). detail['watertight'] says whether the result is one closed solid."""
    if mesh.is_watertight and mesh.is_winding_consistent:
        return mesh, {"watertight": True, "method": "already closed"}
    try:
        vertices, faces = _weld(np.asarray(mesh.vertices, float), np.asarray(mesh.faces))
        faces = _split_t_junctions(vertices, faces)
        pieces = [_consistent(vertices, piece) for piece in _components(faces)]
    except RepairError as error:
        return mesh, {"watertight": False, "method": "left as raw surface", "reason": str(error)}
    reason = ""
    hulls = [_hull(vertices, piece) for piece in pieces]
    for use_hull, fan in ((True, False), (True, True), (False, False), (False, True)):
        if not use_hull and not any(hulls):
            break
        try:
            solids = [hull if use_hull and hull else _solid(*_cap(vertices, piece, fan))
                      for piece, hull in zip(pieces, hulls)]
            merged = mf.Manifold.batch_boolean(solids, mf.OpType.Add) if len(solids) > 1 else solids[0]
            out = merged.to_mesh()
            # process=False: pieces that touch along one edge stay separate closed shells
            result = trimesh.Trimesh(np.asarray(out.vert_properties)[:, :3], np.asarray(out.tri_verts), process=False)
            if not (len(result.faces) and result.is_watertight and result.volume > 0):
                raise RepairError("union is not closed")
            if np.abs(result.bounds - mesh.bounds).max() > MAX_SHIFT:
                raise RepairError("size changed")
            shift = _max_shift(result, mesh)
            if shift > MAX_SHIFT:
                raise RepairError(f"surface moved {shift:.3f} mm")
            return result, {"watertight": True, "method": "capped and unioned", "pieces": len(pieces),
                            "max_shift_mm": round(float(shift), 4)}
        except RepairError as error:
            reason = reason or str(error)
    return mesh, {"watertight": False, "method": "left as raw surface", "reason": reason}


def _max_shift(result, original, samples=4000):
    """How far the repair moved the surface.

    Every repaired face must lie on an original face (a cap across a real opening would not),
    and every original face must still be on the surface or buried inside the solid.
    """
    points, _ = trimesh.sample.sample_surface(result, samples, seed=1)
    _, added, _ = trimesh.proximity.closest_point(original, points)
    points, _ = trimesh.sample.sample_surface(original, samples, seed=1)
    _, lost, _ = trimesh.proximity.closest_point(result, points)
    outside = lost > MAX_SHIFT
    if outside.any():
        outside[outside] = ~result.contains(points[outside])
    return float(max(added.max(), lost[outside].max() if outside.any() else 0.0))
